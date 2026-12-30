"""Tests for the ethscan service module."""
import pytest
from typing import Any, cast

from ethscan.service import (
    COMMON_SERVICE_PORTS,
    DEFAULT_PORTS,
    DEFAULT_TIMEOUT,
    DEFAULT_WORKERS,
    SERVICE_SIGNATURES,
    format_service_report_csv,
    format_service_report_json,
    format_service_report_markdown,
    grab_banner,
    run_service,
    _parse_banner_service,
    _parse_banner_version,
)


def test_defaults() -> None:
    assert DEFAULT_TIMEOUT == 3.0
    assert DEFAULT_WORKERS == 50
    assert 21 in DEFAULT_PORTS
    assert 22 in DEFAULT_PORTS
    assert 80 in DEFAULT_PORTS
    assert 443 in DEFAULT_PORTS


def test_common_service_ports() -> None:
    assert COMMON_SERVICE_PORTS[21] == "ftp"
    assert COMMON_SERVICE_PORTS[22] == "ssh"
    assert COMMON_SERVICE_PORTS[80] == "http"
    assert COMMON_SERVICE_PORTS[443] == "https"
    assert COMMON_SERVICE_PORTS[3306] == "mysql"


def test_service_signatures() -> None:
    assert "ftp" in SERVICE_SIGNATURES
    assert "ssh" in SERVICE_SIGNATURES
    assert "http" in SERVICE_SIGNATURES
    assert len(cast(list[Any], SERVICE_SIGNATURES["ftp"])) > 0


def test_grab_banner_connection_refused() -> None:
    port, banner, service = grab_banner("127.0.0.1", 9999, 0.5)
    assert port == 9999
    assert banner is None
    assert service is None


def test_grab_banner_timeout() -> None:
    port, banner, service = grab_banner("10.255.255.1", 22, 0.1)
    assert port == 22
    assert banner is None
    assert service is None


def test_run_service_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        if port == 21:
            return port, "220 ProFTPD 1.3.5 Server ready.", "ProFTPD"
        if port == 22:
            return port, "SSH-2.0-OpenSSH_8.9", "OpenSSH"
        if port == 80:
            return port, "HTTP/1.1 200 OK\r\nServer: nginx", "nginx"
        return port, None, None

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("example.com", ports=[21, 22, 80, 9999], timeout=1.0)

    assert result["target"] == "example.com"
    assert result["host"] == "example.com"
    assert result["ports_scanned"] == 4
    assert result["services_found"] == 3
    results = cast("list[dict[str, object]]", result["results"])
    assert len(results) == 3

    services = {r["port"]: r.get("service") for r in results}
    assert services[21] == "ProFTPD"
    assert services[22] == "OpenSSH"
    assert services[80] == "nginx"

    banners = {r["port"]: cast("str | None", r.get("banner")) for r in results}
    assert "ProFTPD" in (banners[21] or "")
    assert "OpenSSH" in (banners[22] or "")
    assert "nginx" in (banners[80] or "")


def test_run_service_target_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        return port, "test banner", "TestService"

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("https://example.com/path", ports=[80], timeout=1.0)

    assert result["host"] == "example.com"


def test_run_service_custom_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    called_ports = []

    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        called_ports.append(port)
        return port, None, None

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    run_service("example.com", ports=[8080, 8443], timeout=1.0)

    assert called_ports == [8080, 8443]


def test_run_service_transport_failure_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """run_service reports a transport failure of an unnamed type instead of raising."""

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.service.socket.create_connection", boom)

    result: dict[str, object] = run_service("127.0.0.1", timeout=0.5)

    assert result["services_found"] == 0
    assert result["results"] == []


def test_run_service_transport_failure_unnamed_type_in_recv_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unnamed exception type raised by recv is reported, not propagated."""

    class FakeSock:
        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            return False

        def settimeout(self, value: Any) -> Any:
            pass

        def recv(self, size: Any) -> Any:
            raise ValueError("hostile recv")

        def sendall(self, data: Any) -> Any:
            pass

        def close(self) -> Any:
            pass

    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda *a, **k: FakeSock())

    result: dict[str, object] = run_service("127.0.0.1", ports=[80], timeout=0.5)

    assert result["services_found"] == 0
    assert result["results"] == []


def test_run_service_transport_failure_unnamed_type_on_connect_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unnamed exception type raised by create_connection is caught, not propagated."""

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise TypeError("hostile connect")

    monkeypatch.setattr("ethscan.service.socket.create_connection", boom)

    result: dict[str, object] = run_service("127.0.0.1", timeout=0.5)

    assert result["services_found"] == 0
    assert result["results"] == []


def test_format_service_report_json() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 3,
        "services_found": 2,
        "results": [
            {"port": 21, "banner": "220 FTP Server ready", "service": "FTP"},
            {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9", "service": "OpenSSH"},
        ],
    }
    output = format_service_report_json(data)
    assert "example.com" in output
    assert "FTP" in output
    assert "OpenSSH" in output
    assert '"port": 21' in output


def test_format_service_report_markdown() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 3,
        "services_found": 2,
        "results": [
            {"port": 21, "banner": "220 FTP Server ready", "service": "FTP"},
            {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9", "service": "OpenSSH"},
        ],
    }
    output = format_service_report_markdown(data)
    assert "# ethscan Service Detection Report" in output
    assert "example.com" in output
    assert "**Ports Scanned:** 3" in output
    assert "**Services Found:** 2" in output
    assert "## Detected Services" in output
    assert "| 21 | FTP |" in output
    assert "| 22 | OpenSSH |" in output


def test_format_service_report_markdown_no_results() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 3,
        "services_found": 0,
        "results": [],
    }
    output = format_service_report_markdown(data)
    assert "*No services detected.*" in output


def test_format_service_report_markdown_non_list_results() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 3,
        "services_found": 0,
        "results": "not-a-list",
    }
    output = format_service_report_markdown(data)
    assert "*No services detected.*" in output


def test_banner_truncation_in_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    long_banner = "A" * 100

    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        return port, long_banner, "TestService"

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("example.com", ports=[80], timeout=1.0)
    output = format_service_report_markdown(result)

    assert "..." in output
    assert len(next(line for line in output.split("\n") if "| 80 |" in line)) < 200


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_service_report_csv_basic() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 3,
        "services_found": 2,
        "results": [
            {"port": 21, "banner": "220 FTP Server ready", "service": "FTP"},
            {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9", "service": "OpenSSH"},
        ],
    }
    output = format_service_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "port,service,banner"
    assert "21,FTP,220 FTP Server ready" in lines[1]
    assert "22,OpenSSH,SSH-2.0-OpenSSH_8.9" in lines[2]


def test_format_service_report_csv_empty() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 3,
        "services_found": 0,
        "results": [],
    }
    output = format_service_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "port,service,banner"


def test_format_service_report_csv_missing_optional_fields() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 1,
        "services_found": 1,
        "results": [
            {"port": 8080},  # missing service, banner
        ],
    }
    output = format_service_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert "8080,," in lines[1]


def test_format_service_report_csv_pipe_escaping() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 1,
        "services_found": 1,
        "results": [
            {"port": 80, "banner": "pipe|banner|msg", "service": "weird|service"},
        ],
    }
    output = format_service_report_csv(data)

    # With QUOTE_MINIMAL, pipe characters don't require quoting
    assert "pipe|banner|msg" in output
    assert "weird|service" in output


def test_format_service_report_csv_strips_newlines_in_banners() -> None:
    """Banner newlines are stripped so each result stays on one CSV row."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "timeout": 3.0,
        "ports_scanned": 1,
        "services_found": 1,
        "results": [
            {
                "port": 22,
                "service": "OpenSSH",
                "banner": "SSH-2.0-OpenSSH_8.9\r\nOpenSSH_8.9 secondary line",
            }
        ],
    }
    output = format_service_report_csv(data)
    # Header row + one data row => exactly one newline (the row separator).
    # A banner newline that is NOT stripped will inject extra newlines.
    assert output.count("\n") == 1
    assert "\n" not in output.split("\n", 1)[1]


# ---------------------------------------------------------------------------
# grab_banner real socket paths (lines 125-154 previously uncovered)
# ---------------------------------------------------------------------------


def test_grab_banner_success_with_signature(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover lines 125-129: connect, recv banner, decode, match signature."""

    class FakeSock:
        def __init__(self, data: Any) -> None:
            self._data = data
            self._sent = b""

        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if self._data:
                chunk = self._data[:n]
                self._data = self._data[n:]
                return chunk
            return b""

        def sendall(self, data: Any) -> Any:
            self._sent += data

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    banner_bytes = b"220 ProFTPD 1.3.5 Server ready.\r\n"
    fake = FakeSock(banner_bytes)

    def fake_create_connection(addr: Any, timeout: Any=None) -> Any:
        return fake

    monkeypatch.setattr("ethscan.service.socket.create_connection", fake_create_connection)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 21, 2.0)
    assert port_ret == 21
    assert banner_ret is not None
    assert "ProFTPD" in banner_ret
    # "ProFTPD" contains "FTP" so the first ftp signature matches first
    assert service == "FTP"


def test_grab_banner_no_signature_falls_back_to_upper(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover lines 147-154: banner present, service_name known, no signature match."""
    class FakeSock:
        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b"220 something unknown\r\n"

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 21, 2.0)
    assert port_ret == 21
    assert banner_ret is not None
    assert service == "FTP"  # COMMON_SERVICE_PORTS[21] == 'ftp' -> upper()


def test_grab_banner_http_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover lines 133-141: http/https banner empty triggers HTTP HEAD request."""
    class FakeSock:
        def __init__(self) -> None:
            self._initial = True
            self._sent = b""

        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if self._initial:
                self._initial = False
                return b""  # initial banner empty
            # Respond to HTTP HEAD request
            return b"HTTP/1.1 200 OK\r\nServer: nginx\r\n\r\n"

        def sendall(self, data: Any) -> Any:
            self._sent += data

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 80, 2.0)
    assert port_ret == 80
    assert banner_ret is not None
    assert "nginx" in banner_ret
    assert service == "HTTP"  # first http signature matches 200 OK


def test_grab_banner_http_fallback_uses_real_crlf(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: the HTTP HEAD request must carry real CRLF, not literal backslashes."""
    class FakeSock:
        def __init__(self) -> None:
            self._initial = True
            self._sent = b""

        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if self._initial:
                self._initial = False
                return b""  # initial banner empty
            return b"HTTP/1.1 200 OK\r\nServer: nginx\r\n\r\n"

        def sendall(self, data: Any) -> Any:
            self._sent += data

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    grab_banner("127.0.0.1", 80, 2.0)
    # The request bytes must contain real CRLF (0x0d 0x0a), not the two-character
    # literal sequence backslash-r-backslash-n that a doubled-escape string would emit.
    assert b"\r\n" in fake._sent
    assert b"\\r\\n" not in fake._sent
    assert fake._sent.startswith(b"HEAD / HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")


def test_grab_banner_http_fallback_ipv6_host_is_bracketed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: an IPv6 host in the HEAD request's ``Host`` header is bracketed.

    A bare IPv6 literal (``Host: ::1``) is invalid per RFC 7230 5.4 and is
    rejected or misrouted by strict servers and proxies; ``grab_banner`` must
    send the bracketed form (``Host: [::1]``).
    """
    class FakeSock:
        def __init__(self) -> None:
            self._initial = True
            self._sent = b""

        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if self._initial:
                self._initial = False
                return b""  # initial banner empty
            return b"HTTP/1.1 200 OK\r\nServer: nginx\r\n\r\n"

        def sendall(self, data: Any) -> Any:
            self._sent += data

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    grab_banner("::1", 80, 2.0)
    assert b"Host: [::1]\r\n" in fake._sent
    assert b"Host: ::1\r\n" not in fake._sent


def test_grab_banner_http_fallback_oserror_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover lines 140-141: OSError during HTTP fallback recv is swallowed."""
    import socket as _socket

    class FakeSock:
        def __init__(self) -> None:
            self._initial = True

        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if self._initial:
                self._initial = False
                return b""  # initial banner empty
            raise _socket.timeout("recv timeout")

        def sendall(self, data: Any) -> Any:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 80, 2.0)
    assert port_ret == 80
    assert banner_ret is None
    assert service is None


def test_grab_banner_signature_with_capture_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover line 151: pattern with capture group sets detected_service to group(1).

    Use a banner that skips the first http signature (no 200 OK line) so the
    second pattern (Server: header with capture group) is reached.
    """
    class FakeSock:
        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b"Server: Apache/2.4.1\r\n\r\n"

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 80, 2.0)
    assert port_ret == 80
    assert banner_ret is not None
    assert service == "Apache/2.4.1"


def test_grab_banner_initial_recv_oserror_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover lines 130-131: OSError during initial banner recv is swallowed."""
    import socket as _socket

    class FakeSock:
        def __init__(self) -> None:
            self._initial = True

        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if self._initial:
                self._initial = False
                raise _socket.timeout("initial banner timeout")
            return b""

        def sendall(self, data: Any) -> Any:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 80, 2.0)
    assert port_ret == 80
    assert banner_ret is None
    assert service is None


def test_grab_banner_service_without_signatures(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover line 162: a known service with no signature patterns falls back to upper()."""
    class FakeSock:
        def settimeout(self, timeout: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b"some dns banner\r\n"

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

    fake = FakeSock()
    monkeypatch.setattr("ethscan.service.socket.create_connection", lambda addr, timeout=None: fake)
    port_ret, banner_ret, service = grab_banner("127.0.0.1", 53, 2.0)
    assert port_ret == 53
    assert banner_ret is not None
    assert service == "DNS"  # COMMON_SERVICE_PORTS[53] == 'dns' -> upper(), no signatures


def test_run_service_sort_key_fallback_for_non_int_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover lines 211-213: a non-int port value falls through to the sort-key fallback."""
    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        # Return a port that is not an int so _port_key's int() conversion raises.
        return "not-a-port", "banner", "TestService"

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("example.com", ports=[80], timeout=1.0)

    assert result["services_found"] == 1
    results = cast("list[dict[str, object]]", result["results"])
    assert results[0]["port"] == "not-a-port"


def test_run_service_rejects_empty_target() -> None:
    """An empty, whitespace, or scheme-only target raises TargetSpecError."""
    from ethscan.target import TargetSpecError

    for bad in ("", "   ", "https://"):
        with pytest.raises(
            TargetSpecError, match="Could not parse host from target"
        ):
            run_service(bad, ports=[80], timeout=1.0)


def test_run_service_service_without_banner(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover branch 197->199: entry with truthy service but falsy banner omits banner key."""
    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        return port, "", "TestService"  # empty banner, truthy service

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("example.com", ports=[80], timeout=1.0)

    assert result["services_found"] == 1
    results = cast("list[dict[str, object]]", result["results"])
    assert len(results) == 1
    entry = results[0]
    assert "banner" not in entry
    assert entry["service"] == "TestService"


def test_run_service_banner_without_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover branch 199->201: entry with truthy banner but falsy service omits service key."""
    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        return port, "some banner data", None  # truthy banner, no service

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("example.com", ports=[80], timeout=1.0)

    assert result["services_found"] == 1
    results = cast("list[dict[str, object]]", result["results"])
    assert len(results) == 1
    entry = results[0]
    assert entry["banner"] == "some banner data"
    assert "service" not in entry


def test_run_service_port_key_fallback_for_non_dict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover branch 205->210: _port_key returns 0 for non-dict or invalid port."""
    def mock_grab_banner(host: Any, port: Any, timeout: Any) -> Any:
        # Return a non-dict to trigger the fallback in _port_key
        return "not-a-dict", "banner", "TestService"

    monkeypatch.setattr("ethscan.service.grab_banner", mock_grab_banner)

    result: dict[str, object] = run_service("example.com", ports=[80], timeout=1.0)

    assert result["services_found"] == 1
    results = cast("list[dict[str, object]]", result["results"])
    assert len(results) == 1
    # The port value is the string "not-a-dict" which _port_key can't parse
    # so the sort key falls back to 0 but the entry is still added
    assert results[0]["port"] == "not-a-dict"


def test_port_key_fallback_non_dict() -> None:
    """_port_key returns 0 for non-dict input (branch 205->210 / not-a-dict)."""
    from ethscan.service import _port_key
    assert _port_key("not-a-dict") == 0
    assert _port_key(None) == 0
    assert _port_key(123) == 0


def test_port_key_fallback_invalid_port_value() -> None:
    """_port_key returns 0 when port value cannot be converted to int."""
    from ethscan.service import _port_key
    assert _port_key({"port": "not-a-number"}) == 0
    assert _port_key({"port": object()}) == 0

def test_format_service_report_markdown_non_dict_data() -> None:
    """Markdown formatter handles non-dict data input."""
    out = format_service_report_markdown(None)  # type: ignore[arg-type]
    assert "# ethscan Service Detection Report" in out
    assert "*No services detected.*" in out


def test_format_service_report_markdown_skips_non_dict_result() -> None:
    """Markdown formatter skips non-dict entries in results list."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "ports_scanned": 1,
        "services_found": 1,
        "results": ["not-a-dict", {"port": 80, "service": "HTTP", "banner": "ok"}],
    }
    out = format_service_report_markdown(data)
    assert "| 80 | HTTP | ok |" in out


def test_format_service_report_csv_non_dict_data() -> None:
    """CSV formatter returns header only for non-dict data."""
    out = format_service_report_csv(None)  # type: ignore[arg-type]
    assert out.strip() == "port,service,banner"


def test_format_service_report_csv_skips_non_dict_result() -> None:
    """CSV formatter skips non-dict entries in results list."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "ports_scanned": 1,
        "services_found": 1,
        "results": ["not-a-dict", {"port": 80, "service": "HTTP", "banner": "ok"}],
    }
    out = format_service_report_csv(data)
    lines = [line.rstrip("\r") for line in out.strip().split("\n")]
    assert lines[0] == "port,service,banner"
    assert lines[1] == "80,HTTP,ok"


def test_format_service_report_markdown_entry_without_banner() -> None:
    """Markdown row renders when banner is absent (no truncation branch)."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "ports_scanned": 1,
        "services_found": 1,
        "results": [{"port": 80, "service": "HTTP"}],
    }
    out = format_service_report_markdown(data)
    assert "| 80 | HTTP |  |" in out


def test_format_service_report_csv_non_list_results() -> None:
    """CSV formatter handles non-list results value."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "ports_scanned": 1,
        "services_found": 0,
        "results": "not-a-list",
    }
    out = format_service_report_csv(data)
    assert out.strip() == "port,service,banner"


# ---------------------------------------------------------------------------
# Pure helper functions: _parse_banner_service, _parse_banner_version
# ---------------------------------------------------------------------------


def test_parse_banner_service_none_inputs() -> None:
    """None or empty inputs return None."""
    assert _parse_banner_service(None, "ssh") is None
    assert _parse_banner_service("", "ssh") is None
    assert _parse_banner_service("banner", None) is None
    assert _parse_banner_service("banner", "") is None


def test_parse_banner_service_unknown_service() -> None:
    """Service not in COMMON_SERVICE_PORTS but known returns upper()."""
    assert _parse_banner_service("some banner", "dns") == "DNS"
    assert _parse_banner_service("some banner", "smb") == "SMB"


def test_parse_banner_service_known_service_no_signatures_match() -> None:
    """Service with signatures but no match returns upper()."""
    # FTP signature requires "FTP" in banner, this won't match
    assert _parse_banner_service("220 Welcome to my server", "ftp") == "FTP"


def test_parse_banner_service_ftp_signatures() -> None:
    """FTP signatures match correctly - first match wins."""
    assert _parse_banner_service("220 FTP Server ready", "ftp") == "FTP"
    # "FileZilla" does not contain "FTP" so first pattern doesn't match, second does
    assert _parse_banner_service("220 FileZilla Server", "ftp") == "FileZilla FTP"
    # "ProFTPD" contains "FTP" (in ProFTP) so first pattern matches
    assert _parse_banner_service("220 ProFTPD 1.3.5", "ftp") == "FTP"
    # "vsftpd" contains "FTP" (in vsftp) so first pattern matches
    assert _parse_banner_service("220 vsftpd 3.0.3", "ftp") == "FTP"
    # "Pure-FTPd" contains "FTP" so first pattern matches
    assert _parse_banner_service("220 Pure-FTPd", "ftp") == "FTP"


def test_parse_banner_service_ssh_signatures() -> None:
    """SSH signatures match correctly."""
    assert _parse_banner_service("SSH-2.0-OpenSSH_8.9", "ssh") == "OpenSSH"
    assert _parse_banner_service("SSH-2.0-Dropbear_2022.82", "ssh") == "Dropbear SSH"
    assert _parse_banner_service("SSH-2.0-libssh_0.9.6", "ssh") == "libssh"


def test_parse_banner_service_telnet_signatures() -> None:
    """Telnet signatures match correctly."""
    assert _parse_banner_service("login: ", "telnet") == "Telnet"
    assert _parse_banner_service("Password: ", "telnet") == "Telnet"


def test_parse_banner_service_smtp_signatures() -> None:
    """SMTP signatures match correctly - first match wins."""
    # First pattern matches ESMTP
    assert _parse_banner_service("220 ESMTP Postfix", "smtp") == "SMTP"
    # "220 Postfix" does not contain "ESMTP" so second pattern matches
    assert _parse_banner_service("220 Postfix SMTP Server", "smtp") == "Postfix SMTP"
    assert _parse_banner_service("220 Exim 4.96", "smtp") == "Exim SMTP"
    assert _parse_banner_service("220 Sendmail 8.17.1", "smtp") == "Sendmail"


def test_parse_banner_service_pop3_signatures() -> None:
    """POP3 signatures match correctly."""
    assert _parse_banner_service("+OK POP3 ready", "pop3") == "POP3"
    assert _parse_banner_service("+OK Dovecot ready", "pop3") == "Dovecot POP3"


def test_parse_banner_service_imap_signatures() -> None:
    """IMAP signatures match correctly - first match wins."""
    assert _parse_banner_service("* OK IMAP4 ready", "imap") == "IMAP"
    # "* OK Dovecot IMAP" contains "IMAP" so first pattern matches
    assert _parse_banner_service("* OK Dovecot IMAP", "imap") == "IMAP"


def test_parse_banner_service_http_signatures() -> None:
    """HTTP signatures match correctly."""
    assert _parse_banner_service("HTTP/1.1 200 OK", "http") == "HTTP"
    assert _parse_banner_service("Server: nginx/1.18.0", "http") == "nginx/1.18.0"
    assert _parse_banner_service("Server: Apache/2.4.41", "http") == "Apache/2.4.41"


def test_parse_banner_service_https_signatures() -> None:
    """HTTPS signatures match correctly."""
    assert _parse_banner_service("HTTP/1.1 200 OK", "https") == "HTTPS"
    assert _parse_banner_service("Server: nginx/1.18.0", "https") == "nginx/1.18.0"


def test_parse_banner_service_mysql_signatures() -> None:
    """MySQL signatures match correctly."""
    assert _parse_banner_service("12345678mysql", "mysql") == "MySQL"
    assert _parse_banner_service("12345678MariaDB", "mysql") == "MariaDB"


def test_parse_banner_service_rdp_signatures() -> None:
    """RDP signatures match correctly."""
    assert _parse_banner_service("\x03\x00\x00\x13\x0e\xd0", "rdp") == "RDP"


def test_parse_banner_service_vnc_signatures() -> None:
    """VNC signatures match correctly."""
    assert _parse_banner_service("RFB 003.008", "vnc") == "VNC"


def test_parse_banner_service_redis_signatures() -> None:
    """Redis signatures match correctly."""
    assert _parse_banner_service("+PONG", "redis") == "Redis"
    assert _parse_banner_service("-ERR unknown command", "redis") == "Redis"


def test_parse_banner_service_mongodb_signatures() -> None:
    """MongoDB signatures match correctly."""
    assert _parse_banner_service(
        "It looks like you are trying to access MongoDB", "mongodb"
    ) == "MongoDB"


def test_parse_banner_service_postgresql_signatures() -> None:
    """PostgreSQL signatures match correctly."""
    assert _parse_banner_service("E: FATAL: database does not exist", "postgresql") == "PostgreSQL"
    assert _parse_banner_service("S: FATAL: role does not exist", "postgresql") == "PostgreSQL"


def test_parse_banner_version_none_inputs() -> None:
    """None or empty inputs return None."""
    assert _parse_banner_version(None, "ssh") is None
    assert _parse_banner_version("", "ssh") is None
    assert _parse_banner_version("banner", None) is None
    assert _parse_banner_version("banner", "") is None


def test_parse_banner_version_unknown_service() -> None:
    """Service not in signatures returns None."""
    assert _parse_banner_version("some banner", "dns") is None
    assert _parse_banner_version("some banner", "smb") is None


def test_parse_banner_version_capture_groups() -> None:
    """Version extraction from capture groups works."""
    # HTTP Server header capture group
    assert _parse_banner_version("Server: nginx/1.18.0", "http") == "nginx/1.18.0"
    assert _parse_banner_version("Server: Apache/2.4.41", "http") == "Apache/2.4.41"
    assert _parse_banner_version("Server: Microsoft-IIS/10.0", "http") == "Microsoft-IIS/10.0"
    assert _parse_banner_version("Server: nginx/1.18.0", "https") == "nginx/1.18.0"


def test_parse_banner_version_no_capture_group() -> None:
    """Signatures without capture groups return None for version."""
    # FTP signatures have no capture groups
    assert _parse_banner_version("220 FileZilla Server", "ftp") is None
    assert _parse_banner_version("220 ProFTPD 1.3.5", "ftp") is None
    # SSH signatures have no capture groups
    assert _parse_banner_version("SSH-2.0-OpenSSH_8.9", "ssh") is None
    # Telnet signatures have no capture groups
    assert _parse_banner_version("login: ", "telnet") is None


def test_parse_banner_version_case_insensitive() -> None:
    """Matching is case-insensitive."""
    assert _parse_banner_version("server: nginx/1.18.0", "http") == "nginx/1.18.0"
    assert _parse_banner_version("SERVER: Apache/2.4.41", "http") == "Apache/2.4.41"
    assert _parse_banner_version("Server: NGINX/1.18", "https") == "NGINX/1.18"


def test_parse_banner_version_malformed_version_strings() -> None:
    """Malformed version strings return captured group (may be space)."""
    # "Server:" - no space after colon, \s* matches zero, then [^\r\n]+ needs at least one char -> no match
    assert _parse_banner_version("Server:", "http") is None
    # "Server: " - \s* matches space, [^\r\n]+ matches space (one char) -> captures " "
    assert _parse_banner_version("Server: ", "http") == " "
    assert _parse_banner_version("Server: nginx", "http") == "nginx"
    assert _parse_banner_version("Server: nginx/", "http") == "nginx/"


def test_parse_banner_version_empty_value_does_not_cross_lines() -> None:
    """An empty same-line Server value must not capture the next line's header."""
    assert _parse_banner_version("Server: \nDate: Mon, 01 Jan 2024\n", "http") == " "
    assert _parse_banner_version("Server: \nStatus: 200 OK\n", "https") == " "
    assert _parse_banner_version("Server:\nContent-Type: text/html", "http") is None
    assert _parse_banner_version("Server: \t\nX-Powered-By: PHP", "http") == "\t"


def test_parse_banner_version_non_ascii() -> None:
    """Non-ASCII characters in banner handled correctly."""
    assert _parse_banner_version("Server: nginx/1.18.0 日本語", "http") == "nginx/1.18.0 日本語"


def test_parse_banner_version_control_chars() -> None:
    """Control characters in banner handled correctly."""
    assert _parse_banner_version("Server: nginx\x00/1.18", "http") == "nginx\x00/1.18"


def test_parse_banner_version_very_long_banner() -> None:
    """Very long banner handled correctly."""
    long_version = "nginx/" + "1." * 1000
    banner = f"Server: {long_version}"
    assert _parse_banner_version(banner, "http") == long_version
