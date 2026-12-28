"""Tests for the ethscan mssql module."""

import csv
import io
import json
import socket
import struct
from typing import Any, Callable, cast
from unittest.mock import MagicMock, patch

import pytest

from ethscan.target import TargetSpecError
from ethscan.mssql import (
    _OPTION_ENCRYPTION,
    _OPTION_INSTINST,
    _OPTION_THREADID,
    _OPTION_VERSION,
    _TDS_PRELOGIN,
    DEFAULT_PORT,
    _assess_prelogin,
    _build_prelogin_request,
    _normalize_target,
    _parse_prelogin_response,
    _send_recv,
    format_mssql_report_csv,
    format_mssql_report_json,
    format_mssql_report_markdown,
    run_mssql,
)


def _tds_prelogin_resp(options_payload: bytes) -> bytes:
    """Build a TDS PRELOGIN response message.

    Args:
        options_payload: The PRELOGIN options payload (type-length-value tuples).

    Returns:
        A complete TDS message with header and options payload.
    """
    # TDS header: type, flags, length, channel ID, packet number, window
    msg_type = 0x12  # PRELOGIN
    flags = 0x01  # first packet
    channel_id = 0x0000
    packet_num = 0x01
    window = 0x0000
    header_length = 9
    msg_len = header_length + len(options_payload)
    header = struct.pack(
        "!BBHHBH",
        msg_type,
        flags,
        msg_len,
        channel_id,
        packet_num,
        window,
    )
    return header + options_payload


def _add_option(opt_type: int, value: bytes) -> bytes:
    """Helper to build a single PRELOGIN option."""
    return struct.pack("!BB", opt_type, len(value)) + value


def test_normalize_target() -> None:
    """Test target normalization."""
    # Bare host
    assert _normalize_target("localhost") == ("localhost", DEFAULT_PORT)
    # Host with port
    assert _normalize_target("localhost:1434") == ("localhost", 1434)
    # IPv6
    assert _normalize_target("[::1]") == ("::1", DEFAULT_PORT)
    assert _normalize_target("[::1]:1434") == ("::1", 1434)
    # Bracketed host without closing bracket keeps literal host and default port.
    assert _normalize_target("[example.com") == ("[example.com", DEFAULT_PORT)
    # Non-digit port suffix in host:port form is rejected.
    with pytest.raises(TargetSpecError, match="Invalid port 'notaport'"):
        _normalize_target("host:notaport")
    # URL
    assert _normalize_target("mssql://example.com") == ("example.com", DEFAULT_PORT)
    assert _normalize_target("mssql://example.com:1434") == ("example.com", 1434)
    assert _normalize_target("ms-sql://example.com") == ("example.com", DEFAULT_PORT)
    # IPv6 URL (note: urlparse handles brackets)
    assert _normalize_target("mssql://[::1]:1434") == ("::1", 1434)
    # Invalid
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target("")


def test_normalize_target_rejects_empty_target() -> None:
    for target in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_target(target)


def test_build_prelogin_request() -> None:
    """Test building a PRELOGIN request."""
    req = _build_prelogin_request()
    # Check that we get bytes
    assert isinstance(req, bytes)
    # Check header: first byte should be 0x12 (PRELOGIN)
    assert req[0] == 0x12
    # We could parse further but for now just ensure it's not empty
    assert len(req) > 9  # header + at least some options


def test_parse_prelogin_response() -> None:
    """Test parsing a PRELOGIN response."""
    # Build a response with version, encryption, instance name, thread ID
    version_val = struct.pack("!I", 0x0A000000)  # major=10, minor=0, build=0? Actually 0x0A000000 -> major=10, minor=0, build=0?
    encryption_val = b"\x02"  # REQUIRED
    instance_val = b"MSSQLSERVER"
    threadid_val = struct.pack("!I", 54)  # SPID 54

    payload = (
        _add_option(_OPTION_VERSION, version_val) +
        _add_option(_OPTION_ENCRYPTION, encryption_val) +
        _add_option(_OPTION_INSTINST, instance_val) +
        _add_option(_OPTION_THREADID, threadid_val)
    )
    resp = _tds_prelogin_resp(payload)

    parsed = _parse_prelogin_response(resp)
    assert parsed["version"] == "10.0.0"  # major.minor.build
    assert parsed["encryption"] == "REQUIRED"
    assert parsed["instance_name"] == "MSSQLSERVER"
    assert parsed["thread_id"] == 54
    assert parsed["error"] is None

    # Test with truncated response
    parsed2 = _parse_prelogin_response(b"")
    assert parsed2["error"] is not None
    assert "too short" in parsed2["error"]

    # Test with wrong type
    wrong_type = struct.pack(
        "!BBHHBH",
        0x10,  # LOGIN7
        0x01,
        9 + len(payload),
        0x0000,
        0x01,
        0x0000,
    ) + payload
    parsed3 = _parse_prelogin_response(wrong_type)
    assert parsed3["error"] is not None
    assert "Expected PRELOGIN response" in parsed3["error"]


def test_assess_prelogin() -> None:
    """Test assessment function."""
    data = {
        "version": "16.0.0",
        "encryption": "REQUIRED",
        "instance_name": "MSSQLSERVER",
        "thread_id": 123,
        "error": None,
    }
    findings = _assess_prelogin(data)
    # Check that we have expected strings
    assert any("MSSQL server version: 16.0.0" in f for f in findings)
    assert any("Encryption: REQUIRED" in f for f in findings)
    assert any("Instance name: MSSQLSERVER" in f for f in findings)
    assert any("Thread ID (SPID): 123" in f for f in findings)
    # No error finding
    assert not any("Error:" in f for f in findings)

    # With error
    data2 = {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": "Connection failed",
    }
    findings2 = _assess_prelogin(data2)
    assert any("Error: Connection failed" in f for f in findings2)


def test_assess_prelogin_old_version() -> None:
    """Old MSSQL major versions are flagged as out of support."""
    data = {
        "version": "10.0.0",
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("MSSQL server version: 10.0.0" in f for f in findings)
    assert any("Old MSSQL server version detected" in f for f in findings)


def test_assess_prelogin_modern_version() -> None:
    """Modern MSSQL major versions are not flagged as old."""
    data = {
        "version": "16.0.0",
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("MSSQL server version: 16.0.0" in f for f in findings)
    assert not any("Old MSSQL server version detected" in f for f in findings)


def test_assess_prelogin_version_none() -> None:
    """A missing version produces no version finding."""
    data = {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert not any("MSSQL server version" in f for f in findings)
    assert not any("Old MSSQL" in f for f in findings)


def test_run_mssql() -> None:
    """Test the run_mssql function with a mock connector."""
    # Mock connector that returns a predefined response
    def mock_connector(
        host: str, port: int, request: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        # Build a response similar to test_parse_prelogin_response
        version_val = struct.pack("!I", 0x0A000000)
        encryption_val = b"\x01"  # ON
        instance_val = b"INSTANCE1"
        threadid_val = struct.pack("!I", 99)
        payload = (
            _add_option(_OPTION_VERSION, version_val) +
            _add_option(_OPTION_ENCRYPTION, encryption_val) +
            _add_option(_OPTION_INSTINST, instance_val) +
            _add_option(_OPTION_THREADID, threadid_val)
        )
        return _tds_prelogin_resp(payload), None

    result = run_mssql(
        target="example.com:1433",
        port=1433,
        timeout=1.0,
        probes=["prelogin"],
        connector=mock_connector,
    )
    assert result["accessible"] is True
    assert result["host"] == "example.com"
    assert result["port"] == 1433
    assert result["version"] == "10.0.0"
    assert result["prelogin"]["encryption"] == "ON"
    assert result["prelogin"]["instance_name"] == "INSTANCE1"
    assert result["prelogin"]["thread_id"] == 99
    assert any("MSSQL server version: 10.0.0" in f for f in result["findings"])
    assert any("Encryption: ON" in f for f in result["findings"])
    assert any("Instance name: INSTANCE1" in f for f in result["findings"])
    assert any("Thread ID (SPID): 99" in f for f in result["findings"])
    assert result["error"] is None

    # Test with connection refused
    def mock_connector_refused(
        host: str, port: int, request: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        return None, "Connection refused"

    result2 = run_mssql(
        target="example.com",
        connector=mock_connector_refused,
    )
    assert result2["accessible"] is False
    assert result2["error"] == "Connection refused"

    # Test with timeout
    def mock_connector_timeout(
        host: str, port: int, request: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        return None, "Timeout"

    result3 = run_mssql(
        target="example.com",
        connector=mock_connector_timeout,
    )
    assert result3["accessible"] is False
    assert result3["error"] == "Timeout"


def test_formatters() -> None:
    """Test the formatter functions."""
    data = {
        "target": "testhost:1433",
        "host": "testhost",
        "port": 1433,
        "accessible": True,
        "version": "16.0.0",
        "prelogin": {
            "version": "16.0.0",
            "encryption": "REQUIRED",
            "instance_name": "MSSQLSERVER",
            "thread_id": 42,
        },
        "findings": [
            "MSSQL server version: 16.0.0",
            "Encryption: REQUIRED",
            "Instance name: MSSQLSERVER",
            "Thread ID (SPID): 42",
        ],
        "error": None,
    }

    json_out = format_mssql_report_json(data)
    parsed = json.loads(json_out)
    assert parsed["target"] == "testhost:1433"
    assert parsed["host"] == "testhost"
    assert parsed["port"] == 1433
    assert parsed["accessible"] is True
    assert parsed["version"] == "16.0.0"

    md_out = format_mssql_report_markdown(data)
    assert "# MSSQL Reconnaissance Report" in md_out
    assert "**Target:** testhost:1433" in md_out
    assert "**Host:** testhost" in md_out
    assert "**Port:** 1433" in md_out
    assert "**Accessible:** Yes" in md_out
    assert "**Server Version:** 16.0.0" in md_out
    assert "## PRELOGIN Response" in md_out
    assert "- **version:** 16.0.0" in md_out
    assert "- **encryption:** REQUIRED" in md_out
    assert "- **instance_name:** MSSQLSERVER" in md_out
    assert "- **thread_id:** 42" in md_out
    assert "## Findings" in md_out
    assert "- MSSQL server version: 16.0.0" in md_out
    assert "- Encryption: REQUIRED" in md_out
    assert "- Instance name: MSSQLSERVER" in md_out
    assert "- Thread ID (SPID): 42" in md_out

    csv_out = format_mssql_report_csv(data)
    # Check that the CSV contains the expected fields
    assert "testhost:1433" in csv_out
    assert "testhost" in csv_out
    assert "1433" in csv_out
    assert "true" in csv_out  # accessible
    assert "16.0.0" in csv_out
    assert "REQUIRED" in csv_out
    assert "MSSQLSERVER" in csv_out
    assert "42" in csv_out
    assert "MSSQL server version: 16.0.0" in csv_out
    assert "Encryption: REQUIRED" in csv_out
    assert "Instance name: MSSQLSERVER" in csv_out
    assert "Thread ID (SPID): 42" in csv_out


# ---------------------------------------------------------------------------
# _send_recv tests
# ---------------------------------------------------------------------------


def test_send_recv_with_connector() -> None:
    def fake(
        host: str, port: int, req: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        return b"response", None

    data, err = _send_recv("h", 1433, b"req", 5.0, connector=fake)
    assert data == b"response"
    assert err is None


def test_send_recv_connector_error() -> None:
    def fake(
        host: str, port: int, req: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        raise ValueError("connector broken")

    data, err = _send_recv("h", 1433, b"req", 5.0, connector=fake)
    assert data is None
    assert err is not None
    assert "connector error" in err
    assert "connector broken" in err


def test_send_recv_connector_passes_all_args() -> None:
    received: dict[str, Any] = {}

    def fake(
        host: str, port: int, req: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        received["host"] = host
        received["port"] = port
        received["req"] = req
        received["timeout"] = timeout
        return b"+PONG\r\n", None

    _send_recv("mssql.example.com", 1433, b"PING", 2.5, connector=fake)
    assert received["host"] == "mssql.example.com"
    assert received["port"] == 1433
    assert received["req"] == b"PING"
    assert received["timeout"] == 2.5


def test_send_recv_socket_timeout_recv() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.side_effect = socket.timeout("timed out")
        data, err = _send_recv("127.0.0.1", 1433, b"req", 1.0)
        assert data is None
        assert err is None


def test_send_recv_socket_timeout_connect() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_conn.side_effect = socket.timeout("Connection timed out")
        data, err = _send_recv("127.0.0.1", 1433, b"req", 1.0)
        assert data is None
        assert err == "Timeout"


def test_send_recv_socket_connection_refused() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_conn.side_effect = ConnectionRefusedError()
        data, err = _send_recv("127.0.0.1", 1433, b"req", 1.0)
        assert data is None
        assert err == "Connection refused"


def test_send_recv_socket_oserror() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_conn.side_effect = OSError("Network unreachable")
        data, err = _send_recv("127.0.0.1", 1433, b"req", 1.0)
        assert data is None
        assert err is not None
        assert "Network unreachable" in err


def test_send_recv_socket_success() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.side_effect = [b"response data", b""]
        data, err = _send_recv("127.0.0.1", 1433, b"req", 1.0)
        assert data == b"response data"
        assert err is None
        mock_sock.sendall.assert_called_once_with(b"req")


def test_send_recv_socket_empty_request() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.side_effect = [b"data", b""]
        data, err = _send_recv("127.0.0.1", 1433, b"", 1.0)
        assert data == b"data"
        assert err is None
        mock_sock.sendall.assert_not_called()


def test_send_recv_socket_multi_chunk() -> None:
    with patch("ethscan.mssql.socket.create_connection") as mock_conn:
        mock_sock = MagicMock()
        mock_conn.return_value = mock_sock
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.recv.side_effect = [b"chunk1", b"chunk2", b""]
        data, err = _send_recv("127.0.0.1", 1433, b"req", 1.0)
        assert data == b"chunk1chunk2"
        assert err is None


# ---------------------------------------------------------------------------
# _build_prelogin_request structure tests
# ---------------------------------------------------------------------------


def test_build_prelogin_request_header_fields() -> None:
    req = _build_prelogin_request()
    tds_type, flags, msg_len, channel_id, packet_num, window = struct.unpack(
        "!BBHHBH", req[:9]
    )
    assert tds_type == _TDS_PRELOGIN
    assert flags == 0x01
    assert msg_len == len(req)
    assert channel_id == 0x0000
    assert packet_num == 0x01
    assert window == 0x0000


def test_build_prelogin_request_options() -> None:
    req = _build_prelogin_request()
    payload = req[9:]
    pos = 0
    opt_type, opt_len = struct.unpack("!BB", payload[pos : pos + 2])
    assert opt_type == _OPTION_VERSION
    assert opt_len == 4
    assert payload[pos + 2 : pos + 2 + opt_len] == struct.pack("!I", 0x00000000)
    pos += 2 + opt_len

    opt_type, opt_len = struct.unpack("!BB", payload[pos : pos + 2])
    assert opt_type == _OPTION_ENCRYPTION
    assert opt_len == 1
    assert payload[pos + 2] == 0x00
    pos += 2 + opt_len

    opt_type, opt_len = struct.unpack("!BB", payload[pos : pos + 2])
    assert opt_type == _OPTION_INSTINST
    assert opt_len == 0
    pos += 2 + opt_len

    opt_type, opt_len = struct.unpack("!BB", payload[pos : pos + 2])
    assert opt_type == _OPTION_THREADID
    assert opt_len == 0
    pos += 2 + opt_len

    assert pos == len(payload)


def test_build_prelogin_request_total_length() -> None:
    req = _build_prelogin_request()
    msg_len = struct.unpack("!H", req[2:4])[0]
    assert msg_len == len(req)


def test_build_prelogin_request_ignores_params() -> None:
    req1 = _build_prelogin_request()
    req2 = _build_prelogin_request(
        version="16.0.0", encryption="REQUIRED", instinst="FOO", threadid=cast(Any, 42)
    )
    assert req1 == req2


# ---------------------------------------------------------------------------
# _parse_prelogin_response edge case tests
# ---------------------------------------------------------------------------


def test_parse_prelogin_response_encryption_off() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b"\x00"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "OFF"


def test_parse_prelogin_response_encryption_on() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b"\x01"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "ON"


def test_parse_prelogin_response_encryption_required() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b"\x02"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "REQUIRED"


def test_parse_prelogin_response_encryption_not_supported() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b"\x03"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "NOT SUPPORTED"


def test_parse_prelogin_response_encryption_unknown() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b"\x05"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "UNKNOWN(5)"


def test_parse_prelogin_response_encryption_empty_value() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b""))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "UNKNOWN"


def test_parse_prelogin_response_version_2_bytes() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_VERSION, b"ab"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["version"] == "ab"


def test_parse_prelogin_response_version_6_bytes() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_VERSION, b"abcdef"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["version"] == "abcdef"


def test_parse_prelogin_response_thread_id_short() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_THREADID, struct.pack("!H", 42)))
    parsed = _parse_prelogin_response(resp)
    assert parsed["thread_id"] is None


def test_parse_prelogin_response_thread_id_3_bytes() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_THREADID, b"\x00\x00\x2A"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["thread_id"] is None


def test_parse_prelogin_response_empty_instance_name() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_INSTINST, b""))
    parsed = _parse_prelogin_response(resp)
    assert parsed["instance_name"] == ""


def test_parse_prelogin_response_unknown_option_type() -> None:
    resp = _tds_prelogin_resp(_add_option(0x04, b"\x01"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["error"] is None
    assert parsed["version"] is None
    assert parsed["encryption"] is None
    assert parsed["instance_name"] is None
    assert parsed["thread_id"] is None


def test_parse_prelogin_response_multiple_unknown_options() -> None:
    payload = (
        _add_option(0x04, b"\x01")
        + _add_option(0x05, b"\x00")
        + _add_option(0x06, b"")
    )
    resp = _tds_prelogin_resp(payload)
    parsed = _parse_prelogin_response(resp)
    assert parsed["error"] is None
    assert parsed["version"] is None
    assert parsed["encryption"] is None


def test_parse_prelogin_response_msg_len_truncation() -> None:
    payload = _add_option(_OPTION_ENCRYPTION, b"\x02")
    resp = _tds_prelogin_resp(payload)
    truncated = resp[: len(resp) - 1]
    parsed = _parse_prelogin_response(truncated)
    assert parsed["error"] is None
    assert parsed["encryption"] is None


def test_parse_prelogin_response_msg_len_larger_than_data() -> None:
    payload = _add_option(_OPTION_ENCRYPTION, b"\x02")
    header = struct.pack(
        "!BBHHBH", _TDS_PRELOGIN, 0x01, 9 + len(payload) + 50, 0x0000, 0x01, 0x0000
    )
    resp = header + payload
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "REQUIRED"
    assert parsed["error"] is None


def test_parse_prelogin_response_truncated_option() -> None:
    payload = b"\x01\x05\x02"
    resp = _tds_prelogin_resp(payload)
    parsed = _parse_prelogin_response(resp)
    assert parsed["error"] is None
    assert parsed["encryption"] is None


def test_parse_prelogin_response_trailing_byte_breaks_loop() -> None:
    # A full option followed by exactly one trailing byte makes the loop
    # re-enter with pos + 2 > len(payload) and hit the `break` (line 404).
    payload = b"\x00\x01\x02\x03"  # version opt (type=0, len=1, val=0x02) + 1 byte
    msg_len = 9 + len(payload)
    header = struct.pack(
        "!BBHHBH", _TDS_PRELOGIN, 0x01, msg_len, 0x0000, 0x01, 0x0000
    )
    resp = header + payload
    parsed = _parse_prelogin_response(resp)
    assert parsed["error"] is None
    # The version option was decoded before the trailing byte broke the loop.
    assert parsed["version"] == "\x02"


def test_parse_prelogin_response_short_data() -> None:
    parsed = _parse_prelogin_response(b"\x12\x01\x00\x05")
    assert parsed["error"] is not None
    assert "too short" in parsed["error"]


def test_parse_prelogin_response_exactly_header() -> None:
    header = struct.pack(
        "!BBHHBH", _TDS_PRELOGIN, 0x01, 9, 0x0000, 0x01, 0x0000
    )
    parsed = _parse_prelogin_response(header)
    assert parsed["version"] is None
    assert parsed["encryption"] is None
    assert parsed["instance_name"] is None
    assert parsed["thread_id"] is None
    assert parsed["error"] is None


def test_parse_prelogin_response_msg_len_smaller_than_data() -> None:
    payload = _add_option(_OPTION_ENCRYPTION, b"\x02")
    header = struct.pack(
        "!BBHHBH", _TDS_PRELOGIN, 0x01, 9 + len(payload), 0x0000, 0x01, 0x0000
    )
    resp = header + payload + b"\x00\x00\x00"
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "REQUIRED"
    assert parsed["error"] is None


def test_parse_prelogin_response_unknown_encryption_value() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_ENCRYPTION, b"\x07"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["encryption"] == "UNKNOWN(7)"


def test_parse_prelogin_response_empty_instance_decoded() -> None:
    resp = _tds_prelogin_resp(_add_option(_OPTION_INSTINST, b"\x00"))
    parsed = _parse_prelogin_response(resp)
    assert parsed["instance_name"] is not None


# ---------------------------------------------------------------------------
# _assess_prelogin edge case tests
# ---------------------------------------------------------------------------


def test_assess_prelogin_encryption_off() -> None:
    data = {
        "version": "10.0.0",
        "encryption": "OFF",
        "instance_name": "MSSQLSERVER",
        "thread_id": 123,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("Encryption: OFF" in f for f in findings)
    assert any("plaintext" in f for f in findings)


def test_assess_prelogin_encryption_not_supported() -> None:
    data = {
        "version": None,
        "encryption": "NOT SUPPORTED",
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("Encryption: NOT SUPPORTED" in f for f in findings)
    assert any("plaintext" in f for f in findings)


def test_assess_prelogin_encryption_unknown() -> None:
    data = {
        "version": None,
        "encryption": "UNKNOWN(5)",
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("Encryption: UNKNOWN(5)" in f for f in findings)
    assert not any("plaintext" in f for f in findings)
    assert not any("Encryption is required" in f for f in findings)


def test_assess_prelogin_encryption_on() -> None:
    data = {
        "version": "15.0.0",
        "encryption": "ON",
        "instance_name": "SQLEXPRESS",
        "thread_id": 5,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("Encryption: ON" in f for f in findings)
    assert not any("plaintext" in f for f in findings)


def test_assess_prelogin_encryption_required() -> None:
    data = {
        "version": None,
        "encryption": "REQUIRED",
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("Encryption: REQUIRED" in f for f in findings)
    assert any("Encryption is required." in f for f in findings)


def test_assess_prelogin_none_version() -> None:
    data = {
        "version": None,
        "encryption": "ON",
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert not any("MSSQL server version" in f for f in findings)
    assert any("Encryption: ON" in f for f in findings)


def test_assess_prelogin_missing_fields() -> None:
    findings = _assess_prelogin({})
    assert findings == []


def test_assess_prelogin_error_only() -> None:
    data = {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": "Parse error",
    }
    findings = _assess_prelogin(data)
    assert any("Error: Parse error" in f for f in findings)
    assert len(findings) == 1


def test_assess_prelogin_thread_id_zero() -> None:
    data = {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": 0,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("Thread ID (SPID): 0" in f for f in findings)


# ---------------------------------------------------------------------------
# run_mssql edge case tests
# ---------------------------------------------------------------------------


def _make_connector(
    version_val: int = 0x0A000000,
    enc_val: bytes = b"\x02",
    instance: bytes = b"INSTANCE1",
    threadid: int = 99,
) -> Callable[[str, int, bytes, float], tuple[bytes | None, str | None]]:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        payload = (
            _add_option(_OPTION_VERSION, struct.pack("!I", version_val))
            + _add_option(_OPTION_ENCRYPTION, enc_val)
            + _add_option(_OPTION_INSTINST, instance)
            + _add_option(_OPTION_THREADID, struct.pack("!I", threadid))
        )
        return _tds_prelogin_resp(payload), None
    return connector


def test_run_mssql_empty_probes() -> None:
    result = run_mssql(
        target="example.com:1433",
        probes=[],
        connector=_make_connector(),
    )
    assert result["accessible"] is False
    assert result["prelogin"] == {}
    assert result["error"] is None
    assert result["version"] is None
    assert result["findings"] == []


def test_run_mssql_invalid_target() -> None:
    for target in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            run_mssql(target=target, connector=_make_connector())


def test_run_mssql_no_response() -> None:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return None, None

    result = run_mssql(target="example.com:1433", connector=connector)
    assert result["accessible"] is False
    assert result["error"] == "No response from server"


def test_run_mssql_response_too_short() -> None:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return b"\x12", None

    result = run_mssql(target="example.com:1433", connector=connector)
    assert result["accessible"] is True
    assert result["prelogin"]["error"] is not None
    assert "too short" in result["prelogin"]["error"]


def test_run_mssql_non_prelogin_response() -> None:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        header = struct.pack(
            "!BBHHBH", 0x10, 0x01, 9, 0x0000, 0x01, 0x0000
        )
        return header, None

    result = run_mssql(target="example.com:1433", connector=connector)
    assert result["accessible"] is True
    assert "Expected PRELOGIN" in result["prelogin"]["error"]


def test_run_mssql_case_insensitive_probes() -> None:
    result = run_mssql(
        target="example.com:1433",
        probes=["PRELOGIN"],
        connector=_make_connector(),
    )
    assert result["accessible"] is True
    assert result["version"] == "10.0.0"


def test_run_mssql_case_mixed_probes() -> None:
    result = run_mssql(
        target="example.com:1433",
        probes=["  PreLogin  "],
        connector=_make_connector(),
    )
    assert result["accessible"] is True
    assert result["version"] == "10.0.0"


def test_run_mssql_unknown_probes() -> None:
    result = run_mssql(
        target="example.com:1433",
        probes=["unknown_probe"],
        connector=_make_connector(),
    )
    assert result["accessible"] is False
    assert result["error"] is None
    assert result["prelogin"] == {}
    assert result["version"] is None


def test_run_mssql_connector_error() -> None:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        raise ValueError("Connector broken")

    result = run_mssql(target="example.com:1433", connector=connector)
    assert result["accessible"] is False
    assert "connector error" in result["error"]
    assert "Connector broken" in result["error"]


def test_run_mssql_strips_whitespace_probes() -> None:
    result = run_mssql(
        target="example.com:1433",
        probes=["  prelogin  "],
        connector=_make_connector(),
    )
    assert result["accessible"] is True


def test_run_mssql_error_response() -> None:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return None, "Connection refused"

    result = run_mssql(target="example.com:1433", connector=connector)
    assert result["accessible"] is False
    assert result["error"] == "Connection refused"


def test_run_mssql_default_port() -> None:
    result = run_mssql(target="example.com", connector=lambda *a: (b"", None))
    assert result["port"] == DEFAULT_PORT


def test_run_mssql_uses_parsed_port() -> None:
    result = run_mssql(
        target="example.com:1434",
        connector=lambda h, p, r, t: (b"", None),
    )
    assert result["port"] == 1434


def test_run_mssql_explicit_port_overrides() -> None:
    result = run_mssql(
        target="example.com:1434",
        port=1435,
        connector=lambda h, p, r, t: (b"", None),
    )
    assert result["port"] == 1435


def test_run_mssql_empty_probe_list_strips() -> None:
    result = run_mssql(
        target="example.com",
        probes=["  "],
        connector=_make_connector(),
    )
    assert result["accessible"] is False
    assert result["error"] is None


# ---------------------------------------------------------------------------
# Formatter edge case tests
# ---------------------------------------------------------------------------


def test_format_mssql_report_markdown_error_section() -> None:
    data = {
        "target": "testhost:1433",
        "host": "testhost",
        "port": 1433,
        "accessible": False,
        "prelogin": {},
        "version": None,
        "findings": [],
        "error": "Connection refused",
    }
    md = format_mssql_report_markdown(data)
    assert "## Error" in md
    assert "**Error:** Connection refused" in md


def test_format_mssql_report_markdown_no_findings() -> None:
    data = {
        "target": "testhost:1433",
        "host": "testhost",
        "port": 1433,
        "accessible": False,
        "prelogin": {},
        "version": None,
        "findings": [],
        "error": None,
    }
    md = format_mssql_report_markdown(data)
    assert "No notable findings" in md


def test_format_mssql_report_markdown_empty_prelogin() -> None:
    data = {
        "target": "testhost:1433",
        "host": "testhost",
        "port": 1433,
        "accessible": True,
        "prelogin": {},
        "version": None,
        "findings": ["Some finding"],
        "error": None,
    }
    md = format_mssql_report_markdown(data)
    assert "## PRELOGIN Response" not in md


def test_format_mssql_report_markdown_none_host() -> None:
    data: dict[str, Any] = {
        "target": "testhost:1433",
        "host": None,
        "port": 1433,
        "accessible": False,
        "prelogin": {},
        "version": None,
        "findings": [],
        "error": None,
    }
    md = format_mssql_report_markdown(data)
    assert "**Host:** N/A" in md


def test_format_mssql_report_markdown_with_version() -> None:
    data = {
        "target": "testhost:1433",
        "host": "testhost",
        "port": 1433,
        "accessible": True,
        "prelogin": {"version": "15.0.0", "encryption": "REQUIRED"},
        "version": "15.0.0",
        "findings": ["Finding"],
        "error": None,
    }
    md = format_mssql_report_markdown(data)
    assert "**Server Version:** 15.0.0" in md


def test_format_mssql_report_markdown_pipe_escaping() -> None:
    data = {
        "target": "testhost:1433",
        "host": "testhost",
        "port": 1433,
        "accessible": True,
        "prelogin": {"version": "15.0.0", "encryption": "ON",
                      "instance_name": "INST|ANCE", "thread_id": 42},
        "version": "15.0.0",
        "findings": [],
        "error": None,
    }
    md = format_mssql_report_markdown(data)
    assert "- **instance_name:** INST\\|ANCE" in md
    assert "- **thread_id:** 42" in md


def test_format_mssql_report_csv_empty_findings() -> None:
    data = {
        "target": "h:1433",
        "host": "h",
        "port": 1433,
        "accessible": True,
        "prelogin": {"version": "10.0.0", "encryption": "ON"},
        "version": "10.0.0",
        "findings": [],
        "error": None,
    }
    csv_out = format_mssql_report_csv(data)
    reader = csv.reader(io.StringIO(csv_out))
    rows = list(reader)
    assert rows[0] == [
        "target", "host", "port", "accessible", "version", "encryption",
        "instance_name", "thread_id", "findings", "error",
    ]
    assert rows[1][8] == ""


def test_format_mssql_report_csv_error() -> None:
    data = {
        "target": "h:1433",
        "host": "h",
        "port": 1433,
        "accessible": False,
        "prelogin": {},
        "version": None,
        "findings": [],
        "error": "Connection timed out",
    }
    csv_out = format_mssql_report_csv(data)
    reader = csv.reader(io.StringIO(csv_out))
    rows = list(reader)
    assert rows[1][9] == "Connection timed out"
    assert rows[1][3] == "false"


def test_format_mssql_report_csv_escaping() -> None:
    data = {
        "target": "h:1433",
        "host": "host,with,commas",
        "port": 1433,
        "accessible": True,
        "prelogin": {"version": "10.0.0", "encryption": "ON"},
        "version": "10.0.0",
        "findings": ["Finding with, commas", "Another finding"],
        "error": "Error, with comma",
    }
    csv_out = format_mssql_report_csv(data)
    reader = csv.reader(io.StringIO(csv_out))
    rows = list(reader)
    assert rows[1][1] == "host,with,commas"
    assert "Finding with, commas" in rows[1][8]
    assert rows[1][9] == "Error, with comma"


def test_format_mssql_report_csv_no_prelogin() -> None:
    data = {
        "target": "h:1433",
        "host": "h",
        "port": 1433,
        "accessible": False,
        "prelogin": {},
        "version": None,
        "findings": [],
        "error": None,
    }
    csv_out = format_mssql_report_csv(data)
    reader = csv.reader(io.StringIO(csv_out))
    rows = list(reader)
    assert rows[1][4] == ""  # version empty
    assert rows[1][5] == ""  # encryption empty
    assert rows[1][6] == ""  # instance_name empty
    assert rows[1][7] == ""  # thread_id empty


def test_format_mssql_report_json_empty() -> None:
    data = {
        "target": "h:1433",
        "host": "h",
        "port": 1433,
        "accessible": False,
        "prelogin": {},
        "version": None,
        "findings": [],
        "error": "timeout",
    }
    json_out = format_mssql_report_json(data)
    parsed = json.loads(json_out)
    assert parsed["accessible"] is False
    assert parsed["error"] == "timeout"


def test_format_mssql_report_json_accessible() -> None:
    data = {
        "target": "h:1433",
        "host": "h",
        "port": 1433,
        "accessible": True,
        "prelogin": {"version": "16.0.0", "encryption": "REQUIRED",
                      "instance_name": "MSSQLSERVER", "thread_id": 42},
        "version": "16.0.0",
        "findings": ["finding1"],
        "error": None,
    }
    json_out = format_mssql_report_json(data)
    parsed = json.loads(json_out)
    assert parsed["accessible"] is True
    assert parsed["prelogin"]["encryption"] == "REQUIRED"
    assert parsed["prelogin"]["thread_id"] == 42

def test_run_mssql_transport_failure_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A transport failure of an unnamed type is reported, not raised."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.mssql.socket.create_connection", boom)

    results = run_mssql("localhost")
    assert results["accessible"] is False
    assert "hostile transport" in results["error"]


def test_assess_prelogin_version_value_error_branch() -> None:
    """A version that cannot be coerced to an int major is silently skipped."""
    data = {
        "version": "not-a-version",
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("MSSQL server version: not-a-version" in f for f in findings)
    assert not any("Old MSSQL" in f for f in findings)


def test_assess_prelogin_version_attribute_error_branch() -> None:
    """A non-string version that lacks .split() is silently skipped."""
    data = {
        "version": 12345,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    findings = _assess_prelogin(data)
    assert any("MSSQL server version: 12345" in f for f in findings)
    assert not any("Old MSSQL" in f for f in findings)


def test_run_mssql_connector_raises_unhandled_exception() -> None:
    """An unexpected exception from the probe path is captured as error."""

    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        raise RuntimeError("unexpected probe failure")

    result = run_mssql(target="example.com:1433", connector=connector)
    assert result["accessible"] is False
    assert "unexpected probe failure" in result["error"]


def test_run_mssql_invalid_target_re_raises_target_spec_error() -> None:
    """TargetSpecError from _normalize_target is re-raised (covers line 530)."""

    def connector(*args: Any, **kwargs: Any) -> tuple[bytes, None]:
        return b"", None

    try:
        run_mssql(target="", connector=connector)
    except TargetSpecError:
        pass
    else:
        raise AssertionError("Expected TargetSpecError")


def test_format_mssql_report_markdown_non_dict_input() -> None:
    """format_mssql_report_markdown handles non-dict input (covers line 606)."""
    md = format_mssql_report_markdown(cast(Any, "not a dict"))
    assert "# MSSQL Reconnaissance Report" in md
    assert "**Host:** N/A" in md


def test_format_mssql_report_csv_non_dict_input() -> None:
    """format_mssql_report_csv handles non-dict input (covers line 656)."""
    csv_out = format_mssql_report_csv(cast(Any, "not a dict"))
    reader = csv.reader(io.StringIO(csv_out))
    rows = list(reader)
    assert rows[0] == [
        "target", "host", "port", "accessible", "version", "encryption",
        "instance_name", "thread_id", "findings", "error",
    ]
    assert rows[1][3] == "false"


def test_run_mssql_normalize_target_value_error_branch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain ValueError from _normalize_target returns error dict (covers line 530 False branch)."""
    import ethscan.mssql as mssql_module

    def fake_normalize(target: str) -> str:
        raise ValueError("plain value error")

    monkeypatch.setattr(mssql_module, "_normalize_target", fake_normalize)

    def connector(*args: Any, **kwargs: Any) -> tuple[bytes, None]:
        return b"", None

    result = run_mssql(target="example.com", connector=connector)
    assert result["accessible"] is False
    assert result["error"] == "plain value error"
    assert result["host"] is None
