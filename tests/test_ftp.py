"""Tests for the ethscan ftp module."""

from __future__ import annotations

import csv
import ftplib
import io
import json
import socket
import socketserver
import struct
import threading
from typing import Any

import pytest

from ethscan.ftp import (
    DEFAULT_PORT,
    _assess_ftp_version,
    _connect,
    _normalize_target,
    format_ftp_report_csv,
    format_ftp_report_json,
    format_ftp_report_markdown,
    run_ftp,
)
from ethscan.target import TargetSpecError

# ---------------------------------------------------------------------------
# Fake FTP client (mirrors the ftplib.FTP interface) for deterministic tests
# ---------------------------------------------------------------------------


class _FakeFTP:
    """A stateful fake FTP client driven by class-level config.

    Behaves like ``ftplib.FTP``: ``connect`` stores host/port, ``getwelcome``
    returns the configured greeting, ``login`` simulates anonymous auth, and
    ``close`` is a no-op.
    """

    config: dict[str, Any] | None = None

    def __init__(self) -> None:
        self.host: str | None = None
        self.port: int | None = None
        self.config: dict[str, Any] = {}
        self.connected = False
        self.closed = False

    def connect(self, host: str, port: int = 21, timeout: float = 30) -> str:
        if isinstance(self.config, dict) and self.config.get("refuse"):
            raise ConnectionRefusedError("Connection refused")
        if isinstance(self.config, dict) and self.config.get("timeout"):
            raise socket.timeout("timed out")
        self.host = host
        self.port = port
        self.connected = True
        banner = self.config.get("banner") if isinstance(self.config, dict) else None
        return banner or "220 fake.ftp.example FTP server ready"

    def getwelcome(self) -> str:
        if not self.connected:
            raise ftplib.Error("not connected")
        if isinstance(self.config, dict) and self.config.get("no_welcome"):
            raise ftplib.Error("503 Bad sequence of commands")
        cfg = self.config if isinstance(self.config, dict) else {}
        return cfg.get("banner", "220 fake.ftp.example FTP server ready") if cfg.get("banner") is not None else "220 fake.ftp.example FTP server ready"

    def login(self, user: str = "anonymous", passwd: str = "", account: str = "") -> str:
        cfg = self.config if isinstance(self.config, dict) else {}
        if cfg.get("anonymous_allowed", True):
            return "230 " + str(cfg.get("login_msg", "Login successful"))
        raise ftplib.Error(str(cfg.get("login_err", "530 Login incorrect")))

    def close(self) -> None:
        cfg = self.config if isinstance(self.config, dict) else {}
        if cfg.get("close_raises"):
            raise ftplib.Error("close failed")
        self.closed = True


# ---------------------------------------------------------------------------
# Fake FTP server (real socket) for the hostile-answer tests
# ---------------------------------------------------------------------------


class _FakeFTPHandler(socketserver.BaseRequestHandler):
    """A tiny stateful fake FTP server driven by the server instance config.

    The ``mode`` key of the config selects the hostile behaviour:

    * ``normal`` -- answer USER with 331 and PASS with 230 (or 530).
    * ``close_without_greeting`` -- close the connection without a greeting.
    * ``close_during_login`` -- close the connection instead of answering USER.
    * ``reset_during_login`` -- reset the connection instead of answering USER.
    * ``non_utf8_during_login`` -- answer USER with a byte that is not UTF-8.
    """

    def handle(self) -> None:
        s = self.request
        s.settimeout(5.0)
        cfg = self.server.ftp_config  # type: ignore[attr-defined]
        mode = cfg.get("mode", "normal")

        if mode == "close_without_greeting":
            s.close()
            return

        banner = cfg.get("banner", "220 fake.ftp.example ready")
        s.sendall(banner.encode("utf-8") + b"\r\n")

        sockfile = s.makefile("rb")
        while True:
            try:
                line = sockfile.readline()
            except (OSError, socket.timeout):
                break
            if not line:
                break
            command = line.decode("utf-8", errors="replace").strip().upper()

            if command.startswith("USER"):
                if mode == "close_during_login":
                    s.close()
                    return
                if mode == "reset_during_login":
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    s.close()
                    return
                if mode == "non_utf8_during_login":
                    s.sendall(b"331 password required \xff\r\n")
                    continue
                s.sendall(b"331 password required\r\n")
            elif command.startswith("PASS"):
                if cfg.get("anonymous_allowed", True):
                    s.sendall(b"230 logged in\r\n")
                else:
                    s.sendall(b"530 login incorrect\r\n")
            elif command.startswith("QUIT"):
                s.sendall(b"221 bye\r\n")
                break
            else:
                s.sendall(b"500 unknown command\r\n")


class _FakeFTPServer(socketserver.TCPServer):
    allow_reuse_address = True
    ftp_config: dict[str, Any]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.ftp_config = {}


@pytest.fixture()
def fake_ftp() -> Any:
    """Start a fake FTP server; yield (host, port, server) and shut it down."""
    server = _FakeFTPServer(("127.0.0.1", 0), _FakeFTPHandler)
    server.ftp_config = {}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "127.0.0.1", server.server_address[1], server
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# _normalize_target
# ---------------------------------------------------------------------------


def test_normalize_target_bare_host() -> None:
    host, port = _normalize_target("ftp.example.com")
    assert host == "ftp.example.com"
    assert port == DEFAULT_PORT


def test_normalize_target_host_port() -> None:
    host, port = _normalize_target("ftp.example.com:2121")
    assert host == "ftp.example.com"
    assert port == 2121


def test_normalize_target_url_with_port() -> None:
    host, port = _normalize_target("ftp://ftp.example.com:2121")
    assert host == "ftp.example.com"
    assert port == 2121


def test_normalize_target_url_default_port() -> None:
    host, port = _normalize_target("ftp://ftp.example.com")
    assert host == "ftp.example.com"
    assert port == DEFAULT_PORT


def test_normalize_target_empty_raises() -> None:
    with pytest.raises(ValueError):
        _normalize_target("   ")


def test_normalize_target_ipv6_url() -> None:
    host, port = _normalize_target("ftp://[::1]:21")
    assert host == "::1"
    assert port == 21
    host, port = _normalize_target("[::1]:21")
    assert host == "::1"
    assert port == 21
    host, port = _normalize_target("[::1]")
    assert host == "::1"
    assert port == DEFAULT_PORT


def test_normalize_target_bracket_host_nondigit_port_suffix() -> None:
    # Bracketed host:port form with a non-numeric port is rejected, like
    # the scheme-qualified form.
    with pytest.raises(TargetSpecError, match="Invalid port 'notaport'"):
        _normalize_target("[::1]:notaport")
    # bracket_end <= 0 path: empty host inside brackets remains unparsable
    with pytest.raises(ValueError):
        _normalize_target("[]:21")


def test_normalize_target_host_nondigit_port_suffix() -> None:
    with pytest.raises(TargetSpecError, match="Invalid port 'abc'"):
        _normalize_target("host:abc")


# ---------------------------------------------------------------------------
# _connect
# ---------------------------------------------------------------------------


def test_connect_uses_connector() -> None:
    captured: dict[str, Any] = {}

    class Recorder:
        def connect(self, host: str, port: int, timeout: float = 30) -> str:
            captured["host"] = host
            captured["port"] = port
            captured["timeout"] = timeout
            return "ok"

        def close(self) -> None:
            pass

    client = _connect("127.0.0.1", 21, 2.0, connector=Recorder)
    assert captured == {"host": "127.0.0.1", "port": 21, "timeout": 2.0}
    assert isinstance(client, Recorder)


def test_connect_real_ftplib_refused() -> None:
    # Connecting to a closed port should raise OSError (ConnectionRefusedError).
    with pytest.raises(OSError):
        _connect("127.0.0.1", 1, 1.0, connector=ftplib.FTP)


# ---------------------------------------------------------------------------
# _assess_ftp_version
# ---------------------------------------------------------------------------


def test_assess_ftp_version_modern() -> None:
    # vsFTPd 3.x is current; the version is reported but not flagged.
    findings = _assess_ftp_version("220 (vsFTPd 3.0.3)")
    assert "FTP server version: 3.0.3" in findings
    assert not any("out of support" in f for f in findings)


def test_assess_ftp_version_old() -> None:
    # vsFTPd 2.x is out of support.
    findings = _assess_ftp_version("220 (vsFTPd 2.3.4)")
    assert "FTP server version: 2.3.4" in findings
    assert any("Old FTP server version detected" in f for f in findings)
    assert any("out of support" in f for f in findings)


def test_assess_ftp_version_proftpd_old() -> None:
    # ProFTPD 1.x is out of support.
    findings = _assess_ftp_version("220 ProFTPD 1.3.5 Server")
    assert "FTP server version: 1.3.5" in findings
    assert any("out of support" in f for f in findings)


def test_assess_ftp_version_none() -> None:
    assert _assess_ftp_version(None) == []


def test_assess_ftp_version_empty() -> None:
    assert _assess_ftp_version("") == []


def test_assess_ftp_version_no_version() -> None:
    # A banner without a server version yields no findings.
    assert _assess_ftp_version("220 ftp.example.com FTP server ready") == []


def test_assess_ftp_version_ip_address_not_flagged() -> None:
    # An IPv4 address in the banner must not be mistaken for a version.
    assert _assess_ftp_version("220 192.168.1.1 FTP server ready") == []


def test_assess_ftp_version_case_insensitive() -> None:
    findings = _assess_ftp_version("220 (VsFtPd 2.3.4)")
    assert "FTP server version: 2.3.4" in findings
    assert any("out of support" in f for f in findings)


def test_assess_ftp_version_bare_major_old() -> None:
    # A bare single-component major below 3 is reported and flagged.
    findings = _assess_ftp_version("220 (vsFTPd 2)")
    assert findings == [
        "FTP server version: 2",
        "Old FTP server version detected (version 2; "
        "out of support, may lack security updates)",
    ]
    findings = _assess_ftp_version("220 ProFTPD 1 Server")
    assert "FTP server version: 1" in findings
    assert any("out of support" in f for f in findings)


def test_assess_ftp_version_bare_major_modern() -> None:
    # A bare major >= 3 is reported but not flagged.
    findings = _assess_ftp_version("220 vsFTPd 3")
    assert findings == ["FTP server version: 3"]


def test_assess_ftp_version_bare_major_no_boundary() -> None:
    # No word boundary between name and a bare major -> no match, like dotted.
    assert _assess_ftp_version("vsFTPd2") == []


# ---------------------------------------------------------------------------
# run_ftp – against local fake FTP client
# ---------------------------------------------------------------------------


def test_run_ftp_full_interaction() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"banner": "220 fake.ftp.example FTP server ready", "anonymous_allowed": True}
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is True
    assert result["host"] == "ftp.example.com"
    assert result["port"] == DEFAULT_PORT
    assert result["banner"] == "220 fake.ftp.example FTP server ready"
    assert result["welcome_message"] == result["banner"]
    assert result["anonymous_login"] is True
    assert result["anonymous_message"] == "anonymous login successful"
    assert result["error"] is None


def test_run_ftp_anonymous_disallowed() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {
            "banner": "220 fake.ftp.example FTP server ready",
            "anonymous_allowed": False,
            "login_err": "530 Anonymous access denied",
        }
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is True
    assert result["anonymous_login"] is False
    assert "Anonymous access denied" in result["anonymous_message"]
    assert result["error"] is None


def test_run_ftp_no_anonymous_check() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"banner": "220 fake.ftp.example FTP server ready"}
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, check_anonymous=False, connector=factory)
    assert result["connected"] is True
    assert result["anonymous_login"] is None
    assert result["anonymous_message"] is None
    assert result["check_anonymous"] is False


def test_run_ftp_connection_refused() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"refuse": True}
        return c

    result = run_ftp("127.0.0.1", port=1, timeout=1.0, connector=factory)
    assert result["connected"] is False
    assert result["banner"] is None
    assert result["anonymous_login"] is None
    assert result["error"] is not None
    assert "connection failed" in result["error"]


def test_run_ftp_connector_failure_leaves_client_unset() -> None:
    def bad_connector() -> None:
        raise RuntimeError("connector boom")

    result = run_ftp("ftp.example.com", connector=bad_connector)
    assert result["connected"] is False
    assert result["error"] == "connection failed: connector boom"


def test_run_ftp_connection_timeout() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"timeout": True}
        return c

    result = run_ftp("127.0.0.1", port=1, timeout=1.0, connector=factory)
    assert result["connected"] is False
    assert result["error"] is not None
    assert "connection failed" in result["error"]


def test_run_ftp_banner_read_failed() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"banner": "220 fake.ftp.example", "no_welcome": True}
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is True
    assert result["banner"] is None
    assert "banner read failed" in result["error"]


def test_run_ftp_transport_failure_is_reported() -> None:
    """A transport failure of an unnamed type is reported, not raised."""

    def factory() -> Any:
        raise RuntimeError("hostile transport")

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is False
    assert result["error"] is not None
    assert "connection failed" in result["error"]
    assert "hostile transport" in result["error"]


def test_run_ftp_banner_read_transport_failure_is_reported() -> None:
    """A banner that cannot be read is reported, not raised."""

    class _BoomBanner:
        def connect(self, host: str, port: int, timeout: float = 30) -> str:
            return "220 ready"

        def getwelcome(self) -> str:
            raise RuntimeError("hostile transport")

        def login(self, user: str = "anonymous", passwd: str = "", account: str = "") -> str:
            raise ftplib.Error("530 Login incorrect")

        def close(self) -> None:
            pass

    result = run_ftp("ftp.example.com", timeout=2.0, connector=_BoomBanner)
    assert result["connected"] is True
    assert result["banner"] is None
    assert "banner read failed" in result["error"]
    assert "hostile transport" in result["error"]


def test_run_ftp_close_raises_swallowed() -> None:
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"banner": "220 fake.ftp.example FTP server ready", "close_raises": True}
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is True
    assert result["error"] is None


def test_run_ftp_port_override() -> None:
    captured: dict[str, Any] = {}

    class Recorder:
        def connect(self, host: str, port: int, timeout: float = 30) -> str:
            captured["port"] = port
            captured["host"] = host
            return "220 ready"

        def getwelcome(self) -> str:
            return "220 ready"

        def login(self, user: str = "anonymous", passwd: str = "", account: str = "") -> str:
            return "230 ok"

        def close(self) -> None:
            pass

    result = run_ftp("ftp.example.com", port=2121, timeout=2.0, check_anonymous=False, connector=Recorder)
    assert captured["port"] == 2121
    assert captured["host"] == "ftp.example.com"
    assert result["port"] == 2121


def test_run_ftp_flags_old_version() -> None:
    # An old vsFTPd banner produces an out-of-support version finding.
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"banner": "220 (vsFTPd 2.3.4)", "anonymous_allowed": True}
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is True
    assert result["banner"] == "220 (vsFTPd 2.3.4)"
    assert any("Old FTP server version detected" in f for f in result["findings"])
    assert any("out of support" in f for f in result["findings"])


def test_run_ftp_modern_version_no_old_finding() -> None:
    # A modern vsFTPd banner reports the version without an old-version flag.
    def factory() -> Any:
        c = _FakeFTP()
        c.config = {"banner": "220 (vsFTPd 3.0.3)", "anonymous_allowed": True}
        return c

    result = run_ftp("ftp.example.com", timeout=2.0, connector=factory)
    assert result["connected"] is True
    assert "FTP server version: 3.0.3" in result["findings"]
    assert not any("out of support" in f for f in result["findings"])


def test_run_ftp_real_connection_refused() -> None:
    # Integration check: real ftplib against a closed port.
    result = run_ftp("127.0.0.1", port=1, timeout=1.0)
    assert result["connected"] is False
    assert result["error"] is not None
    assert "connection failed" in result["error"]


# ---------------------------------------------------------------------------
# run_ftp – against a real socket, with a hostile server
# ---------------------------------------------------------------------------


def test_run_ftp_anonymous_login_over_socket(fake_ftp: Any) -> None:
    # Control: an ordinary server is still probed over a real socket.
    host, port, server = fake_ftp
    server.ftp_config = {"mode": "normal"}
    result = run_ftp(host, port=port, timeout=5.0)
    assert result["connected"] is True
    assert result["banner"] == "220 fake.ftp.example ready"
    assert result["anonymous_login"] is True
    assert result["error"] is None


def test_run_ftp_login_denied_over_socket(fake_ftp: Any) -> None:
    # Control: a server that refuses the login is reported as "not allowed".
    host, port, server = fake_ftp
    server.ftp_config = {"mode": "normal", "anonymous_allowed": False}
    result = run_ftp(host, port=port, timeout=5.0)
    assert result["connected"] is True
    assert result["anonymous_login"] is False
    assert result["error"] is None


def test_run_ftp_server_closes_without_greeting(fake_ftp: Any) -> None:
    # A server that closes the connection without a greeting makes ftplib
    # raise EOFError, which the module's guard did not catch.
    host, port, server = fake_ftp
    server.ftp_config = {"mode": "close_without_greeting"}
    result = run_ftp(host, port=port, timeout=5.0)
    assert result["connected"] is False
    assert result["banner"] is None
    assert result["error"] is not None
    assert "connection failed" in result["error"]
    assert "closed the connection" in result["error"]


def test_run_ftp_server_closes_during_login(fake_ftp: Any) -> None:
    # A server that drops the connection instead of answering USER makes
    # ftplib raise EOFError.
    host, port, server = fake_ftp
    server.ftp_config = {"mode": "close_during_login"}
    result = run_ftp(host, port=port, timeout=5.0)
    assert result["connected"] is True
    assert result["anonymous_login"] is None
    assert result["error"] is not None
    assert "login failed" in result["error"]
    assert "closed the connection" in result["error"]


def test_run_ftp_server_resets_connection_during_login(fake_ftp: Any) -> None:
    # A server that resets the connection instead of answering USER makes
    # ftplib raise ConnectionResetError, an OSError.
    host, port, server = fake_ftp
    server.ftp_config = {"mode": "reset_during_login"}
    result = run_ftp(host, port=port, timeout=5.0)
    assert result["connected"] is True
    assert result["anonymous_login"] is None
    assert result["error"] is not None
    assert "login failed" in result["error"]


def test_run_ftp_non_utf8_reply_during_login(fake_ftp: Any) -> None:
    # A server that answers USER with a byte that is not UTF-8 makes ftplib
    # raise a UnicodeDecodeError, which is a ValueError.
    host, port, server = fake_ftp
    server.ftp_config = {"mode": "non_utf8_during_login"}
    result = run_ftp(host, port=port, timeout=5.0)
    assert result["connected"] is True
    assert result["anonymous_login"] is None
    assert result["error"] is not None
    assert "login failed" in result["error"]
    assert "decode" in result["error"]


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


_FTP_SAMPLE = {
    "target": "ftp.example.com",
    "host": "ftp.example.com",
    "port": 21,
    "connected": True,
    "banner": "220 (vsFTPd 3.0.3)",
    "welcome_message": "220 (vsFTPd 3.0.3)",
    "anonymous_login": True,
    "anonymous_message": "anonymous login successful",
    "check_anonymous": True,
    "error": None,
    "findings": [],
}

_FTP_SAMPLE_DENIED = {
    "target": "ftp.example.com",
    "host": "ftp.example.com",
    "port": 21,
    "connected": True,
    "banner": "220 (vsFTPd 3.0.3)",
    "welcome_message": "220 (vsFTPd 3.0.3)",
    "anonymous_login": False,
    "anonymous_message": "530 Login incorrect",
    "check_anonymous": True,
    "error": None,
    "findings": [],
}

_FTP_SAMPLE_FAILED = {
    "target": "dead.example.com",
    "host": "dead.example.com",
    "port": 21,
    "connected": False,
    "banner": None,
    "welcome_message": None,
    "anonymous_login": None,
    "anonymous_message": None,
    "check_anonymous": True,
    "error": "connection failed: [Errno 111] Connection refused",
}


def test_format_ftp_report_json() -> None:
    output = format_ftp_report_json(_FTP_SAMPLE)
    parsed = json.loads(output)
    assert parsed["host"] == "ftp.example.com"
    assert parsed["anonymous_login"] is True
    assert parsed["banner"] == "220 (vsFTPd 3.0.3)"


def test_format_ftp_report_json_failed() -> None:
    output = format_ftp_report_json(_FTP_SAMPLE_FAILED)
    parsed = json.loads(output)
    assert parsed["connected"] is False
    assert "refused" in parsed["error"]


def test_format_ftp_report_markdown() -> None:
    output = format_ftp_report_markdown(_FTP_SAMPLE)
    assert "# ethscan FTP Report" in output
    assert "ftp.example.com" in output
    assert "220 (vsFTPd 3.0.3)" in output
    assert "Anonymous Login:** allowed" in output


def test_format_ftp_report_markdown_denied() -> None:
    output = format_ftp_report_markdown(_FTP_SAMPLE_DENIED)
    assert "Anonymous Login:** disallowed" in output
    assert "530 Login incorrect" in output


def test_format_ftp_report_markdown_not_checked() -> None:
    data = dict(_FTP_SAMPLE)
    data = {**_FTP_SAMPLE, "anonymous_login": None, "anonymous_message": None, "check_anonymous": False}
    output = format_ftp_report_markdown(data)
    assert "Anonymous Login:** not checked" in output


def test_format_ftp_report_markdown_with_findings() -> None:
    data = {**_FTP_SAMPLE, "findings": ["FTP server version: 2.3.4", "Old FTP server version detected (version 2.3.4; out of support, may lack security updates)"]}
    output = format_ftp_report_markdown(data)
    assert "## Findings" in output
    assert "FTP server version: 2.3.4" in output
    assert "Old FTP server version detected" in output
    assert "out of support" in output


def test_format_ftp_report_markdown_connection_failed() -> None:
    output = format_ftp_report_markdown(_FTP_SAMPLE_FAILED)
    assert "Connected:** False" in output
    assert "Connection refused" in output
    assert "Anonymous Login:** not checked" in output


def test_format_ftp_report_csv() -> None:
    output = format_ftp_report_csv(_FTP_SAMPLE)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "host", "port", "banner", "anonymous_login", "anonymous_message", "error"]
    assert reader[1] == ["ftp.example.com", "ftp.example.com", "21", "220 (vsFTPd 3.0.3)", "true", "anonymous login successful", ""]


def test_format_ftp_report_csv_denied() -> None:
    output = format_ftp_report_csv(_FTP_SAMPLE_DENIED)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][4] == "false"
    assert reader[1][5] == "530 Login incorrect"


def test_format_ftp_report_csv_failed() -> None:
    output = format_ftp_report_csv(_FTP_SAMPLE_FAILED)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][4] == ""  # anonymous_login is None
    assert "Connection refused" in reader[1][6]


def test_format_ftp_report_csv_failed_with_findings() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": None,
        "anonymous_login": None,
        "anonymous_message": None,
        "error": "connection failed",
        "findings": ["Old FTP server version detected"],
    }
    output = format_ftp_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "host", "port", "banner", "anonymous_login", "anonymous_message", "error"]
    assert reader[1][6] == "connection failed"
    assert reader[2] == []
    assert reader[3] == ["finding"]
    assert reader[4][0] == "Old FTP server version detected"


def test_format_ftp_report_csv_comma_escaping() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 server, ready, for you",
        "anonymous_login": False,
        "anonymous_message": "530, no, way",
        "error": "",
    }
    output = format_ftp_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][3] == "220 server, ready, for you"
    assert reader[1][5] == "530, no, way"


def test_format_ftp_report_csv_error_keeps_collected_banner() -> None:
    """A banner read before a later login failure must not be dropped."""
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 server, ready, for you",
        "anonymous_login": False,
        "anonymous_message": "530, no, way",
        "error": "err, one, two",
    }
    output = format_ftp_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][3] == "220 server, ready, for you"
    assert reader[1][4] == "false"
    assert reader[1][5] == "530, no, way"
    assert reader[1][6] == "err, one, two"


def test_run_ftp_login_failure_csv_keeps_banner() -> None:
    """End-to-end: a successful banner survives a login failure in CSV output."""

    class _LoginFailsAfterBanner:
        def connect(self, host: str, port: int, timeout: float = 30) -> str:
            return "220 ready"

        def getwelcome(self) -> str:
            return "220 ready"

        def login(self, user: str = "anonymous", passwd: str = "", account: str = "") -> str:
            raise RuntimeError("hostile login transport")

        def close(self) -> None:
            pass

    result = run_ftp("ftp.example.com", timeout=2.0, connector=_LoginFailsAfterBanner)
    assert result["banner"] == "220 ready"
    assert result["error"] == "login failed: hostile login transport"
    reader = list(csv.reader(io.StringIO(format_ftp_report_csv(result))))
    assert reader[1][3] == "220 ready"
    assert reader[1][6] == "login failed: hostile login transport"


def test_format_ftp_report_csv_sanitizes_formula_banner() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "=cmd|' /C calc'!A0",
        "anonymous_login": False,
        "anonymous_message": "@SUM(A1:A2)",
        "error": "",
    }
    output = format_ftp_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][3] == "'=cmd|' /C calc'!A0"
    assert reader[1][5] == "'@SUM(A1:A2)"
    assert reader[1][6] == ""


from ethscan import ftp


def test_run_ftp_transport_failure_unnamed_type_on_connect_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """Transport failures of unnamed types on connect must not crash run_ftp."""

    class BadFTP:
        def connect(self, *args: Any, **kwargs: Any) -> Any:
            raise TypeError("hostile")

        def getwelcome(self) -> str:
            return ""

        def login(self, *args: Any, **kwargs: Any) -> Any:
            pass

        def close(self) -> None:
            pass

    result = ftp.run_ftp("127.0.0.1", connector=BadFTP)
    assert result["error"] is not None
    assert "hostile" in result["error"]


def test_run_ftp_banner_eof_error_reported() -> None:
    """Cover lines 135-137: getwelcome raising EOFError reports 'server closed'."""
    class _EofBanner:
        def connect(self, host: str, port: int, timeout: float = 30) -> str:
            return "220 ready"

        def getwelcome(self) -> str:
            raise EOFError("server closed the connection")

        def login(self, user: str = "anonymous", passwd: str = "", account: str = "") -> str:
            raise ftplib.Error("530 Login incorrect")

        def close(self) -> None:
            pass

    result = run_ftp("ftp.example.com", timeout=2.0, connector=_EofBanner)
    assert result["connected"] is True
    assert result["banner"] is None
    assert result["error"] == "banner read failed: server closed the connection"


def test_run_ftp_anonymous_login_unnamed_exception_reported() -> None:
    """Cover lines 177-180: an unnamed exception during login is reported."""
    class _BoomLogin:
        def connect(self, host: str, port: int, timeout: float = 30) -> str:
            return "220 ready"

        def getwelcome(self) -> str:
            return "220 ready"

        def login(self, user: str = "anonymous", passwd: str = "", account: str = "") -> str:
            raise RuntimeError("hostile login transport")

        def close(self) -> None:
            pass

    result = run_ftp("ftp.example.com", timeout=2.0, connector=_BoomLogin)
    assert result["connected"] is True
    assert result["anonymous_login"] is None
    assert result["error"] == "login failed: hostile login transport"
    assert result["anonymous_message"] == "login failed: hostile login transport"


def test_format_ftp_report_csv_with_findings() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 ProFTPD 1.3.5 Server",
        "anonymous_login": False,
        "anonymous_message": "",
        "error": None,
        "findings": ["FTP server version: 1.3.5", "Old FTP server version detected (version 1.3.5; out of support, may lack security updates)"],
    }
    output = format_ftp_report_csv(data)
    lines = output.splitlines()
    assert "finding" in lines
    assert "FTP server version: 1.3.5" in lines
    assert any("Old FTP server version detected" in line for line in lines)


def test_format_ftp_report_csv_no_findings() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 ProFTPD 1.3.5 Server",
        "anonymous_login": False,
        "anonymous_message": "",
        "error": None,
    }
    output = format_ftp_report_csv(data)
    assert "finding" not in output


def test_format_ftp_report_csv_anonymous_not_checked() -> None:
    data = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 ProFTPD 1.3.5 Server",
        "anonymous_login": None,
        "anonymous_message": None,
        "error": None,
    }
    output = format_ftp_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "host", "port", "banner", "anonymous_login", "anonymous_message", "error"]
    assert reader[1][4] == ""
    assert reader[1][5] == ""
    assert reader[1][6] == ""


def test_format_ftp_report_markdown_non_dict() -> None:
    """Cover line 231: a non-dict payload is reset to {} instead of raising."""
    hostiles: tuple[object, ...] = (None, [], "not a dict", 123, ("tuple",), {"nested": {"bad": "data"}})
    for hostile in hostiles:
        output = format_ftp_report_markdown(hostile)  # type: ignore[arg-type]
        assert "# ethscan FTP Report" in output
        assert "Target:**" in output
        assert "Anonymous Login:** not checked" in output


def test_format_ftp_report_csv_non_dict() -> None:
    """Cover line 275: a non-dict payload is reset to {} instead of raising."""
    hostiles: tuple[object, ...] = (None, [], "not a dict", 123, ("tuple",))
    for hostile in hostiles:
        output = format_ftp_report_csv(hostile)  # type: ignore[arg-type]
        reader = list(csv.reader(io.StringIO(output)))
        assert reader[0] == ["target", "host", "port", "banner", "anonymous_login", "anonymous_message", "error"]
        assert reader[1] == ["", "", "", "", "", "", ""]


def test_run_ftp_none_target_is_target_spec_error() -> None:
    """run_ftp(None) reports via TargetSpecError, never a raw traceback."""
    with pytest.raises(TargetSpecError):
        run_ftp(None)  # type: ignore[arg-type]
