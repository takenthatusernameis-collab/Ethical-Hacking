"""Tests for the ethscan cert module."""

import csv
import io
import json
import time
from pathlib import Path
from typing import Any, cast

import pytest

from ethscan.target import TargetSpecError
from unittest.mock import MagicMock, patch

from ethscan.cert import (
    _extract_subdomains,
    _fetch_cert_data,
    _get_cached_or_fetch,
    _is_cache_valid,
    _load_cache,
    _normalize_target,
    _resolve_host,
    _save_cache,
    format_cert_report_csv,
    format_cert_report_json,
    format_cert_report_markdown,
    run_cert,
)


def _strict_json_loads(text: str) -> Any:
    """Parse JSON rejecting the non-standard ``NaN``/``Infinity`` tokens."""

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    return json.loads(text, parse_constant=_reject)


# ---------------------------------------------------------------------------
# Target normalization
# ---------------------------------------------------------------------------


def test_normalize_target_bare() -> None:
    assert _normalize_target("example.com") == "example.com"


def test_normalize_target_uppercase() -> None:
    assert _normalize_target("Example.COM") == "example.com"


def test_normalize_target_https_url() -> None:
    assert _normalize_target("https://example.com/path") == "example.com"


def test_normalize_target_http_url() -> None:
    assert _normalize_target("http://example.com/path") == "example.com"


def test_normalize_target_ipv6_url() -> None:
    assert _normalize_target("https://[::1]/path") == "::1"
    assert _normalize_target("http://[fd00::1]:8443/path") == "fd00::1"


def test_normalize_target_strips_whitespace() -> None:
    assert _normalize_target("  example.com  ") == "example.com"


def test_normalize_target_with_port() -> None:
    assert _normalize_target("http://example.com:8080") == "example.com"


def test_normalize_target_rejects_empty_target() -> None:
    for raw in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_target(raw)



def test_normalize_target_ip_address() -> None:
    assert _normalize_target("192.168.1.1") == "192.168.1.1"


# ---------------------------------------------------------------------------
# Host resolution
# ---------------------------------------------------------------------------


def test_resolve_host_ip() -> None:
    result = _resolve_host("127.0.0.1")
    assert result == "127.0.0.1"


def test_resolve_host_localhost() -> None:
    result = _resolve_host("localhost")
    assert result in ("127.0.0.1", "::1")


def test_resolve_host_invalid() -> None:
    result = _resolve_host("nonexistent.invalid.domain.tld")
    assert result is None


def test_resolve_host_empty_infos_returns_none(monkeypatch: Any) -> None:
    """An empty getaddrinfo result (no addresses) is a failed lookup, not a crash."""
    monkeypatch.setattr("ethscan.cert.socket.getaddrinfo", lambda *args, **kwargs: [])

    assert _resolve_host("example.com") is None


# ---------------------------------------------------------------------------
# Cache operations
# ---------------------------------------------------------------------------


def test_load_cache_missing() -> None:
    with patch("ethscan.cert.CACHE_FILE", Path("/nonexistent/path/cert_cache.json")):
        result = _load_cache()
        assert result == {}


def test_load_cache_invalid_json(tmp_path: Any) -> None:
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text("not valid json")
    with patch("ethscan.cert.CACHE_FILE", cache_file):
        result = _load_cache()
        assert result == {}


def test_load_cache_valid(tmp_path: Any) -> None:
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text('{"example.com": {"count": 5}}')
    with patch("ethscan.cert.CACHE_FILE", cache_file):
        result = _load_cache()
        assert "example.com" in result
        assert result["example.com"]["count"] == 5


def test_load_cache_non_dict_top_level(tmp_path: Any) -> None:
    # Non-dict top-level JSON should return empty cache (line 68)
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text('["not", "a", "dict"]')
    with patch("ethscan.cert.CACHE_FILE", cache_file):
        result = _load_cache()
        assert result == {}


def test_load_cache_non_dict_entry_filtered(tmp_path: Any) -> None:
    # Dict with non-dict entries should filter them out (line 69)
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text('{"example.com": {"count": 5}, "bad": "not a dict"}')
    with patch("ethscan.cert.CACHE_FILE", cache_file):
        result = _load_cache()
        assert "example.com" in result
        assert "bad" not in result


def test_save_cache(tmp_path: Any) -> None:
    cache_file = tmp_path / "cert_cache.json"
    with patch("ethscan.cert.CACHE_DIR", tmp_path), patch("ethscan.cert.CACHE_FILE", cache_file):
            _save_cache({"example.com": {"count": 5}})
            assert cache_file.exists()
            data = json.loads(cache_file.read_text())
            assert data["example.com"]["count"] == 5


def test_is_cache_valid() -> None:
    entry = {"timestamp": time.time()}
    assert _is_cache_valid(entry, ttl=60) is True


def test_is_cache_valid_expired() -> None:
    entry = {"timestamp": time.time() - 100}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_missing_timestamp() -> None:
    entry = {"count": 5}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_invalid_timestamp_type() -> None:
    # Non-numeric timestamp should return False (lines 93-94)
    entry = {"timestamp": "not a number"}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_invalid_timestamp_value_error() -> None:
    # ValueError on float conversion should return False (lines 93-94)
    entry = {"timestamp": float("nan")}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_non_finite_timestamp() -> None:
    # Infinite/NaN timestamps should return False (line 96)
    for bad_ts in (float("inf"), float("-inf"), float("nan")):
        entry = {"timestamp": bad_ts}
        assert _is_cache_valid(entry, ttl=60) is False


# ---------------------------------------------------------------------------
# _fetch_cert_data
# ---------------------------------------------------------------------------


def test_fetch_cert_data_success() -> None:
    entry = {
        "issuer_ca_id": 1234,
        "issuer_name": "Example CA",
        "name_value": "example.com",
        "common_name": "example.com",
        "entry_timestamp": "2024-01-01T00:00:00",
    }
    mock_data = json.dumps([entry]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)

    assert result is not None
    assert result["domain"] == "example.com"
    assert result["count"] == 1
    assert len(result["entries"]) == 1


def test_fetch_cert_data_empty_list() -> None:
    mock_data = json.dumps([]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)

    assert result is not None
    assert result["count"] == 0
    assert result["entries"] == []


def test_fetch_cert_data_non_list_response() -> None:
    mock_data = json.dumps({"not": "a list"}).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)

    assert result is None


def test_fetch_cert_data_network_error() -> None:
    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        result = _fetch_cert_data("example.com", timeout=1.0)
        assert result is None


def test_fetch_cert_data_timeout() -> None:
    import socket

    with patch("urllib.request.urlopen", side_effect=socket.timeout()):
        result = _fetch_cert_data("example.com", timeout=1.0)
        assert result is None


def test_fetch_cert_data_invalid_json() -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"not json"

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)
        assert result is None


def test_fetch_cert_data_custom_api_url() -> None:
    entry = {"name_value": "sub.example.com"}
    mock_data = json.dumps([entry]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    called_url = []

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> Any:
        called_url.append(req.full_url)
        return mock_urlopen

    with patch("urllib.request.urlopen", side_effect=mock_urlopen_func):
        _fetch_cert_data("example.com", timeout=1.0, api_url="https://custom.example.com/")

    assert len(called_url) == 1
    assert called_url[0].startswith("https://custom.example.com/")


@pytest.mark.parametrize(
    "api_url,expected_prefix",
    (
        ("http://u:p@127.0.0.1:18092", "http://127.0.0.1:18092/"),
        ("http://u:p@2001:db8::1:18092", "http://[2001:db8::1]:18092/"),
        ("http://u@[2001:db8::1]:18092", "http://[2001:db8::1]:18092/"),
    ),
)
def test_fetch_cert_data_strips_userinfo_and_brackets_ipv6(
    api_url: str, expected_prefix: str
) -> None:
    """A custom API URL with credentials still reaches the host, bracketed."""
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"[]"

    called_url = []

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> Any:
        called_url.append(req.full_url)
        return mock_urlopen

    with patch("urllib.request.urlopen", side_effect=mock_urlopen_func):
        _fetch_cert_data("example.com", timeout=1.0, api_url=api_url)

    assert len(called_url) == 1
    assert called_url[0].startswith(expected_prefix)
    assert called_url[0].endswith("/?q=%25.example.com&output=json")
    assert "u:p@" not in called_url[0]


def _deep_list_json(n: int) -> bytes:
    return (b"[" * n + b"]" * n)


def test_fetch_cert_data_deep_body_returns_none() -> None:
    """A 2000-deep CT entry list is unreadable: fetcher returns None, not a crash."""
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = _deep_list_json(2000)

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)

    assert result is None


def test_fetch_cert_data_499_deep_body_accepted() -> None:
    """A 499-deep CT entry list is under the limit: fetcher accepts it."""
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = _deep_list_json(499)

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)

    assert result is not None
    assert result["count"] == 1
    assert isinstance(result["entries"], list)
    assert len(result["entries"]) == 1


def test_fetch_cert_data_brackets_in_string_not_rejected() -> None:
    """Brackets inside a string value do not count toward nesting depth."""
    entry = {"name_value": "a[" * 500 + "b" + "]*" * 500}
    mock_data = json.dumps([entry]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_cert_data("example.com", timeout=1.0)

    assert result is not None
    assert result["count"] == 1


def test_run_cert_deep_cache_entry_is_unusable_not_a_crash(monkeypatch: Any, tmp_path: Any) -> None:
    """A cache entry nested ~995 deep is an empty cache, not a formatter crash.

    The entry parses under a bare JSON parser, but echoing it through the
    report formatters recurses past the interpreter limit. The cache load
    now rejects it (load_json depth guard), so the lookup simply fails and
    every formatter renders the failure.
    """
    deep = "[" * 995 + "]" * 995
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text(
        '{"example.com": {"domain": "example.com", "entries": ['
        + deep
        + '], "count": 1, "timestamp": '
        + repr(time.time())
        + "}}"
    )

    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", cache_file)

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        result = run_cert("example.com", timeout=1.0, use_cache=True, offline_fallback=False)

    assert result["cert_data"]["error"] == "Failed to fetch certificate transparency data"
    assert result["cert_data"]["cached"] is False
    assert format_cert_report_json(result)
    assert format_cert_report_markdown(result)
    assert format_cert_report_csv(result)


# ---------------------------------------------------------------------------
# _get_cached_or_fetch
# ---------------------------------------------------------------------------


def test_get_cached_or_fetch_cache_hit(tmp_path: Any) -> None:
    cached_data = {
        "domain": "8.8.8.8",
        "entries": [{"name_value": "8.8.8.8"}],
        "count": 1,
        "timestamp": time.time(),
    }
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text(json.dumps({"example.com": cached_data}))

    with patch("ethscan.cert.CACHE_FILE", cache_file):
        result = _get_cached_or_fetch("example.com", 1.0, use_cache=True, offline_fallback=False, api_url=None)

    assert result["cached"] is True
    assert result["count"] == 1


def test_get_cached_or_fetch_cache_miss_fetches(monkeypatch: Any) -> None:
    entry = {"name_value": "sub.example.com"}
    mock_data = json.dumps([entry]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", Path("/nonexistent/cert_cache.json"))

    result = _get_cached_or_fetch("example.com", 1.0, use_cache=True, offline_fallback=False, api_url=None)

    assert result["cached"] is False
    assert result["count"] == 1


def test_get_cached_or_fetch_fetch_fails_no_cache(tmp_path: Any) -> None:
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text("{}")

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")), patch("ethscan.cert.CACHE_FILE", cache_file):
            result = _get_cached_or_fetch("example.com", 1.0, use_cache=True, offline_fallback=False, api_url=None)

    assert result["count"] == 0
    assert result["entries"] == []
    assert "error" in result
    assert result["cached"] is False


def test_get_cached_or_fetch_fetch_fails_offline_fallback(tmp_path: Any) -> None:
    cached_data = {
        "domain": "example.com",
        "entries": [{"name_value": "cached.example.com"}],
        "count": 1,
        "timestamp": time.time() - 100000,
    }
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text(json.dumps({"example.com": cached_data}))

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")), patch("ethscan.cert.CACHE_FILE", cache_file):
            result = _get_cached_or_fetch("example.com", 1.0, use_cache=True, offline_fallback=True, api_url=None)

    assert result["cached"] is True
    assert result["offline_fallback"] is True
    assert result["count"] == 1


def test_get_cached_or_fetch_no_cache_disabled(monkeypatch: Any) -> None:
    entry = {"name_value": "sub.example.com"}
    mock_data = json.dumps([entry]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)

    result = _get_cached_or_fetch("example.com", 1.0, use_cache=False, offline_fallback=False, api_url=None)

    assert result["cached"] is False
    assert result["count"] == 1


# ---------------------------------------------------------------------------
# _extract_subdomains
# ---------------------------------------------------------------------------


def test_extract_subdomains_basic() -> None:
    cert_data = {
        "entries": [
            {"name_value": "www.example.com"},
            {"name_value": "api.example.com"},
        ]
    }
    result = _extract_subdomains(cert_data)
    assert "www.example.com" in result
    assert "api.example.com" in result
    assert len(result) == 2


def test_extract_subdomains_dedupes() -> None:
    cert_data = {
        "entries": [
            {"name_value": "www.example.com"},
            {"name_value": "www.example.com"},
        ]
    }
    result = _extract_subdomains(cert_data)
    assert len(result) == 1


def test_extract_subdomains_common_name_fallback() -> None:
    cert_data = {
        "entries": [
            {"common_name": "mail.example.com"},
        ]
    }
    result = _extract_subdomains(cert_data)
    assert "mail.example.com" in result


def test_extract_subdomains_multiline_name_value() -> None:
    cert_data = {
        "entries": [
            {"name_value": "www.example.com\napi.example.com"},
        ]
    }
    result = _extract_subdomains(cert_data)
    assert "www.example.com" in result
    assert "api.example.com" in result


def test_extract_subdomains_empty() -> None:
    cert_data: dict[str, Any] = {"entries": []}
    result = _extract_subdomains(cert_data)
    assert result == []


def test_extract_subdomains_no_entries() -> None:
    cert_data: dict[str, Any] = {}
    result = _extract_subdomains(cert_data)
    assert result == []


def test_extract_subdomains_skips_non_dict() -> None:
    cert_data = {
        "entries": ["not a dict", None, {"name_value": "valid.example.com"}],
    }
    result = _extract_subdomains(cert_data)
    assert result == ["valid.example.com"]


def test_extract_subdomains_strips_whitespace() -> None:
    cert_data = {
        "entries": [
            {"name_value": "  www.example.com  "},
        ]
    }
    result = _extract_subdomains(cert_data)
    assert result == ["www.example.com"]


def test_extract_subdomains_skips_empty_name() -> None:
    cert_data = {
        "entries": [
            {"name_value": ""},
            {"common_name": ""},
            {},
            {"name_value": "www.example.com"},
        ]
    }
    result = _extract_subdomains(cert_data)
    assert result == ["www.example.com"]


def test_extract_subdomains_non_list_entries_returns_empty() -> None:
    # Non-list entries should return empty list (lines 165-177 branch)
    cert_data: dict[str, Any] = {"entries": "not a list"}
    result = _extract_subdomains(cert_data)
    assert result == []

    cert_data = {"entries": None}
    result = _extract_subdomains(cert_data)
    assert result == []

    cert_data = {"entries": 123}
    result = _extract_subdomains(cert_data)
    assert result == []


# ---------------------------------------------------------------------------
# run_cert
# ---------------------------------------------------------------------------


def test_run_cert_offline_target() -> None:
    with patch("ethscan.cert._resolve_host", return_value=None):
        result = run_cert("nonexistent.invalid.domain.tld")

    assert result["target"] == "nonexistent.invalid.domain.tld"
    assert result["domain"] == "nonexistent.invalid.domain.tld"
    assert result["ip"] is None
    assert result["cert_data"] is None
    assert result["subdomains"] == []
    assert any("Could not resolve" in note for note in result["notes"])


def test_run_cert_success(monkeypatch: Any) -> None:
    entry = {"name_value": "www.example.com"}
    mock_data = json.dumps([entry]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", Path("/nonexistent/cert_cache.json"))

    result = run_cert("example.com", timeout=1.0)

    assert result["target"] == "example.com"
    assert result["domain"] == "example.com"
    assert result["ip"] == "93.184.216.34"
    assert result["cert_data"] is not None
    assert result["cert_data"]["count"] == 1
    assert result["subdomains"] == ["www.example.com"]


def test_run_cert_url_target(monkeypatch: Any) -> None:
    mock_data = json.dumps([]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", Path("/nonexistent/cert_cache.json"))

    result = run_cert("https://example.com", timeout=1.0)

    assert result["domain"] == "example.com"
    assert result["ip"] == "93.184.216.34"


def test_run_cert_cached_result(monkeypatch: Any, tmp_path: Any) -> None:
    cached_data = {
        "domain": "example.com",
        "entries": [{"name_value": "cached.example.com"}],
        "count": 1,
        "timestamp": time.time(),
    }
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text(json.dumps({"example.com": cached_data}))

    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", cache_file)

    result = run_cert("example.com", timeout=1.0, use_cache=True)

    assert result["cert_data"]["cached"] is True
    assert "cached.example.com" in result["subdomains"]
    assert any("cache" in note.lower() for note in result["notes"])


def test_run_cert_custom_api_url(monkeypatch: Any) -> None:
    mock_data = json.dumps([]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    called_url = []

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> Any:
        called_url.append(req.full_url)
        return mock_urlopen

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen_func)
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", Path("/nonexistent/cert_cache.json"))

    run_cert("example.com", timeout=1.0, api_url="https://custom.example.com/")

    assert len(called_url) == 1
    assert called_url[0].startswith("https://custom.example.com/")


def test_run_cert_api_fails_offline_fallback(monkeypatch: Any, tmp_path: Any) -> None:
    cached_data = {
        "domain": "example.com",
        "entries": [{"name_value": "cached.example.com"}],
        "count": 1,
        "timestamp": time.time() - 100000,
    }
    cache_file = tmp_path / "cert_cache.json"
    cache_file.write_text(json.dumps({"example.com": cached_data}))

    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", cache_file)

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        result = run_cert("example.com", timeout=1.0, use_cache=True, offline_fallback=True)

    assert result["cert_data"]["cached"] is True
    assert result["cert_data"]["offline_fallback"] is True
    assert "cached.example.com" in result["subdomains"]
    assert any("offline fallback" in note.lower() for note in result["notes"])


def test_run_cert_no_cache(monkeypatch: Any) -> None:
    mock_data = json.dumps([]).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", Path("/nonexistent/cert_cache.json"))

    result = run_cert("example.com", timeout=1.0, use_cache=False)

    assert result["use_cache"] is False


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


def test_format_cert_report_json() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": {
            "domain": "example.com",
            "entries": [{"name_value": "www.example.com"}],
            "count": 1,
            "cached": False,
        },
        "subdomains": ["www.example.com"],
        "notes": [],
    }
    output = format_cert_report_json(data)
    parsed = json.loads(output)
    assert parsed["target"] == "example.com"
    assert parsed["cert_data"]["count"] == 1
    assert parsed["subdomains"] == ["www.example.com"]


def test_format_cert_report_json_non_dict() -> None:
    # Non-dict input should return empty JSON object (line 251)
    output = format_cert_report_json(cast(Any, "not a dict"))
    assert output == "{}"

    output = format_cert_report_json(cast(Any, None))
    assert output == "{}"

    output = format_cert_report_json(cast(Any, 123))
    assert output == "{}"


def test_format_cert_report_json_nonfinite_values_are_strict_json() -> None:
    """Non-finite floats (e.g. a score field from a hostile --api-url CT
    response supplied as a bare Infinity token or 1e999 overflow, or a
    poisoned cache entry) must not leak bare Infinity/NaN into the JSON
    report; finite values stay numeric and the input is not mutated.
    """
    data: dict[str, Any] = {
        "target": "example.com",
        "timeout": 10.0,
        "cert_data": {
            "domain": "example.com",
            "entries": [
                {
                    "name_value": "a.example.com",
                    "score": float("inf"),
                    "ratio": float("nan"),
                    "delta": float("-inf"),
                }
            ],
            "count": 1,
            "cached": False,
        },
        "subdomains": ["a.example.com"],
        "notes": [],
    }
    output = format_cert_report_json(data)
    parsed = _strict_json_loads(output)
    entry = parsed["cert_data"]["entries"][0]
    assert entry["score"] == "Infinity"
    assert entry["ratio"] == "NaN"
    assert entry["delta"] == "-Infinity"
    assert parsed["timeout"] == 10.0
    assert data["cert_data"]["entries"][0]["score"] == float("inf")


def test_format_cert_report_markdown_success() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": {
            "domain": "example.com",
            "entries": [{"name_value": "www.example.com"}],
            "count": 1,
            "cached": False,
        },
        "subdomains": ["www.example.com", "api.example.com"],
        "notes": [],
    }
    output = format_cert_report_markdown(data)
    assert "# ethscan Certificate Transparency Report" in output
    assert "example.com" in output
    assert "93.184.216.34" in output
    assert "2" in output
    assert "www.example.com" in output
    assert "api.example.com" in output


def test_format_cert_report_markdown_fail() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": {
            "domain": "example.com",
            "entries": [],
            "count": 0,
            "error": "Failed to fetch certificate transparency data",
            "cached": False,
        },
        "subdomains": [],
        "notes": [],
    }
    output = format_cert_report_markdown(data)
    assert "Failed to fetch" in output
    assert "No subdomains discovered" in output


def test_format_cert_report_markdown_treats_a_non_list_subdomains_as_empty() -> None:
    """A subdomains value that is not a list is reported as zero, not rendered."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": None,
        "subdomains": "not a list",
        "notes": [],
    }
    output = format_cert_report_markdown(data)
    assert "**Subdomains Found:** 0" in output
    assert "No subdomains discovered" in output


def test_format_cert_report_markdown_no_data() -> None:
    data = {
        "target": "nonexistent.invalid.domain.tld",
        "domain": "nonexistent.invalid.domain.tld",
        "ip": None,
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": None,
        "subdomains": [],
        "notes": ["Could not resolve host"],
    }
    output = format_cert_report_markdown(data)
    assert "nonexistent.invalid.domain.tld" in output
    assert "No subdomains discovered" in output


def test_format_cert_report_markdown_cached() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": {
            "domain": "example.com",
            "entries": [],
            "count": 0,
            "cached": True,
        },
        "subdomains": [],
        "notes": ["Result served from cache"],
    }
    output = format_cert_report_markdown(data)
    assert "**Cached:** Yes" in output


def test_format_cert_report_markdown_offline_fallback() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": {
            "domain": "example.com",
            "entries": [],
            "count": 0,
            "cached": True,
            "offline_fallback": True,
        },
        "subdomains": [],
        "notes": ["API unavailable; used stale cached data (offline fallback)"],
    }
    output = format_cert_report_markdown(data)
    assert "**Offline Fallback:** Yes" in output


def test_format_cert_report_markdown_with_notes() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "timeout": 10.0,
        "use_cache": True,
        "offline_fallback": True,
        "cert_data": {
            "domain": "example.com",
            "entries": [],
            "count": 0,
            "cached": False,
        },
        "subdomains": [],
        "notes": ["Note 1", "Note 2"],
    }
    output = format_cert_report_markdown(data)
    assert "Note 1" in output
    assert "Note 2" in output


def test_format_cert_report_csv() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "1.2.3.4",
        "subdomains": ["www.example.com", "api.example.com"],
    }
    output = format_cert_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "domain", "ip", "subdomain"]
    assert reader[1] == ["example.com", "example.com", "1.2.3.4", "www.example.com"]
    assert reader[2] == ["example.com", "example.com", "1.2.3.4", "api.example.com"]


def test_format_cert_report_csv_empty() -> None:
    data: dict[str, Any] = {
        "target": "example.com",
        "domain": "example.com",
        "ip": None,
        "subdomains": [],
    }
    output = format_cert_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 2  # header + one empty row
    assert reader[1] == ["example.com", "example.com", "", ""]


def test_format_cert_report_markdown_non_dict_data() -> None:
    # Line 250: non-dict data is normalized to empty dict
    output = format_cert_report_markdown(cast(Any, "not a dict"))
    assert "# ethscan Certificate Transparency Report" in output
    assert "## Summary" not in output


def test_format_cert_report_csv_non_dict_data() -> None:
    # Line 305: non-dict data is normalized to empty dict
    output = format_cert_report_csv(cast(Any, "not a dict"))
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "domain", "ip", "subdomain"]
    assert len(reader) == 2  # header + empty row
    assert reader[1] == ["", "", "", ""]


def test_resolver_failure_of_an_unknown_type_is_reported(monkeypatch: Any) -> None:
    """A resolver that fails with an unknown error type is a failed lookup, not a raise."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile resolver")

    monkeypatch.setattr("ethscan.cert.socket.getaddrinfo", boom)

    assert _resolve_host("example.com") is None

    result = run_cert("example.com", use_cache=False, offline_fallback=False)

    assert result["ip"] is None
    assert any("Could not resolve host" in note for note in result["notes"])


def test_resolver_failure_of_unnamed_type_is_reported(monkeypatch: Any) -> None:
    """A resolver that fails with an unnamed error type is reported, not raised.

    A TypeError from getaddrinfo used to escape _resolve_host's narrow except
    tuple and crash run_cert; it is now reported as a failed lookup.
    """

    def boom(*args: Any, **kwargs: Any) -> None:
        raise TypeError("hostile resolver")

    monkeypatch.setattr("ethscan.cert.socket.getaddrinfo", boom)

    assert _resolve_host("example.com") is None

    result = run_cert("example.com", use_cache=False, offline_fallback=False)

    assert result["ip"] is None
    assert any("Could not resolve host" in note for note in result["notes"])
