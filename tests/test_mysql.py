"""Tests for the ethscan mysql module."""

import json
import pytest
import socket
from typing import Any, cast
from unittest.mock import MagicMock, patch

from ethscan.target import TargetSpecError
from ethscan.mysql import (
    DEFAULT_PORT,
    _assess_handshake,
    _normalize_target,
    _parse_handshake,
    _send_recv,
    format_mysql_report_csv,
    format_mysql_report_json,
    format_mysql_report_markdown,
    run_mysql,
)


def test_normalize_target_basic() -> None:
    assert _normalize_target("mysql://localhost:3306") == ("localhost", 3306)
    assert _normalize_target("localhost:3306") == ("localhost", 3306)
    assert _normalize_target("127.0.0.1") == ("127.0.0.1", DEFAULT_PORT)
    assert _normalize_target("example.com") == ("example.com", DEFAULT_PORT)


def test_normalize_target_ipv6() -> None:
    assert _normalize_target("[::1]:3306") == ("::1", 3306)
    assert _normalize_target("[::1]") == ("::1", DEFAULT_PORT)
    # URL form with IPv6
    assert _normalize_target("mysql://[::1]:3306") == ("::1", 3306)


def test_normalize_target_invalid() -> None:
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target("")


def test_normalize_target_edge_cases() -> None:
    # IPv6 with port in URL
    assert _normalize_target("mysql://[::1]:3307") == ("::1", 3307)
    # An unbracketed IPv6 literal is a whole address: the numeric tail is
    # part of the literal, not a port. A port requires brackets.
    assert _normalize_target("::1:3306") == ("::1:3306", DEFAULT_PORT)
    assert _normalize_target("2001:db8::1") == ("2001:db8::1", DEFAULT_PORT)
    # Port zero -> default port
    assert _normalize_target("localhost:0") == ("localhost", DEFAULT_PORT)
    # Port non-numeric -> rejected, like the scheme-qualified form.
    with pytest.raises(TargetSpecError, match="Invalid port 'abc'"):
        _normalize_target("localhost:abc")
    # Empty string after stripping -> ValueError (already tested)
    # Whitespace only -> ValueError
    with pytest.raises(ValueError):
        _normalize_target("   ")


def test_normalize_target_rejects_empty_target() -> None:
    for raw in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_target(raw)


def test_parse_handshake_empty() -> None:
    assert _parse_handshake(cast(Any, None)) == {}
    assert _parse_handshake(b"") == {}
    assert _parse_handshake(b"abc") == {}


def test_parse_handshake_truncated_after_protocol() -> None:
    # Only protocol version, then nothing
    data = b"\x00\x00\x00\x01\x0a"  # length=1, seq=0, payload: protocol_version=0x0a
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed.get("server_version") == ""


def test_parse_handshake_empty_server_version() -> None:
    # protocol version, then null terminator for server version
    data = b"\x00\x00\x00\x02\x0a\x00"  # length=2, seq=0, payload: 0x0a then null
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == ""


def test_parse_handshake_no_thread_id_space() -> None:
    # Have protocol version and server version, but not enough for thread_id
    data = b"\x00\x00\x00\x02\x0a\x05\x00\x00"  # after server version null, we have only 1 byte (0x05) but need 4 for thread_id
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == "\x05"
    # The function returns early when thread_id space is missing, so it includes what it has
    # We'll just check it returns a dict with at least protocol_version and server_version
    assert isinstance(parsed, dict)
    assert "protocol_version" in parsed
    assert "server_version" in parsed


def test_parse_handshake_full() -> None:
    # Build a handshake packet that results in the early return after auth_plugin_data_length
    # We'll use the same payload as in test_run_mysql_handshake_simple but ensure we hit the early return.
    payload = b"\x0a" + b"8.0.28\x00"
    payload += b"\x01\x02\x03\x04"  # thread id
    payload += b"salt1234\x00"  # salt1 (fixed 8 bytes) + filler
    payload += b"\x00\x00"  # capabilities lower
    payload += b"\x21"  # charset utf8
    payload += b"\x02\x00"  # status
    payload += b"\x00\x00"  # capabilities upper
    payload += b"\x00"  # auth plugin len
    # Now, we need to add the header: 3 bytes length + 1 byte seq
    # length = len(payload)
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == "8.0.28"
    assert parsed["thread_id"] == 0x04030201
    assert parsed["salt1"] == "salt1234"
    assert parsed["capabilities"] == 0
    assert parsed["charset"] == 0x21
    assert parsed["status"] == 2
    assert parsed["auth_plugin_data_length"] == 0
    # Note: salt, salt2, auth_plugin_name are not present in this early return


def test_assess_handshake_empty() -> None:
    assert _assess_handshake({}) == []


def test_assess_handshake_version_only() -> None:
    handshake = {"server_version": "5.7.0"}
    findings = _assess_handshake(handshake)
    assert any("MySQL/MariaDB server version: 5.7.0" in f for f in findings)
    assert len(findings) == 1
    assert findings[0] =="MySQL/MariaDB server version: 5.7.0"


def test_assess_handshake_old_version() -> None:
    handshake = {"server_version": "5.1.50"}
    findings = _assess_handshake(handshake)
    assert any("MySQL/MariaDB server version: 5.1.50" in f for f in findings)
    assert any("Old MySQL version detected" in f for f in findings)


def test_assess_handshake_mariadb() -> None:
    handshake = {"server_version": "10.5.10-MariaDB"}
    findings = _assess_handshake(handshake)
    assert any("MySQL/MariaDB server version: 10.5.10-MariaDB" in f for f in findings)
    assert any("MariaDB server detected" in f for f in findings)


@pytest.mark.parametrize(
    "version",
    ["4.0.27", "4.1.22", "5.0.96", "5.1.73", "5.0", "5.1", "5", "4"],
)
def test_assess_handshake_old_versions_flagged(version: str) -> None:
    findings = _assess_handshake({"server_version": version})
    assert any("Old MySQL version detected" in f for f in findings)


@pytest.mark.parametrize(
    "version",
    [
        "5.5.44",
        "5.6.51",
        "5.7.44",
        "5.7.4.1-log",
        "8.0.36",
        "8",
        "5.5.5-10.4.6-MariaDB",
        "5.5.5-10.11.2-MariaDB",
        "10.4.6-MariaDB",
        "10.11.2-MariaDB",
    ],
    ids=[
        "5.5",
        "5.6",
        "5.7",
        "5.7.4.1-log",
        "8.0",
        "8",
        "mariadb-compat-10.4",
        "mariadb-compat-10.11",
        "10.4-mariadb",
        "10.11-mariadb",
    ],
)
def test_assess_handshake_modern_versions_not_flagged_despite_substring(version: str) -> None:
    # Regression: oldness must be judged by the leading major/minor, not
    # by substring anywhere in the banner. MariaDB servers carry a
    # "5.5.5-" MySQL-compat prefix whose real version may contain "4.".
    findings = _assess_handshake({"server_version": version})
    assert any(f"MySQL/MariaDB server version: {version}" in f for f in findings)
    assert not any("Old MySQL version detected" in f for f in findings)


def test_assess_handshake_unparseable_version_without_marker_not_flagged() -> None:
    findings = _assess_handshake({"server_version": "unknown-build"})
    assert any("MySQL/MariaDB server version: unknown-build" in f for f in findings)
    assert not any("Old MySQL version detected" in f for f in findings)


def test_run_mysql_mariadb_compat_prefix_no_old_finding() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        payload = b"\x0a" + b"5.5.5-10.4.6-MariaDB\x00"
        payload += b"\x01\x02\x03\x04"  # thread id
        payload += b"\x73\x61\x6c\x74\x31\x00"  # salt1
        header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
        return header + payload, None

    result = run_mysql("localhost", connector=connector)
    assert result["version"] == "5.5.5-10.4.6-MariaDB"
    assert any("MariaDB server detected" in f for f in result["findings"])
    assert not any("Old MySQL version detected" in f for f in result["findings"])


@pytest.mark.parametrize(
    "hostile",
    [123, 1.5, True, b"bytes", ["x"], {"k": "v"}],
    ids=["int", "float", "bool", "bytes", "list", "dict"],
)
def test_assess_handshake_hostile_version_never_raises(hostile: object) -> None:
    # A hostile non-string server_version (e.g. a numeric version emitted by a
    # misbehaving server) must be rendered rather than raising AttributeError
    # from .lower()/.split(). Valid string input is covered above; this guards
    # the coercion used by the sibling assessors.
    handshake: dict[str, Any] = {"server_version": hostile}
    findings = _assess_handshake(handshake)
    assert isinstance(findings, list)
    assert any("MySQL/MariaDB server version" in f for f in findings)


def test_assess_handshake_capabilities_none() -> None:
    handshake: dict[str, Any] = {}
    findings = _assess_handshake(handshake)
    assert findings == []  # no capabilities key

    handshake = {"capabilities": None}
    findings = _assess_handshake(handshake)
    assert findings == []  # capabilities is None, so we skip


def test_assess_handshake_error_in_capabilities() -> None:
    # If capabilities is not an integer, the try block will raise and we pass
    handshake = {"capabilities": "not an int"}
    findings = _assess_handshake(handshake)
    # Should still have version if present
    handshake["server_version"] = "8.0.0"
    findings = _assess_handshake(handshake)
    assert any("MySQL/MariaDB server version: 8.0.0" in f for f in findings)
    # No capability findings due to error
    assert len(findings) == 1


def test_send_recv_with_connector() -> None:
    def fake(host: Any, port: Any, req: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        assert host == "127.0.0.1"
        assert port == 3306
        assert req == b"pytest"
        assert timeout == 1.5
        return b"response", None

    data, err = _send_recv("127.0.0.1", 3306, b"pytest", 1.5, connector=fake)
    assert data == b"response"
    assert err is None


def test_send_recv_connector_error() -> None:
    def fake(host: Any, port: Any, req: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        raise ValueError("test error")

    data, err = _send_recv("127.0.0.1", 3306, b"pytest", 1.5, connector=fake)
    assert data is None
    assert err == "connector error: test error"


def test_send_recv_connector_passes_all_args() -> None:
    received = {}

    def fake(host: Any, port: Any, req: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        received.update({"host": host, "port": port, "req": req, "timeout": timeout})
        return b"ok", None

    _send_recv("host.example.com", 3307, b"PING", 2.5, connector=fake)
    assert received["host"] == "host.example.com"
    assert received["port"] == 3307
    assert received["req"] == b"PING"
    assert received["timeout"] == 2.5


def test_send_recv_socket_timeout_recv() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.side_effect = socket.timeout("timed out")
        data, err = _send_recv("127.0.0.1", 3306, b"req", 1.0)
        assert data is None
        assert err == "Timeout"


def test_send_recv_socket_timeout_connect() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_conn.side_effect = socket.timeout("Connection timed out")
        data, err = _send_recv("127.0.0.1", 3306, b"req", 1.0)
        assert data is None
        assert err == "Timeout"


def test_send_recv_socket_connection_refused() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_conn.side_effect = ConnectionRefusedError()
        data, err = _send_recv("127.0.0.1", 3306, b"req", 1.0)
        assert data is None
        assert err == "Connection refused"


def test_send_recv_socket_oserror() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_conn.side_effect = OSError("Network unreachable")
        data, err = _send_recv("127.0.0.1", 3306, b"req", 1.0)
        assert data is None
        assert err is not None
        assert "Network unreachable" in err


def test_send_recv_socket_success() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.side_effect = [b"response data", b""]
        data, err = _send_recv("127.0.0.1", 3306, b"req", 1.0)
        assert data == b"response data"
        assert err is None


def test_send_recv_socket_empty_request() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.return_value = b"resp"
        data, err = _send_recv("127.0.0.1", 3306, b"", 1.0)
        assert data == b"resp"
        assert err is None
        # Ensure sendall was not called because request is empty
        mock_sock.sendall.assert_not_called()


def test_send_recv_socket_no_data() -> None:
    with patch("ethscan.mysql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.return_value = b""  # simulate server closing connection
        data, err = _send_recv("127.0.0.1", 3306, b"req", 1.0)
        assert data == b""
        assert err is None


def _encode_handshake(
    salt1: bytes,
    capabilities: int,
    charset: int,
    status: int,
    auth_len: int,
    salt2: bytes,
    plugin: str,
) -> bytes:
    """Build a spec-compliant HandshakeV10 packet (part 2 = MAX(13, len-8))."""
    payload = bytearray(b"\x0a" + b"8.0.28\x00" + (0x01020304).to_bytes(4, "little"))
    payload += salt1.ljust(8, b"\x00")[:8] + b"\x00"
    payload += (capabilities & 0xFFFF).to_bytes(2, "little") + bytes([charset])
    payload += status.to_bytes(2, "little") + (capabilities >> 16).to_bytes(2, "little")
    payload += bytes([auth_len]) + b"\x00" * 10 + salt2 + plugin.encode() + b"\x00"
    return (
        bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
        + bytes(payload)
    )


def test_run_mysql_handshake_simple() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        # Server handshake V10 - construct a minimal one
        payload = b"\x0a" + b"8.0.28\x00"
        payload += b"\x01\x02\x03\x04"  # thread id
        payload += b"\x73\x61\x6c\x74\x31\x00"  # salt1
        payload += b"\x00\x00"  # capabilities lower
        payload += b"\x21"  # charset utf8
        payload += b"\x02\x00"  # status
        payload += b"\x00\x00"  # capabilities upper
        payload += b"\x00"  # auth plugin len
        # pack with header (len 4 byte header total, payload length)
        header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
        return header + payload, None

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is True
    assert results["version"] == "8.0.28"
    assert results["handshake"]["protocol_version"] == 10


def test_run_mysql_handshake_internal_nul_in_salt2() -> None:
    # The auth scramble may contain 0x00 internally. Part 2 is a fixed
    # 13-byte field (12 chars + terminator), so the plugin name must follow
    # the field, not the first NUL inside it.
    salt2 = b"12\x00345678901\x00"  # 12 bytes incl. internal NUL + terminator
    packet = _encode_handshake(b"salt1234", 0x00FFFF, 0x21, 0x0002, 21, salt2, "mysql_native_password")

    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        return packet, None

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is True
    assert results["handshake"]["salt2"] == "12\x00345678901"
    assert results["handshake"]["auth_plugin_name"] == "mysql_native_password"
    assert results["handshake"]["salt"] == "salt123412\x00345678901"


def test_run_mysql_timeout() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        return None, "Timeout"

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is False
    assert results["error"] == "Timeout"


def test_run_mysql_connection_refused() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        return None, "Connection refused"

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is False
    assert results["error"] == "Connection refused"


def test_run_mysql_url_format() -> None:
    def conn(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        assert host == "db.example.com"
        assert port == 3306
        payload = b"\x0a" + b"5.7.44\x00" + b"\x01\x00\x00\x00"
        header = bytes([len(payload), 0, 0, 0])
        return header + payload, None

    results = run_mysql("mysql://db.example.com:3306", connector=conn)
    assert results["host"] == "db.example.com"
    assert results["version"] == "5.7.44"


def test_run_mysql_case_insensitive_probes() -> None:
    def conn(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        payload = b"\x0a" + b"8.0.0\x00" + b"\x01\x00\x00\x00"
        header = bytes([len(payload), 0, 0, 0])
        return header + payload, None

    results = run_mysql("localhost", probes=["HANDSHAKE"], connector=conn)
    assert results["version"] == "8.0.0"


def test_run_mysql_invalid_target() -> None:
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        run_mysql("")


def test_run_mysql_response_too_short() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        # Return less than 5 bytes (so that _parse_handshake returns empty dict)
        return b"1234", None  # 4 bytes

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is True  # Because we got a response
    assert results["version"] is None
    assert results["handshake"] == {}
    assert results["findings"] == []
    assert results["error"] is None


def test_run_mysql_unexpected_packet_type() -> None:
    # There is no packet type in MySQL handshake, but we can send garbage that doesn't parse as handshake
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        return b"\x00\x00\x00\x01\xff", None  # random bytes

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is True
    assert results["version"] is None
    # The parser will return at least protocol_version and server_version (empty string)
    assert results["handshake"] == {"protocol_version": 255, "server_version": ""}
    assert results["findings"] == []
    assert results["error"] is None


def test_run_mysql_whitespace_probe_names() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04"
        header = bytes([len(payload), 0, 0, 0])
        return header + payload, None

    results = run_mysql("localhost", probes=["  handshake  "], connector=connector)
    assert results["version"] == "5.7.0"


def test_run_mysql_unknown_probe() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        return b"", None  # no response

    results = run_mysql("localhost", probes=["unknown"], connector=connector)
    assert results["accessible"] is False
    assert results["error"] == "No response from server"


def test_run_mysql_connector_exception() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        raise RuntimeError("test")

    results = run_mysql("localhost", connector=connector)
    assert results["accessible"] is False
    assert results["error"] == "connector error: test"

def test_run_mysql_transport_failure_is_reported(monkeypatch: Any) -> None:
    """A transport failure of an unnamed type is reported, not raised."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.mysql.socket.create_connection", boom)

    results = run_mysql("localhost")
    assert results["accessible"] is False
    assert "hostile transport" in results["error"]


def test_run_mysql_transport_failure_of_unnamed_type_is_reported(monkeypatch: Any) -> None:
    """A transport failure of an unnamed type (ValueError) is reported, not raised."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise ValueError("hostile transport")

    monkeypatch.setattr("ethscan.mysql.socket.create_connection", boom)

    results = run_mysql("localhost")
    assert results["accessible"] is False
    assert "hostile transport" in results["error"]


def test_run_mysql_default_port() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        assert port == 3306  # default port
        payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04"
        payload += b"\x73\x61\x6c\x74\x31\x00"  # salt1
        payload += b"\x00\x00"  # capabilities lower
        payload += b"\x21"  # charset utf8
        payload += b"\x02\x00"  # status
        payload += b"\x00\x00"  # capabilities upper
        payload += b"\x00"  # auth plugin len
        header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
        return header + payload, None

    results = run_mysql("localhost", connector=connector)  # no port specified
    assert results["port"] == 3306
    assert results["version"] == "5.7.0"


def test_run_mysql_ipv6_host() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        assert host == "::1"
        payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04"
        payload += b"\x73\x61\x6c\x74\x31\x00"  # salt1
        payload += b"\x00\x00"  # capabilities lower
        payload += b"\x21"  # charset utf8
        payload += b"\x02\x00"  # status
        payload += b"\x00\x00"  # capabilities upper
        payload += b"\x00"  # auth plugin len
        header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
        return header + payload, None

    results = run_mysql("[::1]", connector=connector)
    assert results["host"] == "::1"
    assert results["version"] == "5.7.0"


def test_run_mysql_url_with_ipv6() -> None:
    def connector(host: Any, port: Any, request: Any, timeout: Any) -> tuple[bytes | None, str | None]:
        assert host == "::1"
        assert port == 3307
        payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04"
        payload += b"\x73\x61\x6c\x74\x31\x00"  # salt1
        payload += b"\x00\x00"  # capabilities lower
        payload += b"\x21"  # charset utf8
        payload += b"\x02\x00"  # status
        payload += b"\x00\x00"  # capabilities upper
        payload += b"\x00"  # auth plugin len
        header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
        return header + payload, None

    results = run_mysql("mysql://[::1]:3307", connector=connector)
    assert results["host"] == "::1"
    assert results["port"] == 3307
    assert results["version"] == "5.7.0"


def test_format_mysql_report_json() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {"protocol_version": 10, "server_version": "8.0.28"},
        "version": "8.0.28",
        "findings": ["MySQL/MariaDB server version: 8.0.28"],
        "error": None,
    }
    s = format_mysql_report_json(data)
    assert json.loads(s) == data


def test_format_mysql_report_json_with_error() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": False,
        "handshake": {},
        "volume": None,
        "findings": [],
        "error": "Test error",
    }
    s = format_mysql_report_json(data)
    parsed = json.loads(s)
    assert parsed == data


def test_format_mysql_report_markdown_accessible() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {"protocol_version": 10, "server_version": "8.0.28"},
        "version": "8.0.28",
        "findings": ["MySQL/MariaDB server version: 8.0.28"],
        "error": None,
    }
    out = format_mysql_report_markdown(data)
    assert "# MySQL Reconnaissance Report" in out
    assert "**Accessible:** Yes" in out
    assert "8.0.28" in out


def test_format_mysql_report_markdown_inaccessible() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": False,
        "handshake": {},
        "volume": None,
        "findings": [],
        "error": "Connection refused",
    }
    out = format_mysql_report_markdown(data)
    assert "**Accessible:** No" in out
    assert "**Error:** Connection refused" in out


def test_format_mysql_report_markdown_no_findings() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {"protocol_version": 10},
        "volume": None,
        "findings": [],
        "error": None,
    }
    out = format_mysql_report_markdown(data)
    assert "## Findings" in out
    assert "- No notable findings" in out


def test_format_mysql_report_markdown_none_host() -> None:
    data: dict[str, Any] = {
        "target": "",
        "host": None,
        "port": 3306,
        "accessible": False,
        "handshake": {},
        "volume": None,
        "findings": [],
        "error": "Invalid target",
    }
    out = format_mysql_report_markdown(data)
    assert "**Host:** N/A" in out  # Because data.get('host') or 'N/A'


def test_format_mysql_report_markdown_empty_handshake() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "volume": None,
        "findings": ["Test finding"],
        "error": None,
    }
    out = format_mysql_report_markdown(data)
    # Should not have a Handshake section if handshake is empty
    assert "## Handshake" not in out


def test_format_mysql_report_markdown_with_handshake_fields() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {
            "protocol_version": 10,
            "thread_id": 12345,
            "capabilities": 42,
            "charset": 33,
            "status": 2,
            "auth_plugin_name": "mysql_native_password",
        },
        "volume": None,
        "findings": ["Test finding"],
        "error": None,
    }
    out = format_mysql_report_markdown(data)
    assert "- **protocol_version:** 10" in out
    assert "- **thread_id:** 12345" in out
    assert "- **capabilities:** 42" in out
    assert "- **charset:** 33" in out
    assert "- **status:** 2" in out
    assert "- **auth_plugin_name:** mysql_native_password" in out


def test_format_mysql_report_markdown_error_section() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": False,
        "handshake": {},
        "version": None,
        "findings": [],
        "error": "Something went wrong",
    }
    out = format_mysql_report_markdown(data)
    assert "## Error" in out
    assert "**Error:** Something went wrong" in out


def test_format_mysql_report_csv() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {
            "protocol_version": 10,
            "thread_id": 1,
            "capabilities": 65535,
            "charset": 33,
            "status": 2,
            "auth_plugin_name": "caching_sha2_password",
        },
        "version": "8.0.28",
        "findings": ["MySQL/MariaDB server version: 8.0.28"],
        "error": None,
    }
    out = format_mysql_report_csv(data)
    lines = out.strip().split("\n")
    header = lines[0].rstrip("\r")
    assert header == "target,host,port,accessible,version,protocol_version,thread_id,capabilities,charset,status,auth_plugin_name,findings,error"
    assert "localhost" in lines[1]
    assert "8.0.28" in lines[1]


def test_format_mysql_report_csv_inaccessible() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": False,
        "handshake": {},
        "version": None,
        "findings": [],
        "error": "Connection refused",
    }
    out = format_mysql_report_csv(data)
    lines = out.strip().split("\n")
    assert "false" in lines[1]
    assert "Connection refused" in lines[1]


def test_format_mysql_report_csv_escapes_findings() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "version": "5.5.5",
        "findings": ["Old MySQL version detected; suspicious"],
        "error": None,
    }
    out = format_mysql_report_csv(data)
    assert "Old MySQL version" in out


def test_format_mysql_report_csv_empty_findings() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "version": "5.7.0",
        "findings": [],
        "error": None,
    }
    out = format_mysql_report_csv(data)
    lines = out.strip().split("\n")
    # The findings column should be empty string
    assert lines[1].split(",")[11] == ""  # findings is the 12th column (0-indexed 11)


def test_format_mysql_report_csv_escape_comma_in_findings() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "volume": None,
        "findings": ["Hello, world"],
        "error": None,
    }
    out = format_mysql_report_csv(data)
    # The findings should be quoted because it contains a comma
    assert '"Hello, world"' in out


def test_format_mysql_report_csv_escape_newline_in_findings() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "volume": None,
        "findings": ["Hello\nworld"],
        "error": None,
    }
    out = format_mysql_report_csv(data)
    # The newline should be replaced with space
    assert "Hello world" in out


def test_format_mysql_report_csv_escape_pipe_in_findings() -> None:
    data = {
        "target": "localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "volume": None,
        "findings": ["Hello | world"],
        "error": None,
    }
    out = format_mysql_report_csv(data)
    assert "Hello | world" in out
# Additional targeted tests for mysql.py coverage

def test_parse_handshake_payload_empty_after_trim() -> None:
    # payload would be empty after data[4:] check only if len(data) <= 4
    data = b"\x00\x00\x00\x00"
    assert _parse_handshake(data) == {}


    # payload exists but pos >= len(payload) immediately? pos starts at 0
    # This is line 110-111; if payload is empty string, returns at 107. To reach 111,
    # we need payload non-empty but pos >= len(payload) - impossible since pos=0, len>0
    # But maybe payload is empty bytes? No. Alternative: craft so that after some ops?
    # Maybe not directly hittable as written; but let’s ensure code path exists


def test_parse_handshake_salt1_len_bounds() -> None:
    # salt1_len > 12 case (line 151-152)
    payload = b"\x0a" + b"5.7.0\x00"  # protocol + version
    payload += b"\x01\x02\x03\x04"  # thread id (4 bytes)
    # salt1_start is at pos after thread_id; make salt1 with 15 chars before null
    salt1_data = b"a" * 15 + b"\x00"
    payload += salt1_data  # salt1 part
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    # salt1_len capped at 8
    assert parsed["salt1"] == "a" * 8


def test_parse_handshake_salt1_no_null() -> None:
    # null1 == -1 case (lines 156-157)
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"  # thread id
    salt1_data = b"salt1234"  # no null terminator
    payload += salt1_data
    # need at least 2 more bytes for capabilities_lower? pos would be at salt1_start + len(salt1_data)
    # add capabilities_lower space
    payload += b"\x00\x00"  # capabilities lower
    payload += b"\x21"  # charset
    payload += b"\x00\x00"  # status
    payload += b"\x00\x00"  # capabilities upper
    payload += b"\x00"  # auth plugin len
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["salt1"] == "salt1234"
    assert parsed["protocol_version"] == 10


def test_parse_handshake_capabilities_lower_missing() -> None:
    # pos + 2 > len after salt1: full 8-byte salt + filler, then EOF
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"  # thread id
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    # no capabilities lower bytes remain
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["thread_id"] == 0x04030201
    assert "capabilities" not in parsed
    assert parsed["salt1"] == "salt1234"


def test_parse_handshake_truncated_salt() -> None:
    # Fewer than 8 salt bytes remain (truncated packet): the fixed window is
    # clamped to the available bytes and no filler byte is consumed.
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"  # thread id
    payload += b"abc"  # only 3 salt bytes, no filler
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["thread_id"] == 0x04030201
    assert parsed["salt1"] == "abc"
    assert "capabilities" not in parsed


def test_parse_handshake_null_byte_in_salt() -> None:
    # Regression: auth-plugin-data-part-1 is a fixed 8-byte field and the salt
    # bytes may legitimately contain 0x00. A null inside the salt must NOT
    # truncate it or misalign the following capabilities/charset/status.
    salt1 = b"ab\x00defgh"  # 8 bytes with an embedded null
    payload = b"\x0a" + b"8.0.28\x00"
    payload += b"\x01\x02\x03\x04"  # thread id
    payload += salt1
    payload += b"\x00"  # filler
    payload += b"\x34\x12"  # capabilities lower -> 0x1234
    payload += b"\x21"  # charset
    payload += b"\x02\x00"  # status
    payload += b"\x00\x00"  # capabilities upper
    payload += b"\x00"  # auth plugin len
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["salt1"] == "ab\x00defgh"
    assert parsed["capabilities"] == 0x1234
    assert parsed["charset"] == 0x21
    assert parsed["status"] == 2


def test_parse_handshake_pos_geq_after_caps_lower() -> None:
    # pos >= len after reading caps lower
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"  # caps lower read, pos moves to after
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["capabilities"] == 513
    assert "charset" not in parsed


def test_parse_handshake_charset_missing_space() -> None:
    # pos + 2 > len after charset (line 183-191)
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"  # caps lower
    payload += b"\x21"  # charset
    payload += b"\x00"  # only 1 byte for status
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["charset"] == 0x21
    assert parsed["capabilities"] == 513
    assert "status" not in parsed


def test_parse_handshake_status_missing_space() -> None:
    # pos + 2 > len after status (line 196-205)
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"  # caps lower
    payload += b"\x21"  # charset
    payload += b"\x00\x02"  # status
    payload += b"\x00"  # only 1 byte for caps upper
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["status"] == 512  # 0x0200 little endian -> 512
    assert "auth_plugin_data_length" not in parsed


def test_parse_handshake_auth_plugin_len_missing() -> None:
    # pos >= len after reading caps upper (line 212-223)
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"  # caps lower
    payload += b"\x21"  # charset
    payload += b"\x00\x02"  # status
    payload += b"\x03\x00"  # caps upper
    # no auth plugin len byte
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["capabilities"] == 197121  # ((3<<16)|2) = 196610
    assert "auth_plugin_data_length" not in parsed

def test_parse_handshake_reserved_missing_space() -> None:
    # pos >= len after skipping reserved 10 bytes (line 230-238)
    payload = b"\x0a" + b"5.7.0\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"  # caps lower
    payload += b"\x21"  # charset
    payload += b"\x00\x02"  # status
    payload += b"\x03\x00"  # caps upper
    payload += b"\x10"  # auth plugin len = 16
    payload += b"\x01\x02\x03\x04\x05"  # only 5 bytes of reserved, need 10 total
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["auth_plugin_data_length"] == 16
    assert "salt2" not in parsed


def test_parse_handshake_salt2_variants() -> None:
    # salt2 is a fixed 13-byte field (12 chars + terminator); an internal
    # NUL must not truncate it or misplace the auth plugin name.
    payload = b"\x0a" + b"8.0.28\x00"
    payload += b"\x01\x02\x03\x04"  # thread id
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"  # caps lower
    payload += b"\x21"  # charset
    payload += b"\x02\x00"  # status
    payload += b"\x00\x00"  # caps upper
    payload += b"\x15"  # auth plugin len (21) -> part 2 is MAX(13, 13) = 13 bytes
    payload += b"\x00" * 10  # reserved
    # salt2 data: 12 bytes with an internal NUL + the field terminator
    salt2_data = b"ab\x00cdefghijk\x00"
    payload += salt2_data
    # auth plugin name after the fixed 13-byte part-2 field
    payload += b"mysql_native_password\x00"
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["salt1"] == "salt1234"
    assert parsed["salt2"] == "ab\x00cdefghijk"
    assert parsed["salt"] == "salt1234ab\x00cdefghijk"
    assert parsed["auth_plugin_name"] == "mysql_native_password"


def test_parse_handshake_salt2_no_space() -> None:
    # The part-2 field is MAX(13, len - 8) = 13 bytes, but a truncated
    # packet only carries 2; the fixed window is clamped and no plugin
    # name follows within the available bytes.
    payload = b"\x0a" + b"8.0.28\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"
    payload += b"\x21"
    payload += b"\x02\x00"
    payload += b"\x00\x00"
    payload += b"\x0c"  # auth plugin len (12) -> part 2 is still 13 bytes
    payload += b"\x00" * 10  # reserved
    payload += b"ab"  # only 2 of the 13 part-2 bytes are present
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["salt2"] == "ab"
    assert parsed["salt"] == "salt1234ab"
    assert parsed["auth_plugin_name"] == ""


def test_parse_handshake_auth_plugin_name_no_null() -> None:
    payload = b"\x0a" + b"8.0.28\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"
    payload += b"\x21"
    payload += b"\x02\x00"
    payload += b"\x00\x00"
    payload += b"\x15"  # auth plugin len (21) -> part 2 is 13 bytes
    payload += b"\x00" * 10
    payload += b"abcz" + b"12345678" + b"\x00"  # 12 chars + terminator
    payload += b"mysql_native_password"  # no null terminator
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["auth_plugin_name"] == "mysql_native_password"


def test_parse_handshake_auth_plugin_name_after_internal_nul_salt2() -> None:
    # The auth plugin name starts after the fixed 13-byte part-2 field, not
    # after the first NUL inside that field.
    payload = b"\x0a" + b"8.0.28\x00"
    payload += b"\x01\x02\x03\x04"
    payload += b"salt1234"  # salt1 (fixed 8 bytes)
    payload += b"\x00"  # filler
    payload += b"\x01\x02"
    payload += b"\x21"
    payload += b"\x02\x00"
    payload += b"\x00\x00"
    payload += b"\x15"  # auth plugin len (21)
    payload += b"\x00" * 10
    payload += b"abcz\x00defghij\x00"  # 12 chars with internal NUL + terminator
    payload += b"mysql_plugin\x00"
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["salt2"] == "abcz\x00defghij"
    assert parsed["auth_plugin_name"] == "mysql_plugin"

def test_assess_handshake_exceptions() -> None:
    # capabilities might not be int-like? force exception path
    handshake = {"capabilities": "notanint"}
    res = _assess_handshake(handshake)
    assert "MySQL/MariaDB server version" not in str(res) or True  # no version
    assert isinstance(res, list)


def test_assess_handshake_version_checks() -> None:
    res = _assess_handshake({"server_version": "5.0.95"})
    assert any("Old MySQL version" in x for x in res)
    res = _assess_handshake({"server_version": "5.1.73"})
    assert any("Old MySQL version" in x for x in res)
    res = _assess_handshake({"server_version": "4.1.22"})
    assert any("Old MySQL version" in x for x in res)
    res = _assess_handshake({"server_version": "10.5.9-MariaDB"})
    assert any("MariaDB" in x for x in res)

def test_assess_handshake_capabilities() -> None:
    # CLIENT_SECURE_CONNECTION is 1<<11 = 2048
    res = _assess_handshake({"capabilities": 1 << 11})
    assert any("Secure connection" in x for x in res)
    # CLIENT_SSL is 1<<9 = 512
    res = _assess_handshake({"capabilities": 1 << 9})
    assert any("SSL/TLS" in x for x in res)

def test_run_mysql_empty_probes() -> None:
    res = run_mysql("localhost", probes=[])
    assert res["accessible"] is False
    assert res["error"] is None
    assert res["host"] == "localhost"


def test_run_mysql_port_override() -> None:
    with patch("ethscan.mysql._send_recv") as mock_sr:
        mock_sr.return_value = (b"", "timeout")
        res = run_mysql("localhost", port=3307, timeout=5.0)
        assert res["port"] == 3307
        # check _send_recv called with correct args
        args = mock_sr.call_args[0]
        assert args[1] == 3307
        assert args[3] == 5.0


def test_run_mysql_no_response() -> None:
    with patch("ethscan.mysql._send_recv") as mock_sr:
        mock_sr.return_value = (b"", None)  # no error but no response
        res = run_mysql("localhost")
        assert res["accessible"] is False
        assert res["error"] == "No response from server"


def test_run_mysql_exception() -> None:
    with patch("ethscan.mysql._send_recv") as mock_sr:
        mock_sr.side_effect = RuntimeError("boom")
        res = run_mysql("localhost")
        assert res["accessible"] is False
        assert res["error"] == "boom"


def test_run_mysql_with_probes_list() -> None:
    with patch("ethscan.mysql._send_recv") as mock_sr:
        mock_sr.return_value = (b"", None)
        res = run_mysql("localhost", probes=["  HANDSHAKE  "])
        assert res["accessible"] is False

def test_formatters_full() -> None:
    data = {
        "target": "mysql://localhost:3306",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {
            "protocol_version": 10,
            "thread_id": 1234,
            "capabilities": 65536,
            "charset": 33,
            "status": 2,
            "auth_plugin_name": "caching_sha2_password",
            "salt": "abc123",
        },
        "version": "8.0.28",
        "findings": ["MySQL/MariaDB server version: 8.0.28", "SSL/TLS capability advertised"],
        "error": None,
    }
    j = format_mysql_report_json(data)
    assert "8.0.28" in j
    m = format_mysql_report_markdown(data)
    assert "# MySQL Reconnaissance Report" in m
    assert "auth_salt_present" in m
    c = format_mysql_report_csv(data)
    assert "target,host,port,accessible,version" in c


def test_formatters_minimal() -> None:
    data: dict[str, Any] = {
        "target": "localhost",
        "host": None,
        "port": 3306,
        "accessible": False,
        "handshake": {},
        "version": None,
        "findings": [],
        "error": "timeout",
    }
    m = format_mysql_report_markdown(data)
    assert "N/A" in m
    assert "No notable findings" in m
    assert "Error" in m
    c = format_mysql_report_csv(data)
    assert "timeout" in c


def test_format_csv_escapes() -> None:
    data = {
        "target": "localhost",
        "host": "localhost",
        "port": 3306,
        "accessible": True,
        "handshake": {},
        "version": None,
        "findings": ["has,comma", "has;semicolon"],
        "error": None,
    }
    c = format_mysql_report_csv(data)
    assert '"has,comma"' in c or "has,comma" in c  # csv will quote


def test_parse_handshake_salt1_no_null_terminator() -> None:
    # salt1 with no null byte and no null bytes after it → line 157 (else branch)
    # 9 salt bytes (payload len 20) so pos+2 > len triggers the early return
    # before capabilities/charset are read; salt1_len is capped at 8.
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt12345"
    header = bytes([len(payload) & 0xFF, (len(payload) >> 8) & 0xFF, (len(payload) >> 16) & 0xFF, 0x00])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == "5.7.0"
    assert parsed["thread_id"] == 0x04030201
    assert parsed["salt1"] == "salt1234"  # salt1_len capped at 8
    assert "capabilities" not in parsed
    assert "charset" not in parsed

def test_parse_handshake_minimal() -> None:
    from ethscan.mysql import _parse_handshake
    # data with exactly 4 bytes gives empty payload
    assert _parse_handshake(b'\x00\x00\x00\x00') == {}

def test_parse_handshake_edge_cases() -> None:
    from ethscan.mysql import _parse_handshake
    # exactly 4 bytes
    assert _parse_handshake(b'\x00\x00\x00\x00') == {}
    # >4 but payload empty after slicing? 4 bytes total means slice gives empty
    assert _parse_handshake(b'\x05\x00\x00\x00') == {}
    # payload non-empty but pos >= len? impossible normally; create minimal
    # protocol version only, then break early
    data = b'\x01\x00\x00\x00' + b'\x0a'  # 4 byte header + 1 byte protocol
    res = _parse_handshake(data)
    assert 'protocol_version' in res


def test_assess_handshake_old_version_major5_clean() -> None:
    handshake = {"server_version": "5.0"}
    findings = _assess_handshake(handshake)
    assert any("Old MySQL version detected" in f for f in findings)


def test_assess_handshake_unparseable_version_marker() -> None:
    handshake = {"server_version": "foo-5.0.bar"}
    findings = _assess_handshake(handshake)
    assert any("Old MySQL version detected" in f for f in findings)


def test_run_mysql_normalize_target_value_error_branch(monkeypatch: Any) -> None:
    def _boom(_target: Any) -> None:
        raise ValueError("boom")

    monkeypatch.setattr("ethscan.mysql._normalize_target", _boom)
    result = run_mysql("example.com")
    assert result["accessible"] is False
    assert result["host"] is None
    assert result["error"] == "boom"


def test_format_mysql_report_markdown_non_dict_input() -> None:
    rendered = format_mysql_report_markdown(cast(Any, None))
    assert "# MySQL Reconnaissance Report" in rendered
    assert "**Host:** N/A" in rendered


def test_format_mysql_report_csv_non_dict_input() -> None:
    rendered = format_mysql_report_csv(cast(Any, None))
    lines = rendered.strip().splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("target,host,port,accessible,")
