"""Tests for the ethscan memcached module."""

import csv
import io
import json
import socket
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from ethscan.memcached import (
    DEFAULT_PORT,
    DEFAULT_PROBES,
    _assess_stats,
    _assess_version,
    _build_banner,
    _build_memcached_request,
    _coerce_int,
    _normalize_target,
    _parse_stats_response,
    _parse_version_response,
    _send_recv,
    format_memcached_report_csv,
    format_memcached_report_json,
    format_memcached_report_markdown,
    run_memcached,
)


def _mock_socket(recv_data: bytes = b"", connect_side_effect: Any = None, close_side_effect: Any = None) -> MagicMock:
    sock = MagicMock()
    sock.recv.return_value = recv_data
    if connect_side_effect is not None:
        sock.connect.side_effect = connect_side_effect
    if close_side_effect is not None:
        sock.close.side_effect = close_side_effect
    return sock


def test_normalize_target_basic() -> None:
    assert _normalize_target("memcached://localhost:11211") == ("localhost", 11211)
    assert _normalize_target("localhost:11211") == ("localhost", 11211)
    assert _normalize_target("127.0.0.1") == ("127.0.0.1", DEFAULT_PORT)
    assert _normalize_target("example.com") == ("example.com", DEFAULT_PORT)


def test_normalize_target_ipv6() -> None:
    assert _normalize_target("[::1]:11211") == ("::1", 11211)
    assert _normalize_target("[::1]") == ("::1", DEFAULT_PORT)
    # URL form with IPv6
    assert _normalize_target("memcached://[::1]:11211") == ("::1", 11211)


def test_normalize_target_invalid() -> None:
    with pytest.raises(ValueError):
        _normalize_target("")


def test_build_memcached_request_version() -> None:
    assert _build_memcached_request("version") == b"version\r\n"


def test_build_memcached_request_stats() -> None:
    assert _build_memcached_request("stats") == b"stats\r\n"


def test_build_memcached_request_strips_existing_crlf() -> None:
    assert _build_memcached_request("stats\r\n") == b"stats\r\n"


def test_parse_version_response_simple() -> None:
    data = b"VERSION 1.6.14\r\n"
    assert _parse_version_response(data) == "1.6.14"


def test_parse_version_response_with_extra_lines() -> None:
    data = b"extra\r\nVERSION 1.6.14\r\nmore\r\n"
    assert _parse_version_response(data) == "1.6.14"


def test_parse_version_response_empty() -> None:
    assert _parse_version_response(None) is None
    assert _parse_version_response(b"") is None


def test_parse_version_response_non_version() -> None:
    assert _parse_version_response(b"END\r\n") is None
    assert _parse_version_response(b"ERROR\r\n") is None


def test_parse_version_response_bare_token() -> None:
    assert _parse_version_response(b"1.4.0\r\n") == "1.4.0"


def test_parse_stats_response_full() -> None:
    data = (
        b"STAT pid 12345\r\n"
        b"STAT uptime 3600\r\n"
        b"STAT bytes 1048576\r\n"
        b"STAT curr_connections 10\r\n"
        b"STAT get_hits 500\r\n"
        b"STAT get_misses 50\r\n"
        b"STAT evictions 0\r\n"
        b"END\r\n"
    )
    stats = _parse_stats_response(data)
    assert stats["pid"] == "12345"
    assert stats["uptime"] == "3600"
    assert stats["bytes"] == "1048576"
    assert stats["curr_connections"] == "10"
    assert stats["get_hits"] == "500"
    assert stats["get_misses"] == "50"
    assert stats["evictions"] == "0"


def test_parse_stats_response_empty() -> None:
    assert _parse_stats_response(None) == {}
    assert _parse_stats_response(b"") == {}


def test_parse_stats_response_end_terminates() -> None:
    data = b"STAT pid 1\r\nEND\r\nSTAT ignored 2\r\n"
    stats = _parse_stats_response(data)
    assert stats == {"pid": "1"}


def test_parse_stats_response_no_end() -> None:
    data = b"STAT pid 1\r\nSTAT uptime 2\r\n"
    stats = _parse_stats_response(data)
    assert stats == {"pid": "1", "uptime": "2"}


def test_parse_stats_response_value_with_spaces() -> None:
    data = b"STAT some_key some value here\r\nEND\r\n"
    stats = _parse_stats_response(data)
    assert stats["some_key"] == "some value here"


def test_parse_stats_response_invalid_lines_ignored() -> None:
    data = b"STAT pid 1\r\nGARBAGE\r\nSTAT uptime 2\r\nEND\r\n"
    stats = _parse_stats_response(data)
    assert stats == {"pid": "1", "uptime": "2"}


def test_parse_stats_response_tab_separator() -> None:
    data = b"STAT\tpid\t123\r\nEND\r\n"
    stats = _parse_stats_response(data)
    assert stats["pid"] == "123"

def test_run_memcached_version_only() -> None:
    """Test run_memcached with only version probe using a fake connector."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        if request == b"version\r\n":
            return b"VERSION 1.6.14\r\n", None
        return None, "unexpected request"

    results = run_memcached("localhost", probes=["version"], connector=connector)
    assert results["accessible"] is True
    assert results["version"] == "1.6.14"
    assert results["stats"] == {}


def test_run_memcached_stats_only() -> None:
    """Test run_memcached with only stats probe using a fake connector."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        if request == b"stats\r\n":
            return (
                (
                    b"STAT pid 12345\r\n"
                    b"STAT uptime 3600\r\n"
                    b"STAT bytes 1024\r\n"
                    b"END\r\n"
                ),
                None,
            )
        return None, "unexpected request"

    results = run_memcached("localhost", probes=["stats"], connector=connector)
    assert results["accessible"] is True
    assert results["version"] is None
    assert results["stats"]["pid"] == "12345"
    assert results["stats"]["uptime"] == "3600"
    assert results["findings"] == []


def test_run_memcached_both_probes() -> None:
    """Test run_memcached with both probes using a fake connector."""
    responses = {
        b"version\r\n": b"VERSION 1.5.22\r\n",
        b"stats\r\n": (
            b"STAT pid 54321\r\n"
            b"STAT uptime 7200\r\n"
            b"STAT bytes 2048\r\n"
            b"STAT curr_connections 5\r\n"
            b"STAT cmd_get 100\r\n"
            b"STAT cmd_set 50\r\n"
            b"STAT get_hits 80\r\n"
            b"STAT get_misses 20\r\n"
            b"STAT evictions 0\r\n"
            b"END\r\n"
        ),
    }

    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        if request in responses:
            return responses[request], None
        return None, "unexpected request"

    results = run_memcached("localhost", probes=["version", "stats"], connector=connector)
    assert results["accessible"] is True
    assert results["version"] == "1.5.22"
    assert results["stats"]["pid"] == "54321"
    assert results["stats"]["uptime"] == "7200"
    assert results["stats"]["curr_connections"] == "5"


def test_run_memcached_version_timeout() -> None:
    """Test run_memcached handles timeout on version probe."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return None, "timeout"

    results = run_memcached("localhost", probes=["version"], connector=connector)
    assert results["accessible"] is False
    assert "timeout" in results["error"]


def test_run_memcached_version_connection_refused() -> None:
    """Test run_memcached handles connection refused."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return None, "Connection refused"

    results = run_memcached("localhost", probes=["version"], connector=connector)
    assert results["accessible"] is False
    assert "Connection refused" in results["error"]


def test_run_memcached_version_no_response() -> None:
    """Test run_memcached handles no response (empty data)."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return b"", None

    results = run_memcached("localhost", probes=["version"], connector=connector)
    assert results["accessible"] is False
    assert "no response" in results["error"]


def test_run_memcached_stats_error_does_not_mask_version() -> None:
    """Test that stats probe error doesn't mask version success when version runs first."""
    # Actually our implementation runs probes sequentially and returns on first error
    # This test verifies the current behavior
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        if request == b"version\r\n":
            return b"VERSION 1.6.14\r\n", None
        if request == b"stats\r\n":
            return None, "timeout"
        return None, "unexpected"

    results = run_memcached("localhost", probes=["version", "stats"], connector=connector)
    assert results["accessible"] is True
    assert results["version"] == "1.6.14"
    assert "timeout" in results["error"]


def test_run_memcached_port_override() -> None:
    """Test that explicit port overrides parsed port."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        assert port == 11212
        return b"VERSION 1.6.14\r\n", None

    results = run_memcached("localhost:11211", port=11212, probes=["version"], connector=connector)
    assert results["port"] == 11212


def test_run_memcached_custom_timeout_passthrough() -> None:
    """Test that custom timeout is passed to connector."""
    received = {}

    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        received["timeout"] = timeout
        return b"VERSION 1.6.14\r\n", None

    run_memcached("localhost", timeout=5.0, probes=["version"], connector=connector)
    assert received["timeout"] == 5.0


def test_run_memcached_probes_defaults() -> None:
    """Test that default probes are version and stats."""
    assert DEFAULT_PROBES == ("version", "stats")


def test_format_memcached_report_json() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": "1.6.14",
        "stats": {"pid": "123", "uptime": "3600"},
        "findings": [],
        "error": None,
    }
    output = format_memcached_report_json(data)
    parsed = json.loads(output)
    assert parsed["version"] == "1.6.14"
    assert parsed["stats"]["pid"] == "123"


def test_format_memcached_report_markdown() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": "1.6.14",
        "stats": {"pid": "123", "uptime": "3600", "curr_connections": "5"},
        "findings": [],
        "error": None,
    }
    output = format_memcached_report_markdown(data)
    assert "# ethscan Memcached Reconnaissance Report" in output
    assert "**Target:** localhost:11211" in output
    assert "**Memcached Version:** 1.6.14" in output
    assert "pid" in output
    assert "uptime" in output


def test_format_memcached_report_markdown_inaccessible() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": False,
        "version": None,
        "stats": {},
        "findings": [],
        "error": "Connection refused",
    }
    output = format_memcached_report_markdown(data)
    assert "**Accessible:** No" in output
    assert "**Error:** Connection refused" in output


def test_format_memcached_report_csv() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": "1.6.14",
        "stats": {
            "uptime": "3600",
            "bytes": "1024",
            "curr_connections": "5",
            "cmd_get": "100",
            "cmd_set": "50",
            "get_hits": "80",
            "get_misses": "20",
            "evictions": "0",
        },
        "findings": [],
        "error": None,
    }
    output = format_memcached_report_csv(data)
    lines = output.strip().split("\n")
    # CSV lines may end with \r\n, strip \r for comparison
    header = lines[0].rstrip("\r")
    assert header == "target,host,port,accessible,version,uptime,bytes,curr_connections,cmd_get,cmd_set,get_hits,get_misses,evictions,findings,error"
    assert "localhost" in lines[1]
    assert "1.6.14" in lines[1]


def test_format_memcached_report_csv_inaccessible() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": False,
        "version": None,
        "stats": {},
        "findings": [],
        "error": "Connection refused",
    }
    output = format_memcached_report_csv(data)
    lines = output.strip().split("\n")
    assert "false" in lines[1]
    assert "Connection refused" in lines[1]


def test_format_memcached_report_csv_escapes_findings() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": "1.6.14",
        "stats": {"evictions": "5"},
        "findings": ["evictions are occurring (cache pressure)"],
        "error": None,
    }
    output = format_memcached_report_csv(data)
    assert "evictions are occurring" in output


def test_run_memcached_probe_list_case_insensitive() -> None:
    """Test that probe names are case-insensitive."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        if request == b"version\r\n":
            return b"VERSION 1.6.14\r\n", None
        if request == b"stats\r\n":
            return b"STAT pid 1\r\nEND\r\n", None
        return None, "unexpected"

    results = run_memcached("localhost", probes=["VERSION", "Stats"], connector=connector)
    assert results["version"] == "1.6.14"
    assert "pid" in results["stats"]


def test_run_memcached_empty_probes_list() -> None:
    """Test that empty probes list means no probes run."""
    results = run_memcached("localhost", probes=[], connector=lambda *a: (b"", None))
    assert results["accessible"] is False
    assert results["error"] is None


def test_send_recv_default_socket_success(monkeypatch: Any) -> None:
    """_send_recv uses a real TCP socket when no connector is supplied."""
    sock = _mock_socket(recv_data=b"VERSION 1.6.14\r\n")
    monkeypatch.setattr(
        "ethscan.memcached.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("127.0.0.1", 11211),
            )
        ],
    )
    monkeypatch.setattr("ethscan.memcached.socket.socket", lambda *a, **k: sock)
    data, err = _send_recv("localhost", 11211, b"version\r\n", 3.0)
    assert data == b"VERSION 1.6.14\r\n"
    assert err is None
    sock.connect.assert_called_once_with(("127.0.0.1", 11211))
    sock.sendall.assert_called_once_with(b"version\r\n")


def test_send_recv_ipv6_uses_af_inet6(monkeypatch: Any) -> None:
    """An IPv6 literal resolves to an AF_INET6 TCP socket."""
    captured: dict[str, Any] = {}

    class FakeSock:
        def __init__(self, family: int, socktype: int, proto: int) -> None:
            captured["family"] = family
            captured["socktype"] = socktype
            captured["proto"] = proto

        def settimeout(self, timeout: float) -> None:
            pass

        def connect(self, sockaddr: Any) -> None:
            captured["sockaddr"] = sockaddr

        def sendall(self, data: bytes) -> None:
            captured["sent"] = data

        def recv(self, size: int) -> bytes:
            return b"VERSION 1.6.14\r\n"

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        "ethscan.memcached.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("::1", 11211, 0, 0),
            )
        ],
    )
    monkeypatch.setattr("ethscan.memcached.socket.socket", FakeSock)

    data, err = _send_recv("::1", 11211, b"version\r\n", 1.0)
    assert data == b"VERSION 1.6.14\r\n"
    assert err is None
    assert captured["family"] == socket.AF_INET6
    assert captured["sockaddr"] == ("::1", 11211, 0, 0)
    assert captured["sent"] == b"version\r\n"


def test_send_recv_ipv4_uses_af_inet(monkeypatch: Any) -> None:
    """An IPv4 literal resolves to an AF_INET TCP socket."""
    captured: dict[str, Any] = {}

    class FakeSock:
        def __init__(self, family: int, socktype: int, proto: int) -> None:
            captured["family"] = family

        def settimeout(self, timeout: float) -> None:
            pass

        def connect(self, sockaddr: Any) -> None:
            captured["sockaddr"] = sockaddr

        def sendall(self, data: bytes) -> None:
            pass

        def recv(self, size: int) -> bytes:
            return b"VERSION 1.6.14\r\n"

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        "ethscan.memcached.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("127.0.0.1", 11211),
            )
        ],
    )
    monkeypatch.setattr("ethscan.memcached.socket.socket", FakeSock)

    data, err = _send_recv("127.0.0.1", 11211, b"version\r\n", 1.0)
    assert data == b"VERSION 1.6.14\r\n"
    assert err is None
    assert captured["family"] == socket.AF_INET
    assert captured["sockaddr"] == ("127.0.0.1", 11211)


def test_send_recv_getaddrinfo_failure_is_reported(monkeypatch: Any) -> None:
    """A resolution failure is surfaced before any socket is created."""
    monkeypatch.setattr(
        "ethscan.memcached.socket.getaddrinfo",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("name resolution failed")),
    )
    data, err = _send_recv("invalid-host", 11211, b"version\r\n", 1.0)
    assert data is None
    assert err is not None
    assert "address resolution failed" in err


def test_send_recv_empty_getaddrinfo_is_reported(monkeypatch: Any) -> None:
    """An empty resolution result is surfaced as an error."""
    monkeypatch.setattr("ethscan.memcached.socket.getaddrinfo", lambda *a, **kw: [])
    data, err = _send_recv("invalid-host", 11211, b"version\r\n", 1.0)
    assert data is None
    assert err is not None
    assert "no address found" in err


def test_send_recv_default_socket_timeout(monkeypatch: Any) -> None:
    """A socket timeout on connect is reported as 'timeout'."""
    sock = _mock_socket()
    sock.connect.side_effect = socket.timeout("timed out")
    monkeypatch.setattr("ethscan.memcached.socket.socket", lambda *a, **k: sock)
    data, err = _send_recv("localhost", 11211, b"version\r\n", 3.0)
    assert data is None
    assert err == "timeout"


def test_send_recv_default_socket_oserror(monkeypatch: Any) -> None:
    """An OSError during connect is surfaced as the error string."""
    sock = _mock_socket()
    sock.connect.side_effect = ConnectionRefusedError(111, "Connection refused")
    monkeypatch.setattr("ethscan.memcached.socket.socket", lambda *a, **k: sock)
    data, err = _send_recv("localhost", 11211, b"version\r\n", 3.0)
    assert data is None
    assert err is not None and "Connection refused" in err


def test_send_recv_default_socket_close_swallowed(monkeypatch: Any) -> None:
    """An exception while closing the socket is swallowed (defensive finally)."""
    sock = _mock_socket(recv_data=b"VERSION 1.6.14\r\n")
    sock.close.side_effect = OSError("close failed")
    monkeypatch.setattr("ethscan.memcached.socket.socket", lambda *a, **k: sock)
    data, err = _send_recv("localhost", 11211, b"version\r\n", 3.0)
    assert data == b"VERSION 1.6.14\r\n"
    assert err is None


def test_coerce_int_valid() -> None:
    assert _coerce_int("42") == 42


def test_coerce_int_invalid() -> None:
    assert _coerce_int("not-a-number") is None


def test_coerce_int_none() -> None:
    assert _coerce_int(cast(Any, None)) is None


def test_parse_version_response_empty_lines_skipped() -> None:
    data = b"\r\nVERSION 1.6.14\r\n"
    assert _parse_version_response(data) == "1.6.14"


def test_parse_version_response_tab_separator() -> None:
    data = b"VERSION\t1.6.14\r\n"
    assert _parse_version_response(data) == "1.6.14"


def test_parse_stats_response_empty_lines_skipped() -> None:
    data = b"\r\nSTAT pid 1\r\nEND\r\n"
    assert _parse_stats_response(data) == {"pid": "1"}


def test_parse_stats_response_single_field_space() -> None:
    data = b"STAT some_key\r\nEND\r\n"
    assert _parse_stats_response(data) == {"some_key": ""}


def test_parse_stats_response_single_field_tab() -> None:
    data = b"STAT\tsome_key\r\nEND\r\n"
    assert _parse_stats_response(data) == {"some_key": ""}


def test_assess_stats_empty() -> None:
    assert _assess_stats({}) == []


def test_assess_stats_all_findings() -> None:
    stats = {
        "pid": "0",
        "uptime": "0",
        "bytes": "0",
        "limit_maxbytes": "0",
        "accepting_conns": "0",
        "evictions": "5",
        "get_hits": "0",
        "get_misses": "10",
    }
    findings = _assess_stats(stats)
    assert "server reports pid 0" in findings
    assert "server uptime is 0" in findings
    assert "server reports 0 bytes" in findings
    assert "limit_maxbytes is 0 (unbounded cache)" in findings
    assert "server is not currently accepting connections" in findings
    assert "evictions are occurring (cache pressure)" in findings
    assert "no cache hits recorded" in findings


def test_build_banner_inaccessible() -> None:
    assert _build_banner({"accessible": False, "version": "1.0", "stats": {"uptime": "5"}}) is None


def test_build_banner_version_and_stats() -> None:
    results = {
        "accessible": True,
        "version": "1.6.14",
        "stats": {"uptime": "3600", "bytes": "2048", "curr_connections": "5"},
    }
    assert _build_banner(results) == "memcached 1.6.14; uptime=3600s; bytes=2048; curr_connections=5"


def test_build_banner_non_int_stats_skipped() -> None:
    results = {
        "accessible": True,
        "version": None,
        "stats": {"uptime": "abc", "bytes": "", "curr_connections": "x"},
    }
    assert _build_banner(results) == "memcached"


def test_build_banner_no_version_no_stats() -> None:
    assert _build_banner({"accessible": True, "version": None, "stats": {}}) == "memcached"


def test_run_memcached_stats_no_response() -> None:
    """An empty stats response after a successful version probe sets an error."""
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        if request == b"version\r\n":
            return b"VERSION 1.6.14\r\n", None
        if request == b"stats\r\n":
            return b"", None
        return None, "unexpected"

    results = run_memcached("localhost", connector=connector)
    assert results["accessible"] is True
    assert "no response" in results["error"]


def test_format_memcached_report_markdown_other_stats_and_pipe_escape() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": "1.6.14",
        "stats": {
            "pid": "1",
            "uptime": "3600",
            "bytes": "1024",
            "curr_connections": "5",
            "custom_key": "a|b value",
        },
        "findings": [],
        "error": None,
    }
    output = format_memcached_report_markdown(data)
    assert "### Other Stats" in output
    assert "custom_key" in output
    assert "a\\|b value" in output


def test_format_memcached_report_markdown_no_stats() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": None,
        "stats": {},
        "findings": [],
        "error": None,
    }
    output = format_memcached_report_markdown(data)
    assert "## Stats" in output
    assert "- No stats collected." in output


def test_format_memcached_report_markdown_with_findings() -> None:
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": None,
        "stats": {},
        "findings": [
            "evictions are occurring (cache pressure)",
            "no cache hits recorded",
        ],
        "error": None,
    }
    output = format_memcached_report_markdown(data)
    assert "## Findings" in output
    assert "- evictions are occurring (cache pressure)" in output
    assert "- no cache hits recorded" in output


def test_assess_version_old() -> None:
    findings = _assess_version("1.4.25")
    assert any("Memcached server version: 1.4.25" in fr for fr in findings)
    assert any("Old Memcached server version detected" in fr for fr in findings)

def test_assess_version_modern() -> None:
    findings = _assess_version("1.6.14")
    assert any("Memcached server version: 1.6.14" in fr for fr in findings)
    assert not any("Old Memcached server version detected" in fr for fr in findings)

def test_assess_version_none() -> None:
    findings = _assess_version(None)
    assert findings == []


def test_assess_version_invalid() -> None:
    findings = _assess_version("unknown")
    assert findings == ["Memcached server version: unknown"]


@pytest.mark.parametrize(
    "version", ["1", "1.4", "1.4.0", "0.9", "0"]
)
def test_assess_version_old_including_bare_major(version: str) -> None:
    findings = _assess_version(version)
    assert any(
        f"Memcached server version: {version}" in fr for fr in findings
    )
    assert any("Old Memcached server version detected" in fr for fr in findings)


@pytest.mark.parametrize(
    "version", ["1.5", "1.6.0", "2", "2.0"]
)
def test_assess_version_not_old(version: str) -> None:
    findings = _assess_version(version)
    assert any(
        f"Memcached server version: {version}" in fr for fr in findings
    )
    assert not any("Old Memcached server version detected" in fr for fr in findings)


@pytest.mark.parametrize(
    "version", [None, "", "unknown", True, 1.4, ["1.4"], {"v": "1.4"}]
)
def test_assess_version_hostile_shapes_never_raise(version: object) -> None:
    findings = _assess_version(cast(Any, version))
    assert isinstance(findings, list)
    assert all(isinstance(fr, str) for fr in findings)


def test_format_memcached_report_markdown_non_dict() -> None:
    """A non-dict input to the markdown formatter is normalized to {} (line 322)."""
    output = format_memcached_report_markdown(cast(Any, "not a dict"))
    assert "# ethscan Memcached Reconnaissance Report" in output
    assert "**Target:** " in output
    assert "**Port:** 11211" in output


def test_format_memcached_report_csv_non_dict() -> None:
    """A non-dict input to the CSV formatter is normalized to {} (line 390)."""
    output = format_memcached_report_csv(cast(Any, ["not", "a", "dict"]))
    lines = output.strip().split("\n")
    header = lines[0].rstrip("\r")
    assert header == "target,host,port,accessible,version,uptime,bytes,curr_connections,cmd_get,cmd_set,get_hits,get_misses,evictions,findings,error"
    assert "false" in lines[1]


HOSTILE_SCALARS = [1, 0, "stats", None, True, 3.14]


@pytest.mark.parametrize("value", HOSTILE_SCALARS)
def test_format_memcached_report_markdown_hostile_stats(value: Any) -> None:
    """A non-dict ``stats`` field is treated as empty (line 337)."""
    output = format_memcached_report_markdown({"stats": value})
    assert "No stats collected." in output
    assert "| Stat |" not in output


@pytest.mark.parametrize("value", HOSTILE_SCALARS)
def test_format_memcached_report_csv_hostile_stats(value: Any) -> None:
    """A non-dict ``stats`` field is treated as empty (line 413)."""
    output = format_memcached_report_csv({"stats": value})
    lines = output.splitlines()
    row = lines[1].rstrip("\r")
    # uptime/bytes/... columns are empty when stats is not a dict.
    assert row.split(",")[5] == ""  # uptime
    assert row.split(",")[6] == ""  # bytes


def test_format_memcached_report_csv_sanitizes_formula_version_and_findings() -> None:
    """CWE-1236: attacker-controlled ``version`` and joined ``findings`` are CSV-sanitized."""
    data = {
        "target": "localhost:11211",
        "host": "localhost",
        "port": 11211,
        "accessible": True,
        "version": "=cmd|' /C calc'!A0",
        "stats": {},
        "findings": ["@SUM(A1:A2)"],
        "error": None,
    }
    output = format_memcached_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == [
        "target",
        "host",
        "port",
        "accessible",
        "version",
        "uptime",
        "bytes",
        "curr_connections",
        "cmd_get",
        "cmd_set",
        "get_hits",
        "get_misses",
        "evictions",
        "findings",
        "error",
    ]
    assert reader[1][4] == "'=cmd|' /C calc'!A0"
    assert reader[1][13] == "'@SUM(A1:A2)"
