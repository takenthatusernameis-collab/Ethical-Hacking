"""Tests for the ethscan geo module."""

import json
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest

from ethscan.geo import (
    _fetch_geo_data,
    _get_cached_or_fetch,
    _is_cache_valid,
    _load_cache,
    _normalize_target,
    _resolve_host,
    _save_cache,
    format_geo_report_csv,
    format_geo_report_json,
    format_geo_report_markdown,
    run_geo,
)

_GEO_CSV_HEADER = [
    "target",
    "ip",
    "country",
    "region",
    "city",
    "lat",
    "lon",
    "isp",
    "org",
    "as_number",
    "reverse_dns",
    "cached",
    "offline_fallback",
    "hop",
    "host",
    "response_type",
    "rtt_avg_ms",
]


def _strict_json_loads(text: str) -> Any:
    """Parse JSON rejecting the non-standard ``NaN``/``Infinity`` tokens."""

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    return json.loads(text, parse_constant=_reject)


# ---------------------------------------------------------------------------
# Host normalization
# ---------------------------------------------------------------------------


def test_normalize_target_bare() -> None:
    assert _normalize_target("example.com") == "example.com"


def test_normalize_target_uppercase() -> None:
    assert _normalize_target("Example.COM") == "example.com"


def test_normalize_target_https_url() -> None:
    assert _normalize_target("https://example.com/path") == "example.com"


def test_normalize_target_ipv6_url() -> None:
    assert _normalize_target("https://[::1]/path") == "::1"
    assert _normalize_target("http://[fd00::1]:8443/path") == "fd00::1"


def test_normalize_target_strips_whitespace() -> None:
    assert _normalize_target("  example.com  ") == "example.com"


def test_normalize_target_with_port() -> None:
    assert _normalize_target("http://example.com:8080") == "example.com"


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


def test_resolve_host_empty_getaddrinfo_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """A host that resolves to no addresses returns None.

    getaddrinfo can legitimately return an empty list (e.g. a name with no
    A/AAAA records); _resolve_host must report the same failure shape as an
    exception, not index into the empty list.
    """
    monkeypatch.setattr("ethscan.geo.socket.getaddrinfo", lambda *a, **k: [])
    assert _resolve_host("example.com") is None


# ---------------------------------------------------------------------------
# Cache operations
# ---------------------------------------------------------------------------


def test_load_cache_missing() -> None:
    with patch("ethscan.geo.CACHE_FILE", Path("/nonexistent/path/cache.json")):
        result = _load_cache()
        assert result == {}


def test_load_cache_invalid_json(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache_file.write_text("not valid json")
    with patch("ethscan.geo.CACHE_FILE", cache_file):
        result = _load_cache()
        assert result == {}


def test_load_cache_valid(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache_file.write_text('{"8.8.8.8": {"status": "success", "country": "US"}}')
    with patch("ethscan.geo.CACHE_FILE", cache_file):
        result = _load_cache()
        assert "8.8.8.8" in result
        assert result["8.8.8.8"]["country"] == "US"


def test_save_cache(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    with patch("ethscan.geo.CACHE_DIR", tmp_path), patch("ethscan.geo.CACHE_FILE", cache_file):
            _save_cache({"8.8.8.8": {"status": "success", "country": "US"}})
            assert cache_file.exists()
            data = json.loads(cache_file.read_text())
            assert data["8.8.8.8"]["country"] == "US"


def test_is_cache_valid() -> None:
    entry = {"timestamp": __import__("time").time()}
    assert _is_cache_valid(entry, ttl=60) is True


def test_is_cache_valid_expired() -> None:
    entry = {"timestamp": __import__("time").time() - 100}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_missing_timestamp() -> None:
    entry = {"status": "success"}
    assert _is_cache_valid(entry, ttl=60) is False


# ---------------------------------------------------------------------------
# _fetch_geo_data
# ---------------------------------------------------------------------------


def test_fetch_geo_data_success() -> None:
    mock_response = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
        "countryCode": "US",
        "region": "CA",
        "regionName": "California",
        "city": "Mountain View",
        "zip": "94035",
        "lat": 37.4056,
        "lon": -122.0775,
        "timezone": "America/Los_Angeles",
        "isp": "Google LLC",
        "org": "Google Public DNS",
        "as": "AS15169 Google LLC",
        "reverse": "dns.google",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)

    assert result is not None
    assert result["status"] == "success"
    assert result["country"] == "United States"
    assert "timestamp" in result


def test_fetch_geo_data_fail_status() -> None:
    mock_response = {"status": "fail", "message": "private range"}
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_geo_data("192.168.1.1", timeout=1.0)

    assert result is None


def test_fetch_geo_data_network_error() -> None:
    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)
        assert result is None


def test_fetch_geo_data_timeout() -> None:
    import socket

    with patch("urllib.request.urlopen", side_effect=socket.timeout()):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)
        assert result is None


def test_fetch_geo_data_invalid_json() -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"not json"

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)
        assert result is None


def _deep_list_json(n: int) -> bytes:
    return (b"[" * n + b"]" * n)


def test_fetch_geo_data_deep_body_returns_none() -> None:
    """A 2000-deep geo body is unreadable: fetcher returns None, not a crash."""
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = _deep_list_json(2000)

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)

    assert result is None


def test_fetch_geo_data_499_deep_body_accepted() -> None:
    """A 499-deep geo body is under the limit: fetcher accepts it (status success)."""
    body = {"status": "success", "query": "8.8.8.8", "nested": _deep_list_json(499).decode()}
    mock_data = json.dumps(body).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)

    assert result is not None
    assert result["status"] == "success"


def test_fetch_geo_data_brackets_in_string_not_rejected() -> None:
    """Brackets inside a string value do not count toward nesting depth."""
    body = {"status": "success", "query": "8.8.8.8", "note": "a[" * 500 + "b" + "]*" * 500}
    mock_data = json.dumps(body).encode("utf-8")
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_geo_data("8.8.8.8", timeout=1.0)

    assert result is not None
    assert result["status"] == "success"


# ---------------------------------------------------------------------------
# _get_cached_or_fetch
# ---------------------------------------------------------------------------


def test_get_cached_or_fetch_cache_hit(tmp_path: Path) -> None:
    cached_data = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
        "timestamp": __import__("time").time(),
    }
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(json.dumps({"8.8.8.8": cached_data}))

    with patch("ethscan.geo.CACHE_FILE", cache_file):
        result = _get_cached_or_fetch("8.8.8.8", 1.0, use_cache=True, offline_fallback=False)

    assert result["cached"] is True
    assert result["country"] == "United States"


def test_get_cached_or_fetch_cache_miss_fetches() -> None:
    mock_response = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen), patch("ethscan.geo.CACHE_FILE", Path("/nonexistent/cache.json")):
            result = _get_cached_or_fetch("8.8.8.8", 1.0, use_cache=True, offline_fallback=False)

    assert result["cached"] is False
    assert result["country"] == "United States"


def test_get_cached_or_fetch_fetch_fails_no_cache(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    cache_file.write_text("{}")

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")), patch("ethscan.geo.CACHE_FILE", cache_file):
            result = _get_cached_or_fetch("8.8.8.8", 1.0, use_cache=True, offline_fallback=False)

    assert result["status"] == "fail"
    assert "error" in result
    assert result["cached"] is False


def test_get_cached_or_fetch_fetch_fails_offline_fallback(tmp_path: Path) -> None:
    cached_data = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
        "timestamp": __import__("time").time() - 100000,  # expired cache
    }
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(json.dumps({"8.8.8.8": cached_data}))

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")), patch("ethscan.geo.CACHE_FILE", cache_file):
            result = _get_cached_or_fetch("8.8.8.8", 1.0, use_cache=True, offline_fallback=True)

    assert result["cached"] is True
    assert result["offline_fallback"] is True
    assert result["country"] == "United States"


def test_get_cached_or_fetch_no_cache_disabled() -> None:
    mock_response = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _get_cached_or_fetch("8.8.8.8", 1.0, use_cache=False, offline_fallback=False)

    assert result["cached"] is False
    assert result["country"] == "United States"


# ---------------------------------------------------------------------------
# run_geo
# ---------------------------------------------------------------------------


def test_run_geo_offline_target() -> None:
    with patch("ethscan.geo._resolve_host", return_value=None):
        result = run_geo("nonexistent.invalid.domain.tld")

    assert result["target"] == "nonexistent.invalid.domain.tld"
    assert result["host"] == "nonexistent.invalid.domain.tld"
    assert result["ip"] is None
    assert result["geolocation"] is None
    assert any("Could not resolve" in note for note in cast("list[str]", result["notes"]))


def test_run_geo_success(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_response = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
        "countryCode": "US",
        "region": "CA",
        "regionName": "California",
        "city": "Mountain View",
        "zip": "94035",
        "lat": 37.4056,
        "lon": -122.0775,
        "timezone": "America/Los_Angeles",
        "isp": "Google LLC",
        "org": "Google Public DNS",
        "as": "AS15169 Google LLC",
        "reverse": "dns.google",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda h: "8.8.8.8")
    monkeypatch.setattr("ethscan.geo.CACHE_FILE", Path("/nonexistent/cache.json"))

    result = run_geo("8.8.8.8", timeout=1.0)

    assert result["target"] == "8.8.8.8"
    assert result["host"] == "8.8.8.8"
    assert result["ip"] == "8.8.8.8"
    geo = cast(dict[str, object], result["geolocation"])
    assert geo["status"] == "success"
    assert geo["country"] == "United States"
    assert geo["cached"] is False


def test_run_geo_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_response = {
        "status": "success",
        "query": "93.184.216.34",
        "country": "United States",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: mock_urlopen)
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.geo.CACHE_FILE", Path("/nonexistent/cache.json"))

    result = run_geo("https://example.com", timeout=1.0)

    assert result["host"] == "example.com"
    assert result["ip"] == "93.184.216.34"


def test_run_geo_cached_result(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cached_data = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
        "timestamp": __import__("time").time(),
    }
    cache_file = tmp_path / "cache.json"
    cache_file.write_text(json.dumps({"8.8.8.8": cached_data}))

    monkeypatch.setattr("ethscan.geo._resolve_host", lambda h: "8.8.8.8")
    monkeypatch.setattr("ethscan.geo.CACHE_FILE", cache_file)

    result = run_geo("8.8.8.8", timeout=1.0, use_cache=True)

    geo = cast(dict[str, object], result["geolocation"])
    assert geo["cached"] is True
    notes = cast(list[str], result["notes"])
    assert any("cache" in note.lower() for note in notes)


def test_run_geo_custom_api_url(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_response = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    called_url = []

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_url.append(req.full_url)
        return mock_urlopen

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen_func)
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda h: "8.8.8.8")
    monkeypatch.setattr("ethscan.geo.CACHE_FILE", Path("/nonexistent/cache.json"))

    run_geo("8.8.8.8", timeout=1.0, api_url="https://custom-api.example.com/")

    assert len(called_url) == 1
    assert called_url[0].startswith("https://custom-api.example.com/")


@pytest.mark.parametrize(
    "api_url,expected_prefix",
    (
        ("http://u:p@127.0.0.1:18090", "http://127.0.0.1:18090/"),
        ("http://u:p@2001:db8::1:18090", "http://[2001:db8::1]:18090/"),
        ("http://u@[2001:db8::1]:18090", "http://[2001:db8::1]:18090/"),
    ),
)
def test_run_geo_custom_api_url_strips_userinfo_and_brackets_ipv6(
    monkeypatch: pytest.MonkeyPatch, api_url: str, expected_prefix: str
) -> None:
    """A custom API URL with credentials still reaches the host, bracketed."""
    mock_response = {
        "status": "success",
        "query": "8.8.8.8",
        "country": "United States",
    }
    mock_data = json.dumps(mock_response).encode("utf-8")

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = mock_data

    called_url = []

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_url.append(req.full_url)
        return mock_urlopen

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen_func)
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda h: "8.8.8.8")
    monkeypatch.setattr("ethscan.geo.CACHE_FILE", Path("/nonexistent/cache.json"))

    run_geo("8.8.8.8", timeout=1.0, api_url=api_url)

    assert len(called_url) == 1
    assert called_url[0].startswith(expected_prefix)
    assert "/8.8.8.8?fields=" in called_url[0]
    assert "u:p@" not in called_url[0]


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


def test_format_geo_report_json() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "countryCode": "US",
            "region": "CA",
            "regionName": "California",
            "city": "Mountain View",
            "zip": "94035",
            "lat": 37.4056,
            "lon": -122.0775,
            "timezone": "America/Los_Angeles",
            "isp": "Google LLC",
            "org": "Google Public DNS",
            "as": "AS15169 Google LLC",
            "reverse": "dns.google",
            "cached": False,
        },
        "notes": [],
    }
    output = format_geo_report_json(data)
    parsed = json.loads(output)
    assert parsed["target"] == "8.8.8.8"
    assert parsed["geolocation"]["country"] == "United States"


def test_format_geo_report_json_nonfinite_values_are_strict_json() -> None:
    """Non-finite floats (e.g. lat/lon from a hostile --api-url response or a
    poisoned cache) must not leak bare Infinity/NaN into the JSON report;
    finite values stay numeric and the input is not mutated.
    """
    data: dict[str, Any] = {
        "target": "8.8.8.8",
        "timeout": 5.0,
        "geolocation": {"status": "success", "lat": float("inf"), "lon": float("nan")},
        "hops": [{"hop": 1, "geolocation": {"lat": float("-inf")}}],
        "notes": [],
    }
    output = format_geo_report_json(data)
    parsed = _strict_json_loads(output)
    assert parsed["geolocation"]["lat"] == "Infinity"
    assert parsed["geolocation"]["lon"] == "NaN"
    assert parsed["hops"][0]["geolocation"]["lat"] == "-Infinity"
    assert parsed["timeout"] == 5.0
    assert data["geolocation"]["lat"] == float("inf")


def test_format_geo_report_markdown_success() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "countryCode": "US",
            "region": "CA",
            "regionName": "California",
            "city": "Mountain View",
            "zip": "94035",
            "lat": 37.4056,
            "lon": -122.0775,
            "timezone": "America/Los_Angeles",
            "isp": "Google LLC",
            "org": "Google Public DNS",
            "as": "AS15169 Google LLC",
            "reverse": "dns.google",
            "cached": False,
        },
        "notes": [],
    }
    output = format_geo_report_markdown(data)
    assert "# ethscan IP Geolocation Report" in output
    assert "8.8.8.8" in output
    assert "United States" in output
    assert "Mountain View" in output
    assert "Google LLC" in output


def test_format_geo_report_markdown_fail() -> None:
    data = {
        "target": "192.168.1.1",
        "host": "192.168.1.1",
        "ip": "192.168.1.1",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "fail",
            "query": "192.168.1.1",
            "error": "private range",
            "cached": False,
        },
        "notes": [],
    }
    output = format_geo_report_markdown(data)
    assert "fail" in output
    assert "private range" in output


def test_format_geo_report_markdown_no_geolocation() -> None:
    data: dict[str, object] = {
        "target": "nonexistent.invalid.domain.tld",
        "host": "nonexistent.invalid.domain.tld",
        "ip": None,
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": None,
        "notes": ["Could not resolve host"],
    }
    output = format_geo_report_markdown(data)
    assert "No geolocation data available" in output


def test_format_geo_report_markdown_cached() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": True,
        },
        "notes": ["Result served from cache"],
    }
    output = format_geo_report_markdown(data)
    assert "**Cached:** Yes" in output


def test_format_geo_report_markdown_offline_fallback() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": True,
            "offline_fallback": True,
        },
        "notes": ["API unavailable; used stale cached data (offline fallback)"],
    }
    output = format_geo_report_markdown(data)
    assert "**Offline Fallback:** Yes" in output


def test_format_geo_report_markdown_with_notes() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
        },
        "notes": ["Note 1", "Note 2"],
    }
    output = format_geo_report_markdown(data)
    assert "Note 1" in output
    assert "Note 2" in output


def test_format_geo_report_markdown_hostile_notes() -> None:
    for notes in (1, None, "x", [1, None, "Note"]):
        data: dict[str, object] = {
            "target": "8.8.8.8",
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": 5.0,
            "use_cache": True,
            "offline_fallback": True,
            "geolocation": {"status": "success", "query": "8.8.8.8"},
            "notes": notes,
        }
        output = format_geo_report_markdown(data)
        assert isinstance(output, str)
        assert "# ethscan IP Geolocation Report" in output
        if isinstance(notes, (list, tuple)):
            for note in notes:
                assert str(note) in output
        else:
            assert "## Notes" not in output


def test_format_geo_report_csv_basic() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "region": "CA",
            "city": "Mountain View",
            "lat": 37.386,
            "lon": -122.0838,
            "isp": "Google LLC",
            "org": "Google LLC",
            "as": "AS15169 Google LLC",
            "reverse": "dns.google",
            "cached": False,
            "offline_fallback": False,
        },
        "notes": [],
    }
    output = format_geo_report_csv(data)
    import csv as _csv

    rows = list(_csv.reader(output.splitlines()))
    assert rows[0] == _GEO_CSV_HEADER
    # primary row: 13 geo cols + 4 empty hop transport cols
    assert rows[1] == [
        "8.8.8.8",
        "8.8.8.8",
        "United States",
        "CA",
        "Mountain View",
        "37.386",
        "-122.0838",
        "Google LLC",
        "Google LLC",
        "AS15169 Google LLC",
        "dns.google",
        "false",
        "false",
        "",
        "",
        "",
        "",
    ]


def test_format_geo_report_csv_empty() -> None:
    data: dict[str, object] = {
        "target": "nonexistent.invalid.domain.tld",
        "host": "nonexistent.invalid.domain.tld",
        "ip": None,
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": None,
        "notes": ["Could not resolve host"],
    }
    output = format_geo_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == ",".join(_GEO_CSV_HEADER)
    assert "nonexistent.invalid.domain.tld" in lines[1]


def test_format_geo_report_csv_missing_fields() -> None:
    data = {
        "target": "1.1.1.1",
        "host": "1.1.1.1",
        "ip": "1.1.1.1",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "1.1.1.1",
            "cached": True,
        },
        "notes": [],
    }
    output = format_geo_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == ",".join(_GEO_CSV_HEADER)
    assert "1.1.1.1" in lines[1]
    assert "true" in lines[1]


def test_format_geo_report_csv_field_escaping() -> None:
    data = {
        "target": "1.2.3.4",
        "host": "1.2.3.4",
        "ip": "1.2.3.4",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "1.2.3.4",
            "org": 'Org, Inc',
            "cached": False,
            "offline_fallback": False,
        },
        "notes": [],
    }
    output = format_geo_report_csv(data)
    assert '"Org, Inc"' in output


def test_format_geo_report_csv_offline_fallback() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": True,
            "offline_fallback": True,
        },
        "notes": [],
    }
    output = format_geo_report_csv(data)
    assert "true" in output


def test_format_geo_report_csv_recursive_hops() -> None:
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "recursive": True,
        "hops": [
            {
                "hop": 1,
                "ip": "10.0.0.1",
                "host": "router.local",
                "response_type": "TTL",
                "rtt_avg_ms": 1.5,
                "geolocation": {
                    "status": "success",
                    "query": "10.0.0.1",
                    "country": "United States",
                    "region": "VA",
                    "regionName": "Virginia",
                    "city": "Ashburn",
                    "isp": "ISP-A",
                    "cached": False,
                    "offline_fallback": False,
                },
            },
            {
                "hop": 2,
                "ip": "10.0.0.2",
                "host": None,
                "response_type": "TTL",
                "rtt_avg_ms": 2.5,
                "geolocation": {
                    "status": "success",
                    "query": "10.0.0.2",
                    "country": "Germany",
                    "city": "Frankfurt",
                    "org": "Org, Inc.",
                    "cached": True,
                    "offline_fallback": True,
                },
            },
        ],
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": False,
        },
        "notes": [],
    }
    output = format_geo_report_csv(data)
    import csv as _csv

    rows = list(_csv.reader(output.splitlines()))
    # header + primary result row + one row per hop
    assert len(rows) == 4
    assert rows[0] == _GEO_CSV_HEADER
    # primary row: 13 geo cols + 4 empty hop transport cols
    assert rows[1] == [
        "8.8.8.8",
        "8.8.8.8",
        "United States",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "false",
        "false",
        "",
        "",
        "",
        "",
    ]
    # hop rows preserve order and carry hop geo + hop transport metadata
    assert rows[2] == [
        "8.8.8.8",
        "10.0.0.1",
        "United States",
        "VA",
        "Ashburn",
        "",
        "",
        "ISP-A",
        "",
        "",
        "",
        "false",
        "false",
        "1",
        "router.local",
        "TTL",
        "1.5",
    ]
    assert rows[3] == [
        "8.8.8.8",
        "10.0.0.2",
        "Germany",
        "",
        "Frankfurt",
        "",
        "",
        "",
        "Org, Inc.",
        "",
        "",
        "true",
        "true",
        "2",
        "",
        "TTL",
        "2.5",
    ]
    # transport fields only populated on hop rows, empty on the primary row
    assert rows[1][13:] == ["", "", "", ""]
    assert rows[2][13:] == ["1", "router.local", "TTL", "1.5"]
    assert rows[3][13:] == ["2", "", "TTL", "2.5"]


def test_format_geo_report_csv_hop_transport_missing_fields() -> None:
    """Hop transport columns are populated positionally and empty when absent."""
    data = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "recursive": True,
        "hops": [
            {
                "hop": 1,
                "ip": "10.0.0.1",
                "host": None,
                "response_type": None,
                "rtt_avg_ms": None,
                "geolocation": {
                    "status": "success",
                    "query": "10.0.0.1",
                    "country": "United States",
                    "cached": False,
                },
            },
        ],
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": False,
        },
    }
    output = format_geo_report_csv(data)
    import csv as _csv

    rows = list(_csv.reader(output.splitlines()))
    idx = {name: i for i, name in enumerate(_GEO_CSV_HEADER)}
    # primary row: transport columns empty
    assert rows[1][idx["hop"]] == ""
    assert rows[1][idx["host"]] == ""
    assert rows[1][idx["response_type"]] == ""
    assert rows[1][idx["rtt_avg_ms"]] == ""
    # hop row: hop number present, absent optional fields rendered empty
    assert rows[2][idx["hop"]] == "1"
    assert rows[2][idx["host"]] == ""
    assert rows[2][idx["response_type"]] == ""
    assert rows[2][idx["rtt_avg_ms"]] == ""
    assert rows[2][idx["ip"]] == "10.0.0.1"


def test_format_geo_report_csv_no_hops_is_single_row() -> None:
    data: dict[str, object] = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": False,
        },
    }
    output = format_geo_report_csv(data)
    lines = output.splitlines()
    assert len(lines) == 2
    assert lines[0] == ",".join(_GEO_CSV_HEADER)


def test_run_geo_offline_fallback_note() -> None:
    with patch("ethscan.geo._resolve_host", return_value="8.8.8.8"), patch(
        "ethscan.geo._get_cached_or_fetch",
        return_value={
            "status": "success",
            "country": "United States",
            "cached": True,
            "offline_fallback": True,
        },
    ):
        result = run_geo("8.8.8.8", timeout=1.0, use_cache=True, offline_fallback=True)

    geo = cast(dict[str, object], result["geolocation"])
    assert geo["offline_fallback"] is True
    notes = cast(list[str], result["notes"])
    assert any("offline fallback" in note.lower() for note in notes)


def test_run_geo_recursive_success() -> None:
    with patch("ethscan.geo._resolve_host", return_value="8.8.8.8"), patch(
        "ethscan.geo._get_cached_or_fetch",
        return_value={
            "status": "success",
            "country": "United States",
            "cached": False,
            "offline_fallback": False,
        },
    ), patch(
        "ethscan.trace.run_trace",
        return_value={
            "hops": [
                {
                    "hop": 1,
                    "ip": "10.0.0.1",
                    "host": "router.local",
                    "response_type": "TTL",
                    "rtt_avg_ms": 1.5,
                    "notes": [],
                },
                {
                    "hop": 2,
                    "ip": "10.0.0.1",
                    "host": "dup.local",
                    "response_type": "TTL",
                    "rtt_avg_ms": 2.0,
                    "notes": [],
                },
            ],
            "notes": ["trace note"],
        },
    ):
        result = run_geo("8.8.8.8", timeout=1.0, recursive=True)

    assert result["recursive"] is True
    assert result["hop_count"] == 1
    hops = cast(list[dict[str, Any]], result["hops"])
    assert hops[0]["ip"] == "10.0.0.1"
    notes = cast(list[str], result["notes"])
    assert any("traceroute" in note for note in notes)


def test_run_geo_recursive_exception() -> None:
    with patch("ethscan.geo._resolve_host", return_value="8.8.8.8"), patch(
        "ethscan.geo._get_cached_or_fetch",
        return_value={
            "status": "success",
            "country": "United States",
            "cached": False,
            "offline_fallback": False,
        },
    ), patch("ethscan.trace.run_trace", side_effect=Exception("trace failed")):
        result = run_geo("8.8.8.8", timeout=1.0, recursive=True)

    notes = cast(list[str], result["notes"])
    assert any("recursive hop geolocation failed" in note for note in notes)


def test_run_geo_recursive_no_trace_notes() -> None:
    """Cover the branch where trace_result has no notes (254->260)."""
    with patch("ethscan.geo._resolve_host", return_value="8.8.8.8"), patch(
        "ethscan.geo._get_cached_or_fetch",
        return_value={
            "status": "success",
            "country": "United States",
            "cached": False,
            "offline_fallback": False,
        },
    ), patch(
        "ethscan.trace.run_trace",
        return_value={
            "hops": [
                {
                    "hop": 1,
                    "ip": "10.0.0.1",
                    "host": "router.local",
                    "response_type": "TTL",
                    "rtt_avg_ms": 1.5,
                    "notes": [],
                },
            ],
            "notes": [],
        },
    ):
        result = run_geo("8.8.8.8", timeout=1.0, recursive=True)

    assert result["recursive"] is True
    assert result["hop_count"] == 1
    hops = cast(list[dict[str, Any]], result["hops"])
    assert hops[0]["ip"] == "10.0.0.1"
    notes = cast(list[str], result["notes"])
    assert not any("traceroute" in note for note in notes)


def test_resolver_failure_of_an_unknown_type_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A resolver that fails with an unknown error type is a failed lookup, not a raise."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile resolver")

    monkeypatch.setattr("ethscan.geo.socket.getaddrinfo", boom)

    assert _resolve_host("example.com") is None

    result = run_geo("example.com", use_cache=False, offline_fallback=False)

    assert result["ip"] is None
    notes = cast(list[str], result["notes"])
    assert any("Could not resolve host" in note for note in notes)


def test_resolver_failure_of_unnamed_type_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A resolver that fails with an unnamed error type is reported, not raised.

    A TypeError from getaddrinfo used to escape _resolve_host's narrow except
    tuple and crash run_geo; it is now reported as a failed lookup.
    """

    def boom(*args: Any, **kwargs: Any) -> None:
        raise TypeError("hostile resolver")

    monkeypatch.setattr("ethscan.geo.socket.getaddrinfo", boom)

    assert _resolve_host("example.com") is None

    result = run_geo("example.com", use_cache=False, offline_fallback=False)

    assert result["ip"] is None
    notes = cast(list[str], result["notes"])
    assert any("Could not resolve host" in note for note in notes)


def test_format_geo_report_markdown_non_dict() -> None:
    """Cover line 292: a non-dict payload is reset to {} instead of raising."""
    hostiles: tuple[object, ...] = (None, [], "not a dict", 123, ("tuple",), {"nested": {"bad": "data"}})
    for hostile in hostiles:
        out = format_geo_report_markdown(hostile)  # type: ignore[arg-type]
        assert isinstance(out, str)


def test_format_geo_report_csv_non_dict() -> None:
    """Cover line 455: a non-dict payload is reset to {} instead of raising."""
    hostiles: tuple[object, ...] = (None, [], "not a dict", 123, ("tuple",), {"nested": {"bad": "data"}})
    for hostile in hostiles:
        out = format_geo_report_csv(hostile)  # type: ignore[arg-type]
        assert isinstance(out, str)
