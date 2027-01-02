"""Tests for the ethscan mac module."""

import csv
import io
import json
import math
import time
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest

from ethscan.mac import (
    _extract_oui,
    _fetch_mac_data,
    _get_cached_or_fetch,
    _is_cache_valid,
    _is_mac_address,
    _load_cache,
    _normalize_target,
    _resolve_host,
    _save_cache,
    _strip_mac_port,
    format_mac_report_csv,
    format_mac_report_json,
    format_mac_report_markdown,
    run_mac,
)
from ethscan.target import TargetSpecError


def _strict_json_loads(text: str) -> Any:
    """Parse JSON rejecting the non-standard ``NaN``/``Infinity`` tokens."""

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    return json.loads(text, parse_constant=_reject)


# ---------------------------------------------------------------------------
# Target normalization
# ---------------------------------------------------------------------------


def test_normalize_target_bare_mac() -> None:
    assert _normalize_target("00:1A:2B:3C:4D:5E") == "00:1a:2b:3c:4d:5e"


def test_normalize_target_dashes() -> None:
    assert _normalize_target("00-1A:2B-3C:4D-5E") == "00-1a:2b-3c:4d-5e"


def test_normalize_target_strips_whitespace() -> None:
    assert _normalize_target("  00:1A:2B:3C:4D:5E  ") == "00:1a:2b:3c:4d:5e"


def test_normalize_target_url() -> None:
    result = _normalize_target("https://example.com/path")
    assert result == "example.com"


def test_normalize_target_hostname() -> None:
    assert _normalize_target("example.com") == "example.com"


def test_normalize_target_ip() -> None:
    assert _normalize_target("8.8.8.8") == "8.8.8.8"


def test_normalize_target_ipv6_url() -> None:
    assert _normalize_target("https://[::1]/path") == "::1"
    assert _normalize_target("http://[fd00::1]:8443/path") == "fd00::1"


def test_normalize_target_strips_bare_host_suffix() -> None:
    """mac's documented target form carries no port, so a bare ``host:suffix``
    is normalized to the host part (matching ``normalize_host``'s
    single-colon-suffix handling) rather than being passed through raw.

    A valid target port is ignored the same way; only colon-separated MACs and
    ``MAC:port`` are preserved whole. IPv6 literals (which contain colons) are
    not stripped.
    """
    assert _normalize_target("host:notaport") == "host"
    assert _normalize_target("example.com:8080") == "example.com"
    assert _normalize_target("HOST:NOTAPORT") == "host"
    # IPv6 literals and MACs are preserved whole.
    assert _normalize_target("::1") == "::1"
    assert _normalize_target("fd00::1") == "fd00::1"
    assert _normalize_target("00:1A:2B:3C:4D:5E") == "00:1a:2b:3c:4d:5e"
    assert _normalize_target("00:1A:2B:3C:4D:5E:8080") == "00:1a:2b:3c:4d:5e"
    # A bracketed IPv6 with a port keeps its form (not a single-colon host).
    assert _normalize_target("[fd00::1]:8443") == "[fd00::1]:8443"
    # A port-only suffix (``:port``) has no host to keep; it is a usage
    # error rather than a host that can be resolved.
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target(":notaport")
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target(":6379")
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target(":")


def test_normalize_target_rejects_empty_target() -> None:
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target("")
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target("   ")
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target("https://")
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target(":6379")
    with pytest.raises(Exception, match="Could not parse host from target"):
        _normalize_target(":")


def test_normalize_target_url_with_colon_mac() -> None:
    """A colon-separated MAC in a URL authority is kept whole.

    ``urllib.parse`` splits the authority at the first colon, so
    ``https://00:1A:2B:3C:4D:5E/`` parses with ``hostname == "00"`` and a
    bogus port. When the parsed hostname is not a MAC but the full authority
    is, the authority is used instead, so the MAC is preserved.
    """
    assert _normalize_target("https://00:1A:2B:3C:4D:5E/") == "00:1a:2b:3c:4d:5e"
    assert _normalize_target("https://00-1A-2B-3C-4D-5E/") == "00-1a-2b-3c-4d-5e"
    assert _normalize_target("https://00.1A.2B.3C.4D.5E/") == "00.1a.2b.3c.4d.5e"
    assert _normalize_target("https://001A2B3C4D5E/") == "001a2b3c4d5e"


def test_run_mac_url_with_colon_mac(monkeypatch: Any) -> None:
    """run_mac normalizes a URL whose authority is a colon-separated MAC."""
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: pytest.fail("hostname must not be resolved"))
    monkeypatch.setattr("ethscan.mac._get_cached_or_fetch",
                        lambda *a, **kw: {"mac": "00:1a:2b:3c:4d:5e", "vendor": "Cisco", "cached": False})

    result = run_mac("https://00:1A:2B:3C:4D:5E/", timeout=1.0, use_cache=False)

    assert result["target"] == "https://00:1A:2B:3C:4D:5E/"
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["oui"] == "001a2b"
    assert result["mac_data"]["vendor"] == "Cisco"


def test_normalize_target_url_with_colon_mac_and_port() -> None:
    """A colon-separated MAC in a URL authority with a trailing port is preserved.

    ``urllib.parse`` keeps the port in the netloc, so
    ``https://00:1A:2B:3C:4D:5E:8080/`` must yield the MAC itself, not the
    first octet ``00`` that ``parsed.hostname`` would give.
    """
    assert _normalize_target("https://00:1A:2B:3C:4D:5E:8080/") == "00:1a:2b:3c:4d:5e"
    assert _normalize_target("https://00-1A-2B-3C-4D-5E:8080/") == "00-1a-2b-3c-4d-5e"
    assert _normalize_target("https://00.1A.2B.3C.4D.5E:8080/") == "00.1a.2b.3c.4d.5e"
    assert _normalize_target("https://001A2B3C4D5E:8080/") == "001a2b3c4d5e"
    # A bare MAC:port target is normalized the same way.
    assert _normalize_target("00:1A:2B:3C:4D:5E:8080") == "00:1a:2b:3c:4d:5e"


def test_run_mac_url_with_colon_mac_and_port(monkeypatch: Any) -> None:
    """run_mac normalizes a URL whose authority is a colon-separated MAC + port."""
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: pytest.fail("hostname must not be resolved"))
    monkeypatch.setattr("ethscan.mac._get_cached_or_fetch",
                        lambda *a, **kw: {"mac": "00:1a:2b:3c:4d:5e", "vendor": "Cisco", "cached": False})

    result = run_mac("https://00:1A:2B:3C:4D:5E:8080/", timeout=1.0, use_cache=False)

    assert result["target"] == "https://00:1A:2B:3C:4D:5E:8080/"
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["oui"] == "001a2b"
    assert result["mac_data"]["vendor"] == "Cisco"


def test_strip_mac_port() -> None:
    """_strip_mac_port drops a trailing port from a MAC and leaves non-MACs alone."""
    assert _strip_mac_port("00:1A:2B:3C:4D:5E:8080") == "00:1A:2B:3C:4D:5E"
    assert _strip_mac_port("00:1a:2b:3c:4d:5e:1") == "00:1a:2b:3c:4d:5e"
    assert _strip_mac_port("00-1A-2B-3C-4D-5E:8080") == "00-1A-2B-3C-4D-5E"
    assert _strip_mac_port("00.1A.2B.3C.4D.5E:8080") == "00.1A.2B.3C.4D.5E"
    assert _strip_mac_port("001A2B3C4D5E:8080") == "001A2B3C4D5E"
    # Non-MAC values are returned unchanged.
    assert _strip_mac_port("example.com:8080") == "example.com:8080"
    assert _strip_mac_port("8.8.8.8:53") == "8.8.8.8:53"
    assert _strip_mac_port("[fd00::1]:8443") == "[fd00::1]:8443"
    assert _strip_mac_port("") == ""
    assert _strip_mac_port("00:1a:2b:3c:4d:5e") == "00:1a:2b:3c:4d:5e"


def test_normalize_target_url_with_colon_mac_and_no_port_falls_back_to_netloc() -> None:
    """A URL whose authority is a MAC without a port uses the raw netloc.

    This exercises the ``elif _is_mac_address(parsed.netloc)`` branch, which
    is reached when the netloc is already a valid MAC (no port to strip).
    """
    assert _normalize_target("https://00-1A-2B-3C-4D-5E/") == "00-1a-2b-3c-4d-5e"
    assert _normalize_target("https://00.1A.2B.3C.4D.5E/") == "00.1a.2b.3c.4d.5e"
    assert _normalize_target("https://001A2B3C4D5E/") == "001a2b3c4d5e"


def test_normalize_target_url_with_userinfo_and_colon_mac() -> None:
    """A colon-separated MAC in a URL authority is preserved even with userinfo.

    ``urllib.parse`` keeps userinfo in the netloc and truncates the host at the
    last colon, so ``https://user:pass@00:1A:2B:3C:4D:5E:8080/`` would
    otherwise be reduced to the first octet. The authority (minus userinfo) is
    used as the MAC candidate, so the MAC survives.
    """
    assert _normalize_target("https://user:pass@00:1A:2B:3C:4D:5E/") == "00:1a:2b:3c:4d:5e"
    assert _normalize_target("https://user:pass@00:1A:2B:3C:4D:5E:8080/") == "00:1a:2b:3c:4d:5e"
    assert _normalize_target("https://user:pass@00-1A-2B-3C-4D-5E:8080/") == "00-1a-2b-3c-4d-5e"
    # Non-MAC hostnames with userinfo keep their parsed host (not the port).
    assert _normalize_target("https://user:pass@example.com:8080/") == "example.com"
    assert _normalize_target("https://user:pass@[::1]:8080/") == "::1"


def test_run_mac_url_with_userinfo_and_colon_mac(monkeypatch: Any) -> None:
    """run_mac resolves a URL whose authority is a MAC with userinfo."""
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: pytest.fail("hostname must not be resolved"))
    monkeypatch.setattr("ethscan.mac._get_cached_or_fetch",
                        lambda *a, **kw: {"mac": "00:1a:2b:3c:4d:5e", "vendor": "Cisco", "cached": False})

    result = run_mac("https://user:pass@00:1A:2B:3C:4D:5E:8080/", timeout=1.0, use_cache=False)

    assert result["target"] == "https://user:pass@00:1A:2B:3C:4D:5E:8080/"
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["oui"] == "001a2b"
    assert result["mac_data"]["vendor"] == "Cisco"


# ---------------------------------------------------------------------------
# Host resolution
# ---------------------------------------------------------------------------


def test_resolve_host_ip() -> None:
    result = _resolve_host("127.0.0.1")
    assert result == "127.0.0.1"


def test_resolve_host_localhost() -> None:
    result = _resolve_host("localhost")
    assert result == "127.0.0.1"


def test_resolve_host_invalid() -> None:
    result = _resolve_host("nonexistent.invalid.domain.tld")
    assert result is None


# ---------------------------------------------------------------------------
# Cache operations
# ---------------------------------------------------------------------------


def test_load_cache_missing() -> None:
    with patch("ethscan.mac.CACHE_FILE", Path("/nonexistent/path/mac_cache.json")):
        result = _load_cache()
        assert result == {}


def test_load_cache_invalid_json(tmp_path: Any) -> None:
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text("not valid json")
    with patch("ethscan.mac.CACHE_FILE", cache_file):
        result = _load_cache()
        assert result == {}


def test_load_cache_valid(tmp_path: Any) -> None:
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text('{"00:1a:2b:3c:4d:5e": {"vendor": "Cisco"}}')
    with patch("ethscan.mac.CACHE_FILE", cache_file):
        result = _load_cache()
        assert "00:1a:2b:3c:4d:5e" in result
        assert result["00:1a:2b:3c:4d:5e"]["vendor"] == "Cisco"


def test_load_cache_non_dict(tmp_path: Any) -> None:
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text('["not", "a", "dict"]')
    with patch("ethscan.mac.CACHE_FILE", cache_file):
        result = _load_cache()
        assert result == {}


def test_load_cache_deep_entry_is_unusable(tmp_path: Any) -> None:
    """A cache entry nested ~995 deep is an empty cache, not a formatter crash.

    Such an entry parses under a bare JSON parser but recurses past the
    interpreter limit in the report formatters; the load_json depth guard
    rejects the whole file, so the lookup simply misses the cache.
    """
    deep = "[" * 995 + "]" * 995
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text(
        '{"00:1a:2b:3c:4d:5e": {"mac": "00:1a:2b:3c:4d:5e", "vendor": '
        + deep
        + ', "timestamp": '
        + repr(time.time())
        + "}}"
    )
    with patch("ethscan.mac.CACHE_FILE", cache_file):
        result = _load_cache()
        assert result == {}


def test_save_cache(tmp_path: Any) -> None:
    cache_file = tmp_path / "mac_cache.json"
    with patch("ethscan.mac.CACHE_DIR", tmp_path), patch("ethscan.mac.CACHE_FILE", cache_file):
            _save_cache({"00:1a:2b:3c:4d:5e": {"vendor": "Cisco"}})
            assert cache_file.exists()
            data = json.loads(cache_file.read_text())
            assert data["00:1a:2b:3c:4d:5e"]["vendor"] == "Cisco"





def test_is_cache_valid() -> None:
    entry = {"timestamp": time.time()}
    assert _is_cache_valid(entry, ttl=60) is True


def test_is_cache_valid_expired() -> None:
    entry = {"timestamp": time.time() - 100}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_missing_timestamp() -> None:
    entry = {"vendor": "Cisco"}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_timestamp_type_error() -> None:
    """Non-numeric timestamp raises TypeError on float() conversion."""
    entry: dict[str, object] = {"timestamp": None}
    assert _is_cache_valid(entry, ttl=60) is False
    entry = {"timestamp": ["not", "a", "number"]}
    assert _is_cache_valid(entry, ttl=60) is False
    entry = {"timestamp": {"nested": "dict"}}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_timestamp_value_error() -> None:
    """Non-numeric string timestamp raises ValueError on float() conversion."""
    entry = {"timestamp": "not a number"}
    assert _is_cache_valid(entry, ttl=60) is False


def test_is_cache_valid_timestamp_not_finite() -> None:
    """Infinite or NaN timestamp is rejected by math.isfinite check."""
    entry = {"timestamp": float("inf")}
    assert _is_cache_valid(entry, ttl=60) is False
    entry = {"timestamp": float("-inf")}
    assert _is_cache_valid(entry, ttl=60) is False
    entry = {"timestamp": float("nan")}
    assert _is_cache_valid(entry, ttl=60) is False


# ---------------------------------------------------------------------------
# _fetch_mac_data
# ---------------------------------------------------------------------------


def test_fetch_mac_data_success() -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco Systems"

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_mac_data("00:1a:2b:3c:4d:5e", timeout=1.0)

    assert result is not None
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["vendor"] == "Cisco Systems"
    assert "timestamp" in result


def test_fetch_mac_data_non_utf8_body_is_read_as_replaced_text() -> None:
    """A body that is not UTF-8 is read as the replaced text, not as a failure.

    The vendor API answers with plain text. A body that holds a byte that is
    not UTF-8 must not turn the lookup into a failed fetch: the text is read
    with that byte replaced, so the vendor is still reported.
    """
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco \xff Systems"

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _fetch_mac_data("00:1a:2b:3c:4d:5e", timeout=1.0)

    assert result is not None
    assert result["vendor"] == "Cisco \ufffd Systems"
    assert "timestamp" in result


def test_fetch_mac_data_network_error() -> None:
    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        result = _fetch_mac_data("00:1a:2b:3c:4d:5e", timeout=1.0)
        assert result is None


def test_fetch_mac_data_timeout() -> None:
    import socket

    with patch("urllib.request.urlopen", side_effect=socket.timeout()):
        result = _fetch_mac_data("00:1a:2b:3c:4d:5e", timeout=1.0)
        assert result is None


def test_fetch_mac_data_url_error() -> None:
    import urllib.error

    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("404")):
        result = _fetch_mac_data("00:1a:2b:3c:4d:5e", timeout=1.0)
        assert result is None


def test_fetch_mac_data_custom_api_url() -> None:
    called_urls = []
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Custom Vendor"

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_urls.append(req.full_url)
        return mock_urlopen

    with patch("urllib.request.urlopen", side_effect=mock_urlopen_func):
        result = _fetch_mac_data(
            "00:1a:2b:3c:4d:5e",
            timeout=1.0,
            api_url="https://custom-api.example.com",
        )

    assert result is not None
    assert result["vendor"] == "Custom Vendor"
    assert len(called_urls) == 1
    assert called_urls[0].startswith("https://custom-api.example.com/")


@pytest.mark.parametrize(
    "api_url,expected_prefix",
    (
        ("http://u:p@127.0.0.1:18080", "http://127.0.0.1:18080/"),
        ("http://u:p@2001:db8::1:18080", "http://[2001:db8::1]:18080/"),
        ("http://u@[2001:db8::1]:18080", "http://[2001:db8::1]:18080/"),
    ),
)
def test_fetch_mac_data_strips_userinfo_and_brackets_ipv6(
    api_url: str, expected_prefix: str
) -> None:
    """A custom API URL with credentials still reaches the host, bracketed."""
    called_urls = []
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Vendor"

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_urls.append(req.full_url)
        return mock_urlopen

    with patch("urllib.request.urlopen", side_effect=mock_urlopen_func):
        result = _fetch_mac_data(
            "00:1a:2b:3c:4d:5e", timeout=1.0, api_url=api_url
        )

    assert result is not None
    assert len(called_urls) == 1
    assert called_urls[0].startswith(expected_prefix)
    assert called_urls[0].endswith("/001a2b3c4d5e")
    assert "u:p@" not in called_urls[0]


def test_fetch_mac_data_strips_separators_for_api_url() -> None:
    """The vendor API expects a bare hex MAC, so separators are stripped.

    ``api.macvendors.com`` rejects a MAC that still carries colons, dashes,
    or dots with a 4xx error, so ``00:1A:2B:3C:4D:5E`` and ``00-1A-2B-3C-4D-5E``
    must both be sent as the bare ``001a2b3c4d5e``.
    """
    called_urls = []
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Vendor"

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_urls.append(req.full_url)
        return mock_urlopen

    with patch("urllib.request.urlopen", side_effect=mock_urlopen_func):
        for mac in ("00:1A:2B:3C:4D:5E", "00-1A-2B-3C-4D-5E", "00.1A.2B.3C.4D.5E", "001A2B3C4D5E"):
            called_urls.clear()
            result = _fetch_mac_data(mac, timeout=1.0)
            assert result is not None
            assert called_urls[0].endswith("001a2b3c4d5e"), called_urls[0]


def test_normalize_mac_for_api() -> None:
    from ethscan.mac import _normalize_mac_for_api

    assert _normalize_mac_for_api("00:1A:2B:3C:4D:5E") == "001a2b3c4d5e"
    assert _normalize_mac_for_api("00-1A-2B-3C-4D-5E") == "001a2b3c4d5e"
    assert _normalize_mac_for_api("00.1A.2B.3C.4D.5E") == "001a2b3c4d5e"
    assert _normalize_mac_for_api("001A2B3C4D5E") == "001a2b3c4d5e"
    assert _normalize_mac_for_api("00:1a:2b:3c:4d:5e") == "001a2b3c4d5e"


# ---------------------------------------------------------------------------
# _get_cached_or_fetch
# ---------------------------------------------------------------------------


def test_get_cached_or_fetch_cache_hit(tmp_path: Any) -> None:
    cached_data = {
        "mac": "00:1a:2b:3c:4d:5e",
        "vendor": "Cisco",
        "timestamp": time.time(),
    }
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text(json.dumps({"00:1a:2b:3c:4d:5e": cached_data}))

    with patch("ethscan.mac.CACHE_FILE", cache_file):
        result = _get_cached_or_fetch(
            "00:1a:2b:3c:4d:5e", 1.0, use_cache=True, offline_fallback=False, api_url=None
        )

    assert result["cached"] is True
    assert result["vendor"] == "Cisco"


def test_get_cached_or_fetch_cache_miss_fetches() -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco Systems"

    with patch("urllib.request.urlopen", return_value=mock_urlopen), patch("ethscan.mac.CACHE_FILE", Path("/nonexistent/cache.json")):
            result = _get_cached_or_fetch(
                "00:1a:2b:3c:4d:5e", 1.0, use_cache=True, offline_fallback=False, api_url=None
            )

    assert result["cached"] is False
    assert result["vendor"] == "Cisco Systems"


def test_get_cached_or_fetch_fetch_fails_no_cache(tmp_path: Any) -> None:
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text("{}")

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")), patch("ethscan.mac.CACHE_FILE", cache_file):
            result = _get_cached_or_fetch(
                "00:1a:2b:3c:4d:5e", 1.0, use_cache=True, offline_fallback=False, api_url=None
            )

    assert result["cached"] is False
    assert result["vendor"] is None
    assert "error" in result


def test_get_cached_or_fetch_fetch_fails_offline_fallback(tmp_path: Any) -> None:
    cached_data = {
        "mac": "00:1a:2b:3c:4d:5e",
        "vendor": "Cisco",
        "timestamp": time.time() - 100000,
    }
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text(json.dumps({"00:1a:2b:3c:4d:5e": cached_data}))

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")), patch("ethscan.mac.CACHE_FILE", cache_file):
            result = _get_cached_or_fetch(
                "00:1a:2b:3c:4d:5e", 1.0, use_cache=True, offline_fallback=True, api_url=None
            )

    assert result["cached"] is True
    assert result["offline_fallback"] is True
    assert result["vendor"] == "Cisco"


def test_get_cached_or_fetch_no_cache_disabled() -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco Systems"

    with patch("urllib.request.urlopen", return_value=mock_urlopen):
        result = _get_cached_or_fetch(
            "00:1a:2b:3c:4d:5e", 1.0, use_cache=False, offline_fallback=False, api_url=None
        )

    assert result["cached"] is False
    assert result["vendor"] == "Cisco Systems"


def test_get_cached_or_fetch_no_cache_disabled_fetch_fails() -> None:
    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        result = _get_cached_or_fetch(
            "00:1a:2b:3c:4d:5e", 1.0, use_cache=False, offline_fallback=True, api_url=None
        )

    assert result["cached"] is False
    assert result["vendor"] is None
    assert "error" in result


# ---------------------------------------------------------------------------
# _extract_oui / _is_mac_address
# ---------------------------------------------------------------------------


def test_extract_oui_colon_format() -> None:
    assert _extract_oui("00:1A:2B:3C:4D:5e") == "001a2b"


def test_extract_oui_dash_format() -> None:
    assert _extract_oui("00-1A-2B-3C-4D-5E") == "001a2b"


def test_extract_oui_dot_format() -> None:
    assert _extract_oui("001A.2B3C.4D5E") == "001a2b"


def test_extract_oui_plain() -> None:
    assert _extract_oui("001A2B3C4D5E") == "001a2b"


def test_is_mac_address_true() -> None:
    assert _is_mac_address("00:1A:2B:3C:4D:5E") is True


def test_is_mac_address_dashes() -> None:
    assert _is_mac_address("00-1A-2B-3C-4D-5E") is True


def test_is_mac_address_plain() -> None:
    assert _is_mac_address("001A2B3C4D5E") is True


def test_is_mac_address_false_short() -> None:
    assert _is_mac_address("00:1A:2B") is False


def test_is_mac_address_false_non_hex() -> None:
    assert _is_mac_address("GG:1A:2B:3C:4D:5E") is False


def test_is_mac_address_false_hostname() -> None:
    assert _is_mac_address("example.com") is False


# ---------------------------------------------------------------------------
# run_mac
# ---------------------------------------------------------------------------


def test_run_mac_offline_target(monkeypatch: Any) -> None:
    {
        "mac": "00:1a:2b:3c:4d:5e",
        "vendor": "Cisco Systems",
        "timestamp": time.time(),
    }
    cache_file = Path("/nonexistent/cache.json")

    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "00:1a:2b:3c:4d:5e")
    monkeypatch.setattr("ethscan.mac._get_cached_or_fetch",
                        lambda *a, **kw: {"mac": "00:1a:2b", "vendor": "Cisco", "cached": False})
    monkeypatch.setattr("ethscan.mac.CACHE_FILE", cache_file)

    result = run_mac("00:1A:2B:3C:4D:5E", timeout=1.0)

    assert result["target"] == "00:1A:2B:3C:4D:5E"
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["oui"] == "001a2b"
    assert result["timeout"] == 1.0
    assert result["use_cache"] is True
    assert result["offline_fallback"] is True
    assert result["mac_data"]["vendor"] == "Cisco"


def test_run_mac_hostname_unresolvable(monkeypatch: Any) -> None:
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: None)

    result = run_mac("nonexistent.invalid.domain.tld", timeout=1.0, use_cache=False)

    assert result["target"] == "nonexistent.invalid.domain.tld"
    assert result["mac"] is None
    assert result["oui"] is None
    assert result["mac_data"] is None
    assert any("Could not resolve" in note for note in result["notes"])


def test_run_mac_bare_host_suffix_resolves_host_part(monkeypatch: Any) -> None:
    """run_mac normalizes ``host:notaport`` to the host ``host`` before resolving.

    mac's target form carries no port, so the bare suffix is stripped and the
    host part is resolved (and reported unusable when it cannot be resolved to
    a MAC); the raw ``host:notaport`` is never sent to the vendor API.
    """
    resolved: list[str] = []

    def fake_resolve(host: str) -> str | None:
        resolved.append(host)
        return None

    monkeypatch.setattr("ethscan.mac._resolve_host", fake_resolve)
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host target"),
    )

    result = run_mac("host:notaport", timeout=1.0, use_cache=False)

    assert resolved == ["host"], resolved
    assert result["target"] == "host:notaport"
    assert result["mac"] is None
    assert result["oui"] is None
    assert result["mac_data"] is None
    assert any(
        "Could not resolve host 'host' to a MAC address" in note for note in result["notes"]
    )


def test_run_mac_ip_address_v4(monkeypatch: Any) -> None:
    """A bare IPv4 target is not a MAC address and must not hit the vendor API."""
    called = []

    def fake_resolve(host: str) -> str | None:
        called.append(host)
        return "00:1a:2b:3c:4d:5e"

    monkeypatch.setattr("ethscan.mac._resolve_host", fake_resolve)
    monkeypatch.setattr("ethscan.mac._get_cached_or_fetch",
                        lambda *a, **kw: pytest.fail("vendor API must not be called for an IP target"))

    result = run_mac("192.168.1.1", timeout=1.0, use_cache=False)

    assert called == []  # _resolve_host must not be called for a bare IP
    assert result["target"] == "192.168.1.1"
    assert result["mac"] is None
    assert result["oui"] is None
    assert result["mac_data"] is None
    assert any("IP address, not a MAC address" in note for note in result["notes"])


def test_run_mac_ip_address_v6(monkeypatch: Any) -> None:
    """A bare IPv6 target is reported the same way as an IPv4 target."""
    monkeypatch.setattr("ethscan.mac._resolve_host",
                        lambda h: pytest.fail("resolution must not be attempted for an IP target"))
    monkeypatch.setattr("ethscan.mac._get_cached_or_fetch",
                        lambda *a, **kw: pytest.fail("vendor API must not be called for an IP target"))

    result = run_mac("::1", timeout=1.0, use_cache=False)

    assert result["target"] == "::1"
    assert result["mac"] is None
    assert result["oui"] is None
    assert result["mac_data"] is None
    assert any("IP address, not a MAC address" in note for note in result["notes"])


def test_run_mac_hostname_resolves_to_ip(monkeypatch: Any) -> None:
    """A hostname that resolves to an IP is not a MAC and must not hit the vendor API.

    ``_resolve_host`` uses ``socket.gethostbyname``, which returns an IPv4
    address, never a MAC address. The resolved IP must not be sent to the
    vendor API as a made-up MAC, which would report a vendor for the IP's
    first 24 bits.
    """
    called = []

    def fake_resolve(host: str) -> str | None:
        called.append(host)
        return "93.184.216.34"

    monkeypatch.setattr("ethscan.mac._resolve_host", fake_resolve)
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host that resolves to an IP"),
    )

    result = run_mac("example.com", timeout=1.0, use_cache=False)

    assert called == ["example.com"]
    assert result["target"] == "example.com"
    assert result["mac"] is None
    assert result["oui"] is None
    assert result["mac_data"] is None
    assert any(
        "93.184.216.34" in note and "IP address, not a MAC address" in note
        for note in result["notes"]
    )


def test_run_mac_hostname_resolves_to_ipv6(monkeypatch: Any) -> None:
    """A hostname that resolves to an IPv6 literal is reported the same way."""
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "2001:db8::1")
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host that resolves to an IP"),
    )

    result = run_mac("example.com", timeout=1.0, use_cache=False)

    assert result["mac"] is None
    assert result["oui"] is None
    assert result["mac_data"] is None
    assert any("2001:db8::1" in note and "IP address, not a MAC address" in note
               for note in result["notes"])


def test_run_mac_hostname_resolves_to_ip_restores_default_api_url(monkeypatch: Any) -> None:
    """run_mac must restore DEFAULT_API_URL on the IP-after-resolution path."""
    import ethscan.mac as macmod

    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host that resolves to an IP"),
    )
    original = macmod.DEFAULT_API_URL

    run_mac(
        "example.com",
        timeout=1.0,
        use_cache=False,
        api_url="https://custom.example.com",
    )

    assert macmod.DEFAULT_API_URL == original


def test_run_mac_ip_address_restores_default_api_url(monkeypatch: Any) -> None:
    """run_mac must restore DEFAULT_API_URL even on the IP early-return path."""
    import ethscan.mac as macmod

    monkeypatch.setattr("ethscan.mac._resolve_host",
                        lambda h: pytest.fail("resolution must not be attempted for an IP target"))
    original = macmod.DEFAULT_API_URL

    run_mac(
        "10.0.0.1",
        timeout=1.0,
        use_cache=False,
        api_url="https://custom.example.com",
    )

    assert macmod.DEFAULT_API_URL == original


def test_run_mac_unresolvable_restores_default_api_url(monkeypatch: Any) -> None:
    """run_mac must restore DEFAULT_API_URL even on the early-return path.

    A custom --api-url is stored into the module-level DEFAULT_API_URL at the
    top of run_mac, but the early-return branch (unresolvable host) returned
    before the restoration at the bottom, leaking the caller's API URL into
    subsequent lookups.
    """
    import ethscan.mac as macmod

    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: None)
    original = macmod.DEFAULT_API_URL

    run_mac(
        "nonexistent.invalid.domain.tld",
        timeout=1.0,
        use_cache=False,
        api_url="https://custom.example.com",
    )

    assert macmod.DEFAULT_API_URL == original


def test_is_ip_address_true_v4() -> None:
    from ethscan.mac import _is_ip_address

    assert _is_ip_address("192.168.1.1") is True
    assert _is_ip_address("8.8.8.8") is True
    assert _is_ip_address("127.0.0.1") is True


def test_is_ip_address_true_v6() -> None:
    from ethscan.mac import _is_ip_address

    assert _is_ip_address("::1") is True
    assert _is_ip_address("fd00::1") is True
    assert _is_ip_address("2001:db8::1") is True


def test_is_ip_address_false() -> None:
    from ethscan.mac import _is_ip_address

    assert _is_ip_address("00:1A:2B:3C:4D:5E") is False
    assert _is_ip_address("example.com") is False
    assert _is_ip_address("not-an-ip") is False
    assert _is_ip_address("") is False


def test_run_mac_success(monkeypatch: Any) -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco Systems"

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: mock_urlopen)
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "00:1a:2b:3c:4d:5e")
    monkeypatch.setattr("ethscan.mac.CACHE_FILE", Path("/nonexistent/cache.json"))

    result = run_mac("00:1A:2B:3C:4D:5E", timeout=1.0, use_cache=False, offline_fallback=False)

    assert result["target"] == "00:1A:2B:3C:4D:5E"
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["oui"] == "001a2b"
    assert result["mac_data"]["vendor"] == "Cisco Systems"
    assert result["mac_data"]["cached"] is False
    assert result["use_cache"] is False


def test_run_mac_url_target(monkeypatch: Any) -> None:
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco Systems"
    called_url = []

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_url.append(req.full_url)
        return mock_urlopen

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen_func)
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "00:1a:2b:3c:4d:5e")
    monkeypatch.setattr("ethscan.mac.CACHE_FILE", Path("/nonexistent/cache.json"))

    result = run_mac(
        "https://example.com/00:1A:2B:3C:4D:5E",
        timeout=1.0,
        api_url="https://custom.example.com",
    )

    assert result["target"] == "https://example.com/00:1A:2B:3C:4D:5E"
    assert result["mac"] == "00:1a:2b:3c:4d:5e"
    assert result["oui"] == "001a2b"
    assert len(called_url) == 1
    assert called_url[0].startswith("https://custom.example.com/")


def test_run_mac_cached_result(monkeypatch: Any, tmp_path: Any) -> None:
    cached_data = {
        "mac": "00:1a:2b:3c:4d:5e",
        "vendor": "Cisco",
        "timestamp": time.time(),
    }
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text(json.dumps({"00:1a:2b:3c:4d:5e": cached_data}))

    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "00:1a:2b:3c:4d:5e")
    monkeypatch.setattr("ethscan.mac.CACHE_FILE", cache_file)

    result = run_mac("00:1A:2B:3C:4D:5E", timeout=1.0, use_cache=True)

    assert result["mac_data"]["cached"] is True
    assert any("cache" in note.lower() for note in result["notes"])


def test_run_mac_custom_api_url(monkeypatch: Any) -> None:
    called_urls = []
    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"Cisco Systems"

    def mock_urlopen_func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        called_urls.append(req.full_url)
        return mock_urlopen

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen_func)
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "00:1a:2b:3c:4d:5e")
    monkeypatch.setattr("ethscan.mac.CACHE_FILE", Path("/nonexistent/cache.json"))

    run_mac("00:1A:2B:3C:4D:5E", timeout=1.0, use_cache=False, api_url="https://custom.example.com")

    assert len(called_urls) == 1
    assert called_urls[0].startswith("https://custom.example.com/")


def test_run_mac_offline_fallback_note(monkeypatch: Any, tmp_path: Any) -> None:
    cached_data = {
        "mac": "00:1a:2b:3c:4d:5e",
        "vendor": "Cisco",
        "timestamp": time.time() - 100000,
    }
    cache_file = tmp_path / "mac_cache.json"
    cache_file.write_text(json.dumps({"00:1a:2b:3c:4d:5e": cached_data}))

    with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
        monkeypatch.setattr("ethscan.mac.CACHE_FILE", cache_file)

        result = run_mac("00:1A:2B:3C:4D:5E", timeout=1.0, use_cache=True, offline_fallback=True)

    assert result["mac_data"]["cached"] is True
    assert result["mac_data"]["offline_fallback"] is True
    assert any("offline fallback" in note.lower() for note in result["notes"])


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


def test_format_mac_report_json() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Cisco Systems",
            "cached": False,
        },
        "notes": [],
    }
    output = format_mac_report_json(data)
    parsed = json.loads(output)
    assert parsed["target"] == "00:1A:2B:3C:4D:5E"
    assert parsed["mac_data"]["vendor"] == "Cisco Systems"


def test_format_mac_report_markdown_success() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Cisco Systems",
            "cached": False,
        },
        "notes": [],
    }
    output = format_mac_report_markdown(data)
    assert "# ethscan MAC Vendor Lookup Report" in output
    assert "00:1a:2b:3c:4d:5e" in output
    assert "Cisco Systems" in output
    assert "001a2b" in output


def test_format_mac_report_markdown_offline_target() -> None:
    data = {
        "target": "nonexistent.invalid.domain.tld",
        "mac": None,
        "oui": None,
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": None,
        "notes": ["Could not resolve host 'nonexistent.invalid.domain.tld' to a MAC address"],
    }
    output = format_mac_report_markdown(data)
    assert "# ethscan MAC Vendor Lookup Report" in output
    assert "No MAC vendor data available" in output
    assert "Could not resolve" in output


def test_format_mac_report_markdown_cached() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Cisco",
            "cached": True,
        },
        "notes": ["Result served from cache"],
    }
    output = format_mac_report_markdown(data)
    assert "**Cached:** Yes" in output


def test_format_mac_report_markdown_offline_fallback() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Cisco",
            "cached": True,
            "offline_fallback": True,
        },
        "notes": ["API unavailable; used stale cached data (offline fallback)"],
    }
    output = format_mac_report_markdown(data)
    assert "**Offline Fallback:** Yes" in output


def test_format_mac_report_markdown_error() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": False,
        "offline_fallback": False,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": None,
            "error": "Failed to fetch MAC vendor data",
            "cached": False,
        },
        "notes": [],
    }
    output = format_mac_report_markdown(data)
    assert "**Error:**" in output
    assert "Failed to fetch MAC vendor data" in output


def test_format_mac_report_markdown_with_notes() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Cisco",
            "cached": False,
        },
        "notes": ["Note 1", "Note 2"],
    }
    output = format_mac_report_markdown(data)
    assert "Note 1" in output
    assert "Note 2" in output


def test_format_mac_report_markdown_empty_vendor() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": None,
            "cached": False,
        },
        "notes": [],
    }
    output = format_mac_report_markdown(data)
    assert "No MAC vendor data available" not in output or "*No MAC vendor data" not in output
    assert "MAC Vendor Data" in output


def test_format_mac_report_csv() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Ayecom Technology Co., Ltd.",
            "cached": True,
            "offline_fallback": False,
            "error": None,
        },
    }
    output = format_mac_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "mac", "oui", "vendor", "cached", "offline_fallback", "error"]
    assert reader[1] == ["00:1A:2B:3C:4D:5E", "00:1a:2b:3c:4d:5e", "001a2b", "Ayecom Technology Co., Ltd.", "true", "false", ""]


def test_format_mac_report_csv_error() -> None:
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": None,
            "error": "Failed to fetch MAC vendor data",
            "cached": False,
            "offline_fallback": False,
        },
    }
    output = format_mac_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][3] == ""
    assert reader[1][6] == "Failed to fetch MAC vendor data"


def test_format_mac_report_csv_mac_data_not_dict() -> None:
    """Non-dict mac_data falls back to an empty dict in CSV (line 303)."""
    data = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "mac_data": "not-a-dict",
    }
    output = format_mac_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "mac", "oui", "vendor", "cached", "offline_fallback", "error"]
    assert reader[1] == ["00:1A:2B:3C:4D:5E", "00:1a:2b:3c:4d:5e", "001a2b", "", "false", "false", ""]


def test_format_mac_report_markdown_non_dict() -> None:
    """Non-dict input to markdown formatter is handled defensively (line 311)."""
    from typing import Any

    hostile_payloads: tuple[Any, ...] = (None, [], "string", 123, ("a", "b"), {"nested": "dict"})
    for payload in hostile_payloads:
        output = format_mac_report_markdown(payload)
        assert "# ethscan MAC Vendor Lookup Report" in output
        assert "*No MAC vendor data available.*" in output


def test_format_mac_report_csv_non_dict() -> None:
    """Non-dict input to CSV formatter is handled defensively (line 354)."""
    from typing import Any

    hostile_payloads: tuple[Any, ...] = (None, [], "string", 123, ("a", "b"), {"nested": "dict"})
    for payload in hostile_payloads:
        output = format_mac_report_csv(payload)
        reader = list(csv.reader(io.StringIO(output)))
        assert reader[0] == ["target", "mac", "oui", "vendor", "cached", "offline_fallback", "error"]
        assert reader[1] == ["", "", "", "", "false", "false", ""]


def test_resolver_failure_of_an_unknown_type_is_reported(monkeypatch: Any) -> None:
    """A resolver that fails with an unknown error type is a failed lookup, not a raise."""

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("hostile resolver")

    monkeypatch.setattr("socket.gethostbyname", boom)

    assert _resolve_host("example.com") is None

    result = run_mac("example.com", use_cache=False, offline_fallback=False)

    assert result["mac"] is None
    assert any("Could not resolve host" in note for note in result["notes"])


def test_resolver_failure_of_an_unnamed_type_is_reported(monkeypatch: Any) -> None:
    """A resolver that fails with an unnamed exception type is a failed lookup, not a raise."""

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise TypeError("hostile")

    monkeypatch.setattr("socket.gethostbyname", boom)

    assert _resolve_host("example.com") is None

    result = run_mac("example.com", use_cache=False, offline_fallback=False)

    assert result["mac"] is None
    assert any("Could not resolve host" in note for note in result["notes"])


def test_format_mac_report_json_non_dict() -> None:
    # Non-dict input should return empty JSON object (line 357)
    output = format_mac_report_json(cast(Any, "not a dict"))
    assert output == "{}"

    output = format_mac_report_json(cast(Any, None))
    assert output == "{}"

    output = format_mac_report_json(cast(Any, 123))
    assert output == "{}"


def test_format_mac_report_json_nonfinite_values_are_strict_json() -> None:
    """Non-finite floats (e.g. a planted cache entry carrying bare Infinity
    tokens or 1e999 overflow) must not leak into the mac JSON report;
    finite values stay numeric and the input is not mutated.
    """
    data: dict[str, Any] = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Test Vendor",
            "timestamp": time.time(),
            "score": float("inf"),
            "ratio": float("nan"),
            "delta": float("-inf"),
            "cached": True,
        },
        "notes": ["Result served from cache"],
    }
    output = format_mac_report_json(data)
    parsed = _strict_json_loads(output)
    mac_data = parsed["mac_data"]
    assert mac_data["score"] == "Infinity"
    assert mac_data["ratio"] == "NaN"
    assert mac_data["delta"] == "-Infinity"
    assert parsed["timeout"] == 5.0
    # Input not mutated
    assert data["mac_data"]["score"] == float("inf")
    assert math.isnan(data["mac_data"]["ratio"])
    assert data["mac_data"]["delta"] == float("-inf")


def test_run_mac_none_target_is_target_spec_error() -> None:
    """run_mac(None) reports via TargetSpecError, never a raw traceback."""
    with pytest.raises(TargetSpecError):
        run_mac(None)  # type: ignore[arg-type]
