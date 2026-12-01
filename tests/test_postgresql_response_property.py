"""Property tests locking the ``postgresql`` response parsers.

``_parse_startup_response`` and ``_parse_error_fields`` decode untrusted
PostgreSQL wire-protocol messages (ParameterStatus 'S', Authentication 'R',
BackendKeyData 'K', ErrorResponse 'E', NoticeResponse 'N'). The existing
``test_postgresql*`` tests only exercise a few fixed examples, so a regression
in length decoding, compression-pointer handling, or field extraction would
still pass them.

These tests use an *independent* from-scratch encoder (no ``ethscan`` helper
called) and assert: full round-trip equality against an independent oracle for
ParameterStatus, Authentication, BackendKeyData, ErrorResponse, NoticeResponse;
known vectors; a hostile-bytes fuzz; and an exhaustive truncation sweep
proving the parsers only ever return a dict with the documented key set and
never raise.
"""

from __future__ import annotations

import random
import struct
from typing import Any

import pytest

from ethscan.postgresql import _parse_error_fields, _parse_startup_response

_PROPERTY_SEED = 20261130

# Recognised message types in the parser
_RECOGNISED_TYPES = (b"S", b"R", b"K", b"E", b"N", b"Z")


def _encode_length(length: int) -> bytes:
    """Encode a 4-byte big-endian length (includes the 4 length bytes)."""
    return struct.pack(">I", length)


def _encode_parameter_status(name: str, value: str) -> bytes:
    """Encode a ParameterStatus ('S') message."""
    body = name.encode("utf-8") + b"\x00" + value.encode("utf-8") + b"\x00"
    return b"S" + _encode_length(4 + len(body)) + body


def _encode_authentication(code: int) -> bytes:
    """Encode an Authentication ('R') message."""
    body = struct.pack(">I", code)
    return b"R" + _encode_length(4 + len(body)) + body


def _encode_backend_key_data(pid: int, secret: int) -> bytes:
    """Encode a BackendKeyData ('K') message."""
    body = struct.pack(">II", pid, secret)
    return b"K" + _encode_length(4 + len(body)) + body


def _encode_error_response(fields: dict[str, str]) -> bytes:
    """Encode an ErrorResponse ('E') or NoticeResponse ('N') message."""
    parts = []
    for ftype, fvalue in fields.items():
        parts.append(ftype.encode("ascii") + fvalue.encode("utf-8") + b"\x00")
    parts.append(b"\x00")  # terminator
    body = b"".join(parts)
    return b"E" + _encode_length(4 + len(body)) + body


def _encode_notice_response(fields: dict[str, str]) -> bytes:
    """Encode a NoticeResponse ('N') message."""
    parts = []
    for ftype, fvalue in fields.items():
        parts.append(ftype.encode("ascii") + fvalue.encode("utf-8") + b"\x00")
    parts.append(b"\x00")
    body = b"".join(parts)
    return b"N" + _encode_length(4 + len(body)) + body


def _encode_ready_for_query(status: int = 0x49) -> bytes:
    """Encode a ReadyForQuery ('Z') message (ignored by parser)."""
    body = bytes([status])
    return b"Z" + _encode_length(4 + len(body)) + body


def _oracle_parse_error_fields(body: bytes) -> dict[str, str]:
    """Independent oracle for _parse_error_fields."""
    fields: dict[str, str] = {}
    pos = 0
    n = len(body)
    while pos < n:
        ftype = body[pos:pos + 1]
        if ftype == b"\x00":
            break
        rest = body[pos + 1:]
        nul = rest.find(b"\x00")
        if nul == -1:
            fields[ftype.decode("ascii", errors="replace")] = rest.decode(
                "utf-8", errors="replace"
            )
            break
        fields[ftype.decode("ascii", errors="replace")] = rest[:nul].decode(
            "utf-8", errors="replace"
        )
        pos = pos + 1 + nul + 1
    return fields


def _oracle_parse_startup_response(data: bytes) -> dict[str, Any]:
    """Independent oracle for _parse_startup_response."""
    result: dict[str, Any] = {
        "server_version": None,
        "auth_type_code": None,
        "auth_type_name": None,
        "process_id": None,
        "parameters": {},
        "errors": [],
        "notices": [],
    }
    if not data:
        return result

    pos = 0
    n = len(data)
    while pos < n:
        msg_type = data[pos:pos + 1]
        if not msg_type:
            break
        if pos + 5 > n:
            break
        length = int.from_bytes(data[pos + 1:pos + 5], "big")
        if length < 4:
            break
        body_start = pos + 5
        body_end = pos + 1 + length
        if body_end > n:
            body = data[body_start:]
        else:
            body = data[body_start:body_end]

        t = msg_type[0:1]
        if t == b"S":  # ParameterStatus
            parts = body.split(b"\x00")
            if len(parts) >= 2:
                name = parts[0].decode("utf-8", errors="replace")
                value = parts[1].decode("utf-8", errors="replace")
                result["parameters"][name] = value
                if name == "server_version":
                    result["server_version"] = value
        elif t == b"R":  # Authentication
            if len(body) >= 4:
                code = int.from_bytes(body[0:4], "big")
                result["auth_type_code"] = code
                auth_names = {
                    0: "Ok",
                    1: "KerberosV5",
                    2: "CleartextPassword",
                    3: "MD5Password",
                    4: "SCMCredential",
                    5: "GSS",
                    6: "GSSContinue",
                    7: "GSSFinal",
                    10: "SASL",
                    11: "SASLContinue",
                    12: "SASLFinal",
                    13: "SASLexchange",
                }
                result["auth_type_name"] = auth_names.get(code, f"Unknown({code})")
        elif t == b"K":  # BackendKeyData
            if len(body) >= 4:
                result["process_id"] = int.from_bytes(body[0:4], "big")
        elif t == b"E":  # ErrorResponse
            fields = _oracle_parse_error_fields(body)
            message = fields.get("M") or fields.get("C") or ""
            result["errors"].append({"message": message, "fields": fields})
        elif t == b"N":  # NoticeResponse
            fields = _oracle_parse_error_fields(body)
            message = fields.get("M") or fields.get("C") or ""
            result["notices"].append({"message": message, "fields": fields})

        pos = body_end

    return result


def _random_string(rng: random.Random, max_len: int = 20) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
    length = rng.randint(0, max_len)
    return "".join(rng.choice(alphabet) for _ in range(length))


def _build_random_response(rng: random.Random) -> bytes:
    """Build a random but well-formed PostgreSQL startup response stream."""
    messages = []
    num_messages = rng.randint(1, 6)
    for _ in range(num_messages):
        msg_type = rng.choice(_RECOGNISED_TYPES)
        if msg_type == b"S":
            name = _random_string(rng, 16)
            value = _random_string(rng, 32)
            messages.append(_encode_parameter_status(name, value))
        elif msg_type == b"R":
            code = rng.choice([0, 2, 3, 5, 10, 11, 12, 999])
            messages.append(_encode_authentication(code))
        elif msg_type == b"K":
            pid = rng.randint(1, 0xFFFFFFFF)
            secret = rng.randint(0, 0xFFFFFFFF)
            messages.append(_encode_backend_key_data(pid, secret))
        elif msg_type == b"E":
            fields = {}
            for ftype in ["S", "C", "M", "D", "H", "P", "W", "F"]:
                if rng.random() < 0.3:
                    fields[ftype] = _random_string(rng, 16)
            messages.append(_encode_error_response(fields))
        elif msg_type == b"N":
            fields = {}
            for ftype in ["S", "C", "M"]:
                if rng.random() < 0.3:
                    fields[ftype] = _random_string(rng, 16)
            messages.append(_encode_notice_response(fields))
        elif msg_type == b"Z":
            status = rng.choice([0x49, 0x54, 0x45])  # I, T, E
            messages.append(_encode_ready_for_query(status))
    return b"".join(messages)


# ---------------------------------------------------------------------------
# Round-trip against the independent oracle
# ---------------------------------------------------------------------------


def test_parse_startup_response_roundtrip_matches_oracle() -> None:
    """A well-formed response encoded by the oracle must be parsed correctly."""
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        data = _build_random_response(rng)
        parsed = _parse_startup_response(data)
        expected = _oracle_parse_startup_response(data)

        # Required fields that should always match
        assert parsed["server_version"] == expected["server_version"]
        assert parsed["auth_type_code"] == expected["auth_type_code"]
        assert parsed["auth_type_name"] == expected["auth_type_name"]
        assert parsed["process_id"] == expected["process_id"]
        assert parsed["parameters"] == expected["parameters"]
        assert len(parsed["errors"]) == len(expected["errors"])
        assert len(parsed["notices"]) == len(expected["notices"])
        for p_err, e_err in zip(parsed["errors"], expected["errors"], strict=False):
            assert p_err == e_err
        for p_not, e_not in zip(parsed["notices"], expected["notices"], strict=False):
            assert p_not == e_not


def test_parse_error_fields_roundtrip_matches_oracle() -> None:
    """Error/Notice field body encoded by oracle must be parsed correctly."""
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(1000):
        fields = {}
        for ftype in ["S", "C", "M", "D", "H", "P", "W", "F"]:
            if rng.random() < 0.5:
                fields[ftype] = _random_string(rng, 20)
        body = b"".join(
            ftype.encode("ascii") + fvalue.encode("utf-8") + b"\x00"
            for ftype, fvalue in fields.items()
        ) + b"\x00"
        parsed = _parse_error_fields(body)
        expected = _oracle_parse_error_fields(body)
        assert parsed == expected


# ---------------------------------------------------------------------------
# Known vectors
# ---------------------------------------------------------------------------


def test_parse_startup_response_known_vectors() -> None:
    """Test against known hand-crafted response vectors."""
    # Minimal: just a ParameterStatus for server_version
    data = _encode_parameter_status("server_version", "15.2")
    parsed = _parse_startup_response(data)
    assert parsed["server_version"] == "15.2"
    assert parsed["parameters"]["server_version"] == "15.2"

    # Full greeting: S + R + K
    data = b"".join([
        _encode_parameter_status("server_version", "14.5"),
        _encode_parameter_status("client_encoding", "UTF8"),
        _encode_authentication(0),  # Ok
        _encode_backend_key_data(12345, 0xDEADBEEF),
    ])
    parsed = _parse_startup_response(data)
    assert parsed["server_version"] == "14.5"
    assert parsed["auth_type_code"] == 0
    assert parsed["auth_type_name"] == "Ok"
    assert parsed["process_id"] == 12345

    # ErrorResponse
    data = _encode_error_response({"S": "ERROR", "C": "42P01", "M": "relation does not exist"})
    parsed = _parse_startup_response(data)
    assert len(parsed["errors"]) == 1
    assert parsed["errors"][0]["fields"]["S"] == "ERROR"
    assert parsed["errors"][0]["fields"]["C"] == "42P01"
    assert parsed["errors"][0]["message"] == "relation does not exist"

    # NoticeResponse
    data = _encode_notice_response({"S": "NOTICE", "M": "table created"})
    parsed = _parse_startup_response(data)
    assert len(parsed["notices"]) == 1
    assert parsed["notices"][0]["fields"]["M"] == "table created"

    # Empty/None input returns empty structure
    assert _parse_startup_response(None) == {  # type: ignore[arg-type]
        "server_version": None,
        "auth_type_code": None,
        "auth_type_name": None,
        "process_id": None,
        "parameters": {},
        "errors": [],
        "notices": [],
    }
    assert _parse_startup_response(b"") == {
        "server_version": None,
        "auth_type_code": None,
        "auth_type_name": None,
        "process_id": None,
        "parameters": {},
        "errors": [],
        "notices": [],
    }


# ---------------------------------------------------------------------------
# Short / empty input handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"S",  # truncated type only
        b"S\x00\x00\x00\x04",  # length only, no body
        b"S\x00\x00\x00\x08x\x00y\x00extra",  # longer than declared
    ],
    ids=["empty", "type_only", "length_only", "overlong"],
)
def test_short_or_truncated_input_returns_partial(payload: bytes) -> None:
    """Truncated or malformed input must return a valid dict structure (never raise)."""
    result = _parse_startup_response(payload)
    assert isinstance(result, dict)
    assert set(result.keys()) == {
        "server_version",
        "auth_type_code",
        "auth_type_name",
        "process_id",
        "parameters",
        "errors",
        "notices",
    }


# ---------------------------------------------------------------------------
# Hostile input: the parser must only ever return a dict, never raise
# ---------------------------------------------------------------------------


def test_parse_startup_response_hostile_random_bytes_never_raises() -> None:
    """Random hostile bytes must never raise; parser returns a valid dict."""
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(4000):
        length = rng.randint(0, 80)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_startup_response(payload)
        assert isinstance(result, dict)
        assert set(result.keys()) == {
            "server_version",
            "auth_type_code",
            "auth_type_name",
            "process_id",
            "parameters",
            "errors",
            "notices",
        }
        assert isinstance(result["parameters"], dict)
        assert isinstance(result["errors"], list)
        assert isinstance(result["notices"], list)
        for err in result["errors"]:
            assert isinstance(err, dict)
            assert "message" in err
            assert "fields" in err
        for noti in result["notices"]:
            assert isinstance(noti, dict)
            assert "message" in noti
            assert "fields" in noti


def test_parse_error_fields_hostile_random_bytes_never_raises() -> None:
    """Random hostile bytes to _parse_error_fields must never raise."""
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(4000):
        length = rng.randint(0, 60)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_error_fields(payload)
        assert isinstance(result, dict)
        assert all(isinstance(k, str) for k in result.keys())
        assert all(isinstance(v, str) for v in result.values())


# ---------------------------------------------------------------------------
# Truncation sweep: every strict prefix must yield valid dict (never raise)
# ---------------------------------------------------------------------------


def test_parse_startup_response_truncation_sweep_never_raises() -> None:
    """Every strict prefix of a valid multi-message response must yield a valid dict."""
    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(500):
        data = _build_random_response(rng)
        if len(data) < 2:
            continue
        for end in range(1, len(data) + 1):
            result = _parse_startup_response(data[:end])
            assert isinstance(result, dict)
            assert set(result.keys()) == {
                "server_version",
                "auth_type_code",
                "auth_type_name",
                "process_id",
                "parameters",
                "errors",
                "notices",
            }


def test_parse_error_fields_truncation_sweep_never_raises() -> None:
    """Every strict prefix of a valid error body must yield a valid dict."""
    fields = {"S": "ERROR", "C": "42P01", "M": "some error message"}
    body = b"".join(
        ftype.encode("ascii") + fvalue.encode("utf-8") + b"\x00"
        for ftype, fvalue in fields.items()
    ) + b"\x00"
    for end in range(len(body) + 1):
        result = _parse_error_fields(body[:end])
        assert isinstance(result, dict)
        assert all(isinstance(k, str) for k in result.keys())
        assert all(isinstance(v, str) for v in result.values())


# ---------------------------------------------------------------------------
# Message type dispatch and unknown types
# ---------------------------------------------------------------------------


def test_unknown_message_type_is_ignored() -> None:
    """Unknown message types (not S/R/K/E/N/Z) are silently skipped."""
    # 'X' is not a recognised type
    data = b"X\x00\x00\x00\x04"
    result = _parse_startup_response(data)
    assert isinstance(result, dict)
    assert result == {
        "server_version": None,
        "auth_type_code": None,
        "auth_type_name": None,
        "process_id": None,
        "parameters": {},
        "errors": [],
        "notices": [],
    }


def test_multiple_parameter_status_last_wins() -> None:
    """Multiple ParameterStatus for same key: last one wins (parser uses dict)."""
    data = b"".join([
        _encode_parameter_status("server_version", "13.0"),
        _encode_parameter_status("server_version", "15.0"),
    ])
    parsed = _parse_startup_response(data)
    assert parsed["server_version"] == "15.0"
    assert parsed["parameters"]["server_version"] == "15.0"


def test_authentication_code_mapping() -> None:
    """All known authentication codes map to correct names."""
    known = {
        0: "Ok",
        1: "KerberosV5",
        2: "CleartextPassword",
        3: "MD5Password",
        4: "SCMCredential",
        5: "GSS",
        6: "GSSContinue",
        7: "GSSFinal",
        10: "SASL",
        11: "SASLContinue",
        12: "SASLFinal",
        13: "SASLexchange",
    }
    for code, name in known.items():
        data = _encode_authentication(code)
        parsed = _parse_startup_response(data)
        assert parsed["auth_type_code"] == code
        assert parsed["auth_type_name"] == name

    # Unknown code
    data = _encode_authentication(999)
    parsed = _parse_startup_response(data)
    assert parsed["auth_type_code"] == 999
    assert parsed["auth_type_name"] == "Unknown(999)"


def test_backend_key_data_extracts_pid() -> None:
    """BackendKeyData correctly extracts process_id."""
    data = _encode_backend_key_data(42, 0x12345678)
    parsed = _parse_startup_response(data)
    assert parsed["process_id"] == 42


def test_error_response_multiple_errors_accumulate() -> None:
    """Multiple ErrorResponse messages accumulate in errors list."""
    data = b"".join([
        _encode_error_response({"M": "error one"}),
        _encode_error_response({"M": "error two"}),
    ])
    parsed = _parse_startup_response(data)
    assert len(parsed["errors"]) == 2
    assert parsed["errors"][0]["message"] == "error one"
    assert parsed["errors"][1]["message"] == "error two"


def test_notice_response_multiple_notices_accumulate() -> None:
    """Multiple NoticeResponse messages accumulate in notices list."""
    data = b"".join([
        _encode_notice_response({"M": "notice one"}),
        _encode_notice_response({"M": "notice two"}),
    ])
    parsed = _parse_startup_response(data)
    assert len(parsed["notices"]) == 2
    assert parsed["notices"][0]["message"] == "notice one"
    assert parsed["notices"][1]["message"] == "notice two"


def test_error_field_fallback_to_C_when_no_M() -> None:
    """Error message falls back to 'C' (SQLSTATE) when 'M' is absent."""
    data = _encode_error_response({"C": "42P01"})  # No 'M' field
    parsed = _parse_startup_response(data)
    assert len(parsed["errors"]) == 1
    assert parsed["errors"][0]["message"] == "42P01"
    assert parsed["errors"][0]["fields"]["C"] == "42P01"


def test_error_field_empty_when_no_M_or_C() -> None:
    """Error message is empty string when neither 'M' nor 'C' present."""
    data = _encode_error_response({"S": "ERROR"})  # No 'M' or 'C'
    parsed = _parse_startup_response(data)
    assert len(parsed["errors"]) == 1
    assert parsed["errors"][0]["message"] == ""


def test_ready_for_query_ignored() -> None:
    """ReadyForQuery ('Z') messages are ignored (not an error)."""
    data = b"".join([
        _encode_parameter_status("server_version", "15.0"),
        _encode_ready_for_query(0x49),  # 'I' = idle
    ])
    parsed = _parse_startup_response(data)
    assert parsed["server_version"] == "15.0"
    # Z message doesn't add any fields to result