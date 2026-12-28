"""Tests for the ethscan mongodb module."""

import pytest
import socket
from typing import Any, cast, Literal
from unittest.mock import patch

from ethscan.target import TargetSpecError
from ethscan.mongodb import (
    DEFAULT_PORT,
    _assess_buildinfo,
    _build_buildinfo_request,
    _normalize_target,
    _parse_buildinfo_response,
    _send_recv,
    format_mongodb_report_csv,
    format_mongodb_report_json,
    format_mongodb_report_markdown,
    run_mongodb,
)


# Copy key existing tests
def test_normalize_target_basic() -> None:
    assert _normalize_target("mongodb://localhost:27017") == ("localhost", 27017)
    assert _normalize_target("localhost:27017") == ("localhost", 27017)
    assert _normalize_target("127.0.0.1") == ("127.0.0.1", DEFAULT_PORT)
    assert _normalize_target("example.com") == ("example.com", DEFAULT_PORT)


def test_normalize_target_ipv6() -> None:
    assert _normalize_target("[::1]:27017") == ("::1", 27017)
    assert _normalize_target("[::1]") == ("::1", DEFAULT_PORT)
    assert _normalize_target("mongodb://[::1]:27017") == ("::1", 27017)


def test_normalize_target_invalid() -> None:
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target("")
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target("   ")
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target(":27017")
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target("mongodb://")


def test_normalize_target_rejects_empty_target() -> None:
    for target in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_target(target)


def test_normalize_target_url_schemes() -> None:
    assert _normalize_target("mongodb://localhost") == ("localhost", DEFAULT_PORT)
    assert _normalize_target("mongodb://localhost:1234") == ("localhost", 1234)
    assert _normalize_target("mongo://localhost") == ("localhost", DEFAULT_PORT)
    assert _normalize_target("mongodb://user:pass@localhost:27017") == ("localhost", 27017)
    assert _normalize_target("mongodb://localhost/mydb") == ("localhost", DEFAULT_PORT)
    assert _normalize_target("mongodb://localhost:27017?ssl=true") == ("localhost", 27017)


def test_normalize_target_edge_cases() -> None:
    assert _normalize_target("  localhost:27017  ") == ("localhost", 27017)
    assert _normalize_target("localhost:0") == ("localhost", DEFAULT_PORT)
    assert _normalize_target("[::1]:0") == ("::1", DEFAULT_PORT)
    result = _normalize_target("2001:db8::1")
    assert result == ("2001:db8::1", DEFAULT_PORT)


def test_build_buildinfo_request() -> None:
    request = _build_buildinfo_request()
    assert isinstance(request, bytes)
    assert len(request) > 20
    msg_len = int.from_bytes(request[0:4], byteorder='little')
    assert msg_len == len(request)
    request_id = int.from_bytes(request[4:8], byteorder='little')
    assert request_id == 1
    response_to = int.from_bytes(request[8:12], byteorder='little')
    assert response_to == 0
    opcode = int.from_bytes(request[12:16], byteorder='little')
    assert opcode == 2004


def test_build_buildinfo_request_document_decodes_buildinfo_one() -> None:
    """The OP_QUERY body embeds a BSON document { buildInfo: 1 } that a real
    MongoDB server must be able to parse: the declared document size must match
    its actual length, and the buildInfo string value must be "1" (not "")."""
    request = _build_buildinfo_request()
    # OP_QUERY body: ZERO(4) + collectionName cstring + numberToSkip(4) +
    # numberToReturn(4) + BSON document
    collection = b"admin.$cmd\x00"
    doc_offset = 16 + 4 + len(collection) + 4 + 4
    doc = request[doc_offset:]
    doc_size = int.from_bytes(doc[0:4], byteorder="little")
    assert doc_size == len(doc), f"declared size {doc_size} != actual {len(doc)}"
    assert doc[4] == 0x02  # BSON string element
    name_end = doc.index(b"\x00", 5)
    assert doc[5:name_end] == b"buildInfo"
    str_len = int.from_bytes(doc[name_end + 1:name_end + 5], byteorder="little")
    assert str_len == 2  # "1" + null terminator
    assert doc[name_end + 5:name_end + 5 + str_len - 1] == b"1"
    assert doc[-1] == 0x00  # document terminator


def test_parse_buildinfo_response_empty() -> None:
    assert _parse_buildinfo_response(cast(Any, None)) == {}
    assert _parse_buildinfo_response(b"") == {}
    assert _parse_buildinfo_response(b"abc") == {}


def _buildinfo_payload(**fields: str) -> bytes:
    """Build a fake OP_REPLY payload whose document holds the given string fields.

    The header is the real OP_REPLY layout: a 16-byte message header, then
    responseFlags(4) + cursorID(8) + startingFrom(4) + numberReturned(4), so
    numberReturned sits at offset 32 and the document at offset 36.

    The document uses real BSON format: string length includes the null terminator.
    """
    doc = b""
    for name, value in fields.items():
        encoded = value.encode("utf-8")
        doc += b"\x02" + name.encode("utf-8") + b"\x00"
        # BSON string length includes the null terminator
        doc += (len(encoded) + 1).to_bytes(4, byteorder="little")
        doc += encoded
        doc += b"\x00"
    header = b"\x00" * 32 + (1).to_bytes(4, byteorder="little")  # numberReturned = 1
    return header + doc


def test_parse_buildinfo_response_version_string() -> None:
    result = _parse_buildinfo_response(_buildinfo_payload(version="5.0.0"))
    assert result["version"] == "5.0.0"


def test_parse_buildinfo_response_sysinfo_and_modules() -> None:
    result = _parse_buildinfo_response(
        _buildinfo_payload(version="4.4.1", sysInfo="Linux x86_64", modules="ssl")
    )
    assert result["version"] == "4.4.1"
    assert result["sysInfo"] == "Linux x86_64"
    assert result["modules"] == "ssl"


def test_parse_buildinfo_response_truncated_length() -> None:
    # Document declares a string length that runs past the end of the payload:
    # the version must be skipped, not crash.
    doc = b"\x02version\x00" + (100).to_bytes(4, byteorder="little") + b"short\x00"
    result = _parse_buildinfo_response(b"\x00" * 32 + (1).to_bytes(4, byteorder="little") + doc)
    assert result == {}


def test_parse_buildinfo_response_version_zero_length() -> None:
    # The dedicated version block reads the length at version_pos + 8 (one byte
    # into the field's null terminator). A zero length there passes the size
    # check and stores an empty version string.
    doc = b"\x02version\x00" + (0).to_bytes(4, byteorder="little") + b"\x00"
    header = b"\x00" * 32 + (1).to_bytes(4, byteorder="little")  # numberReturned = 1
    result = _parse_buildinfo_response(header + doc)
    assert result["version"] == ""


def test_parse_buildinfo_response_real_op_reply_layout() -> None:
    # Regression: a real OP_REPLY (16-byte message header + responseFlags(4) +
    # cursorID(8) + startingFrom(4) + numberReturned(4)) must yield the
    # buildInfo version. numberReturned sits at offset 32 and the document at
    # offset 36; reading numberReturned from offset 16 (responseFlags, 0 on a
    # normal reply) previously dropped every real document.
    import struct

    doc = b"\x02version\x00" + (6).to_bytes(4, byteorder="little") + b"5.0.0\x00"
    msg_header = struct.pack("<iiii", 36 + len(doc), 7, 3, 1)  # len, reqID, respTo, opCode=OP_REPLY
    reply = (
        msg_header
        + struct.pack("<I", 0)  # responseFlags
        + struct.pack("<q", 0)  # cursorID
        + struct.pack("<I", 0)  # startingFrom
        + struct.pack("<I", 1)  # numberReturned
        + doc
    )
    result = _parse_buildinfo_response(reply)
    assert result["version"] == "5.0.0"


def test_send_recv_socket_timeout() -> None:
    with patch("ethscan.mongodb.socket.create_connection") as mock_create:
        mock_create.side_effect = socket.timeout()
        data, err = _send_recv("localhost", 27017, b"\x00", 1.0)
    assert data is None
    assert err == "Timeout"


def test_send_recv_connection_refused() -> None:
    with patch("ethscan.mongodb.socket.create_connection") as mock_create:
        mock_create.side_effect = ConnectionRefusedError()
        data, err = _send_recv("localhost", 27017, b"\x00", 1.0)
    assert data is None
    assert err == "Connection refused"


def test_send_recv_oserror() -> None:
    with patch("ethscan.mongodb.socket.create_connection") as mock_create:
        mock_create.side_effect = OSError("network unreachable")
        data, err = _send_recv("localhost", 27017, b"\x00", 1.0)
    assert data is None
    assert err == "network unreachable"


def test_send_recv_real_socket_path() -> None:
    """The non-connector path: create_connection, sendall, recv."""

    class FakeConn:
        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Literal[False]:
            return False

        def sendall(self, data: bytes) -> None:
            self.sent = data

        def recv(self, n: int) -> bytes:
            return b"pong"

    with patch("ethscan.mongodb.socket.create_connection") as mock_create:
        mock_create.return_value = FakeConn()
        data, err = _send_recv("localhost", 27017, b"ping", 1.0)
    assert data == b"pong"
    assert err is None


def test_send_recv_connector_error() -> None:
    def failing_connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        raise ValueError("connector boom")

    data, err = _send_recv(
        "localhost", 27017, b"\x00", 1.0, connector=failing_connector
    )
    assert data is None
    assert err is not None
    assert "connector error" in err
    assert "connector boom" in err


def test_assess_buildinfo_version() -> None:
    findings = _assess_buildinfo({"version": "5.0.0"})
    assert any("MongoDB server version: 5.0.0" in f for f in findings)


def test_assess_buildinfo_old_version() -> None:
    findings = _assess_buildinfo({"version": "2.4.1"})
    assert any("Old MongoDB version detected" in f for f in findings)


@pytest.mark.parametrize(
    "version",
    ["2.0.0", "2.1.0", "2.2.9", "2.3.5", "2.4.1", "2.5.7", "2.6.12"],
)
def test_assess_buildinfo_old_2x_versions_flagged(version: str) -> None:
    findings = _assess_buildinfo({"version": version})
    assert any("Old MongoDB version detected" in f for f in findings)


@pytest.mark.parametrize(
    "version",
    ["2.8.0", "3.6.23", "4.2.6", "5.2.2", "6.0.14", "7.2.0", "8.2.0", "12.6.0"],
    ids=["2.8", "3.6", "4.2.6", "5.2.2", "6.0", "7.2.0", "8.2.0", "12.6"],
)
def test_assess_buildinfo_modern_versions_not_flagged_despite_substring(version: str) -> None:
    findings = _assess_buildinfo({"version": version})
    assert any(f"MongoDB server version: {version}" in f for f in findings)
    assert not any("Old MongoDB version detected" in f for f in findings)


@pytest.mark.parametrize(
    "hostile",
    [123, 1.5, True, b"bytes", ["x"], {"k": "v"}],
    ids=["int", "float", "bool", "bytes", "list", "dict"],
)
def test_assess_buildinfo_hostile_version_never_raises(hostile: object) -> None:
    # A hostile non-string version (e.g. a numeric buildInfo value) must be
    # rendered rather than raising AttributeError from .lower(). Valid string
    # input is covered above; this guards the coercion used by the sibling
    # assessors.
    findings = _assess_buildinfo({"version": hostile})
    assert isinstance(findings, list)
    assert any("MongoDB server version" in f for f in findings)


def test_assess_buildinfo_sysinfo_and_modules() -> None:
    findings = _assess_buildinfo({"sysInfo": "Linux x86_64", "modules": "ssl"})
    assert any("Build environment: Linux x86_64" in f for f in findings)
    assert any("Modules: ssl" in f for f in findings)


def test_assess_buildinfo_empty() -> None:
    assert _assess_buildinfo({}) == []


def test_run_mongodb_invalid_target() -> None:
    for target in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            run_mongodb(target)


def test_run_mongodb_empty_probes() -> None:
    result = run_mongodb("localhost", probes=[], connector=lambda *a: (b"x", None))
    assert result["accessible"] is False
    assert result["error"] is None


def test_run_mongodb_connector_error() -> None:
    result = run_mongodb(
        "localhost", connector=lambda h, p, r, t: (None, "Connection refused")
    )
    assert result["accessible"] is False
    assert result["error"] == "Connection refused"

def test_run_mongodb_transport_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A transport failure of an unnamed type is reported, not raised."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.mongodb.socket.create_connection", boom)

    results = run_mongodb("localhost")
    assert results["accessible"] is False
    assert "hostile transport" in results["error"]


def test_run_mongodb_transport_failure_of_unnamed_type_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A transport failure of an unnamed type (ValueError) is reported, not raised."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise ValueError("hostile transport")

    monkeypatch.setattr("ethscan.mongodb.socket.create_connection", boom)

    results = run_mongodb("localhost")
    assert results["accessible"] is False
    assert "hostile transport" in results["error"]


def test_run_mongodb_no_response() -> None:
    result = run_mongodb("localhost", connector=lambda *a: (b"", None))
    assert result["accessible"] is False
    assert "No response from server" in result["error"]


def test_run_mongodb_success() -> None:
    result = run_mongodb(
        "localhost",
        connector=lambda h, p, r, t: (_buildinfo_payload(version="5.0.0"), None),
    )
    assert result["accessible"] is True
    assert result["version"] == "5.0.0"
    assert result["buildInfo"]["version"] == "5.0.0"
    assert any("MongoDB server version" in f for f in result["findings"])


def test_run_mongodb_old_version_finding() -> None:
    result = run_mongodb(
        "mongodb://localhost:27017",
        connector=lambda h, p, r, t: (_buildinfo_payload(version="2.6.9"), None),
    )
    assert result["version"] == "2.6.9"
    assert any("Old MongoDB version detected" in f for f in result["findings"])


def test_run_mongodb_modern_version_no_old_finding() -> None:
    result = run_mongodb(
        "mongodb://localhost:27017",
        connector=lambda h, p, r, t: (_buildinfo_payload(version="7.2.0"), None),
    )
    assert result["version"] == "7.2.0"
    assert not any("Old MongoDB version detected" in f for f in result["findings"])


def test_run_mongodb_port_override() -> None:
    captured = {}

    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        captured["port"] = port
        return (_buildinfo_payload(version="5.0.0"), None)

    result = run_mongodb("localhost", port=27018, connector=connector)
    assert captured["port"] == 27018
    assert result["port"] == 27018


def test_format_mongodb_report_markdown_no_findings() -> None:
    data = {
        "target": "localhost:27017",
        "host": "localhost",
        "port": 27017,
        "accessible": False,
        "version": None,
        "buildInfo": {},
        "findings": [],
        "error": None,
    }
    output = format_mongodb_report_markdown(data)
    assert "No notable findings" in output


def test_format_mongodb_report_markdown_with_error() -> None:
    data = {
        "target": "localhost:27017",
        "host": "localhost",
        "port": 27017,
        "accessible": False,
        "version": None,
        "buildInfo": {},
        "findings": [],
        "error": "Connection refused",
    }
    output = format_mongodb_report_markdown(data)
    assert "## Error" in output
    assert "**Error:** Connection refused" in output


def test_format_mongodb_report_markdown_full() -> None:
    data = {
        "target": "mongodb://localhost:27017",
        "host": "localhost",
        "port": 27017,
        "accessible": True,
        "version": "5.0.0",
        "buildInfo": {"version": "5.0.0", "sysInfo": "Linux x86_64", "modules": "ssl"},
        "findings": ["MongoDB server version: 5.0.0"],
        "error": None,
    }
    output = format_mongodb_report_markdown(data)
    assert "**Server Version:** 5.0.0" in output
    assert "**sysInfo:** Linux x86_64" in output
    assert "**modules:** ssl" in output
    assert "- MongoDB server version: 5.0.0" in output


def test_format_mongodb_report_json_basic() -> None:
    data = {
        "target": "localhost:27017",
        "host": "localhost",
        "port": 27017,
        "accessible": True,
        "version": "5.0.0",
        "buildInfo": {"version": "5.0.0"},
        "findings": ["MongoDB server version: 5.0.0"],
        "error": None,
    }
    output = format_mongodb_report_json(data)
    assert '"target": "localhost:27017"' in output
    assert '"accessible": true' in output


def test_format_mongodb_report_csv_basic() -> None:
    data = {
        "target": "localhost:27017",
        "host": "localhost",
        "port": 27017,
        "accessible": True,
        "version": "5.0.0",
        "buildInfo": {"version": "5.0.0", "sysInfo": "Linux x86_64", "modules": "ssl"},
        "findings": ["a", "b"],
        "error": None,
    }
    output = format_mongodb_report_csv(data)
    assert "target,host,port,accessible,version,sysInfo,modules,findings,error" in output
    assert "localhost:27017" in output
    assert "a; b" in output


def test_format_mongodb_report_csv_empty() -> None:
    data: dict[str, Any] = {
        "target": "localhost:27017",
        "host": None,
        "port": 27017,
        "accessible": False,
        "version": None,
        "buildInfo": None,
        "findings": [],
        "error": "Connection refused",
    }
    output = format_mongodb_report_csv(data)
    assert "Connection refused" in output

def test_parse_buildinfo_handles_decode_edge_case() -> None:
    from ethscan.mongodb import _parse_buildinfo_response
    # Try to construct data that might exercise edge cases
    _parse_buildinfo_response(b'')
    _parse_buildinfo_response(b'\x00\x00\x00\x00' * 5)


def test_run_mongodb_parse_failure_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.mongodb._parse_buildinfo_response", lambda r: (_ for _ in ()).throw(ValueError("parse boom")))
    result = run_mongodb("localhost", connector=lambda *a: (b"\x00", None))
    assert result["accessible"] is False
    assert "parse boom" in result["error"]


def test_run_mongodb_plain_valueerror_reported_in_band(monkeypatch: pytest.MonkeyPatch) -> None:
    """A plain ValueError (not TargetSpecError) from _normalize_target is
    reported in-band, not raised (ethscan/mongodb.py:260)."""

    def boom(target: object) -> None:
        raise ValueError("plain value error")

    monkeypatch.setattr("ethscan.mongodb._normalize_target", boom)

    result = run_mongodb("localhost")
    assert result["accessible"] is False
    assert result["error"] == "plain value error"
    assert result["host"] is None
    assert result["buildInfo"] == {}


def test_format_mongodb_report_markdown_non_dict() -> None:
    """A non-dict input to the markdown formatter is normalized to {} (ethscan/mongodb.py:333)."""
    output = format_mongodb_report_markdown(cast(Any, "not a dict"))
    assert "# MongoDB Reconnaissance Report" in output
    assert "N/A" in output


def test_format_mongodb_report_csv_non_dict() -> None:
    """A non-dict input to the CSV formatter is normalized to {} (ethscan/mongodb.py:382)."""
    output = format_mongodb_report_csv(cast(Any, ["not", "a", "dict"]))
    assert "target,host,port,accessible,version,sysInfo,modules,findings,error" in output
