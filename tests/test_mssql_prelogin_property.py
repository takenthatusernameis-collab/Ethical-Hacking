"""Property tests locking the ``mssql`` PRELOGIN response parser.

``_parse_prelogin_response`` decodes an untrusted TDS PRELOGIN response from a
possibly hostile MSSQL listener and extracts ``version`` / ``encryption`` /
``instance_name`` / ``thread_id`` (or an ``error`` string). The existing
``test_mssql*`` tests only exercise a handful of fixed examples, and
``oracle_verify_mssql.py`` re-implements the *same* byte-parsing loop, so a
regression in option framing / field extraction could still pass both.

These tests use *independent* from-scratch encoders (none call any ``ethscan``
helper) plus a **spec-based** oracle that computes the expected dict directly
from the high-level option list (it never re-parses the encoded bytes). A
randomised round-trip, known vectors, wrong-type / short-input handling, a
hostile-byte fuzz, and an exhaustive truncation sweep prove the parser only ever
returns a ``dict`` with the full documented key set (never raises
``IndexError``/``struct.error``/etc.) on attacker-controlled input.
"""

from __future__ import annotations

import random
import struct
from typing import Any, cast

import pytest

from ethscan.mssql import _parse_prelogin_response

_PROPERTY_SEED = 20261201

# Independent copy of the TDS wire contract (deliberately not imported from
# ethscan.mssql so a change to the module constants is caught here).
_TDS_PRELOGIN = 0x12
_OPT_VERSION = 0x00
_OPT_ENCRYPTION = 0x01
_OPT_INSTINST = 0x02
_OPT_THREADID = 0x03

_KNOWN_OPTIONS = (_OPT_VERSION, _OPT_ENCRYPTION, _OPT_INSTINST, _OPT_THREADID)
# Option types the parser must silently ignore (MARS, TRACEPARM, ... 0xFF).
_UNKNOWN_OPTION_TYPES = (0x04, 0x05, 0x06, 0x0A, 0x0C, 0x7F, 0xFF)

_RESULT_KEYS = {"version", "encryption", "instance_name", "thread_id", "error"}

# Byte alphabet for string-ish option values: includes NUL, invalid UTF-8 and
# the option/record framing bytes so decoding must use ``errors="replace"``.
_VALUE_ALPHABET = bytes(range(256))


# ---------------------------------------------------------------------------
# Independent encoders (from scratch; no ethscan helper called)
# ---------------------------------------------------------------------------


def _encode_option(opt_type: int, value: bytes) -> bytes:
    """Encode a single PRELOGIN option: type (1) length (1) value (length)."""
    return struct.pack("!BB", opt_type, len(value)) + value


def _encode_prelogin(
    options: list[tuple[int, bytes]],
    *,
    tds_type: int = _TDS_PRELOGIN,
    msg_len: int | None = None,
    trailing: bytes = b"",
) -> bytes:
    """Build a TDS PRELOGIN message from a structured option list.

    ``msg_len`` defaults to the exact on-wire length (``9 + payload``); pass an
    explicit value to exercise the header-length boundary handling. ``trailing``
    bytes are appended after the declared message and must be ignored.
    """
    payload = b"".join(_encode_option(opt_type, value) for opt_type, value in options)
    declared = 9 + len(payload) if msg_len is None else msg_len
    header = struct.pack(
        "!BBHHBH",
        tds_type,
        0x01,
        declared,
        0x0000,
        0x01,
        0x0000,
    )
    return header + payload + trailing


# ---------------------------------------------------------------------------
# Spec-based oracle: computes the expected dict from the high-level spec only,
# never by re-parsing the encoded bytes.
# ---------------------------------------------------------------------------


def _oracle_from_spec(
    options: list[tuple[int, bytes]],
    *,
    data_len: int,
    tds_type: int,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    if data_len < 9:
        result["error"] = f"Response too short: {data_len} bytes"
        return result
    if tds_type != _TDS_PRELOGIN:
        result["error"] = f"Expected PRELOGIN response, got type 0x{tds_type:02x}"
        return result
    for opt_type, value in options:
        if opt_type == _OPT_VERSION:
            if len(value) == 4:
                build = int.from_bytes(value[2:4], "big")
                result["version"] = f"{value[0]}.{value[1]}.{build}"
            else:
                result["version"] = value.decode("utf-8", errors="replace")
        elif opt_type == _OPT_ENCRYPTION:
            if len(value) >= 1:
                enc = value[0]
                result["encryption"] = {
                    0x00: "OFF",
                    0x01: "ON",
                    0x02: "REQUIRED",
                    0x03: "NOT SUPPORTED",
                }.get(enc, f"UNKNOWN({enc})")
            else:
                result["encryption"] = "UNKNOWN"
        elif opt_type == _OPT_INSTINST:
            result["instance_name"] = (
                value.decode("utf-8", errors="replace") if value else ""
            )
        elif opt_type == _OPT_THREADID:
            result["thread_id"] = (
                int.from_bytes(value[:4], "big") if len(value) >= 4 else None
            )
    return result


def _assert_shape(result: dict[str, Any]) -> None:
    """Assert the parser's output shape contract for arbitrary input."""
    assert isinstance(result, dict)
    assert set(result) == _RESULT_KEYS


def _random_value(rng: random.Random, max_len: int = 8) -> bytes:
    length = rng.randint(0, max_len)
    return bytes(rng.choice(_VALUE_ALPHABET) for _ in range(length))


def _random_options(rng: random.Random) -> list[tuple[int, bytes]]:
    options: list[tuple[int, bytes]] = []
    for _ in range(rng.randint(0, 6)):
        if rng.random() < 0.75:
            opt_type = rng.choice(_KNOWN_OPTIONS)
        else:
            opt_type = rng.choice(_UNKNOWN_OPTION_TYPES)
        options.append((opt_type, _random_value(rng)))
    return options


# ---------------------------------------------------------------------------
# Round-trip against the independent spec oracle
# ---------------------------------------------------------------------------


def test_round_trip_random_options() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        options = _random_options(rng)
        packet = _encode_prelogin(options)
        expected = _oracle_from_spec(
            options, data_len=len(packet), tds_type=_TDS_PRELOGIN
        )
        result = _parse_prelogin_response(packet)
        assert result == expected
        _assert_shape(result)


def test_round_trip_trailing_bytes_ignored() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(500):
        options = _random_options(rng)
        trailing = bytes(rng.randint(0, 255) for _ in range(rng.randint(1, 12)))
        packet = _encode_prelogin(options, trailing=trailing)
        expected = _oracle_from_spec(
            options, data_len=len(packet), tds_type=_TDS_PRELOGIN
        )
        assert _parse_prelogin_response(packet) == expected


@pytest.mark.parametrize(
    "enc_byte,expected",
    [
        (0x00, "OFF"),
        (0x01, "ON"),
        (0x02, "REQUIRED"),
        (0x03, "NOT SUPPORTED"),
        (0x04, "UNKNOWN(4)"),
        (0x7F, "UNKNOWN(127)"),
        (0xFF, "UNKNOWN(255)"),
    ],
)
def test_encryption_byte_mapping(enc_byte: int, expected: str) -> None:
    packet = _encode_prelogin([(_OPT_ENCRYPTION, bytes([enc_byte]))])
    assert _parse_prelogin_response(packet)["encryption"] == expected


def test_encryption_empty_value_is_unknown() -> None:
    packet = _encode_prelogin([(_OPT_ENCRYPTION, b"")])
    assert _parse_prelogin_response(packet)["encryption"] == "UNKNOWN"


@pytest.mark.parametrize(
    "value,expected",
    [
        (struct.pack("!BBH", 16, 0, 0), "16.0.0"),
        (struct.pack("!BBH", 8, 0, 0), "8.0.0"),
        (struct.pack("!BBH", 15, 5, 1234), "15.5.1234"),
        (b"ab", "ab"),
        (b"", ""),
        (b"\xff\xfe", "\ufffd\ufffd"),
    ],
)
def test_version_value_rendering(value: bytes, expected: str) -> None:
    packet = _encode_prelogin([(_OPT_VERSION, value)])
    assert _parse_prelogin_response(packet)["version"] == expected


@pytest.mark.parametrize("tid", [0, 1, 42, 0xFFFFFFFF, 0x01020304])
def test_thread_id_round_trip(tid: int) -> None:
    packet = _encode_prelogin([(_OPT_THREADID, struct.pack("!I", tid))])
    assert _parse_prelogin_response(packet)["thread_id"] == tid


def test_thread_id_short_value_is_none() -> None:
    packet = _encode_prelogin([(_OPT_THREADID, struct.pack("!H", 42))])
    assert _parse_prelogin_response(packet)["thread_id"] is None


def test_instance_name_empty_and_present() -> None:
    empty = _encode_prelogin([(_OPT_INSTINST, b"")])
    assert _parse_prelogin_response(empty)["instance_name"] == ""
    named = _encode_prelogin([(_OPT_INSTINST, b"SQL2019")])
    assert _parse_prelogin_response(named)["instance_name"] == "SQL2019"


def test_all_options_together() -> None:
    options: list[tuple[int, bytes]] = [
        (_OPT_VERSION, struct.pack("!BBH", 16, 0, 0)),
        (_OPT_ENCRYPTION, b"\x01"),
        (_OPT_INSTINST, b"MSSQLSERVER"),
        (_OPT_THREADID, struct.pack("!I", 99)),
    ]
    packet = _encode_prelogin(options)
    assert _parse_prelogin_response(packet) == {
        "version": "16.0.0",
        "encryption": "ON",
        "instance_name": "MSSQLSERVER",
        "thread_id": 99,
        "error": None,
    }


def test_duplicate_option_last_occurrence_wins() -> None:
    options: list[tuple[int, bytes]] = [
        (_OPT_ENCRYPTION, b"\x00"),
        (_OPT_ENCRYPTION, b"\x02"),
        (_OPT_THREADID, struct.pack("!I", 1)),
        (_OPT_THREADID, struct.pack("!I", 2)),
    ]
    packet = _encode_prelogin(options)
    parsed = _parse_prelogin_response(packet)
    assert parsed["encryption"] == "REQUIRED"
    assert parsed["thread_id"] == 2


def test_unknown_options_are_ignored() -> None:
    options: list[tuple[int, bytes]] = [
        (_UNKNOWN_OPTION_TYPES[0], b"\xde\xad"),
        (_OPT_VERSION, struct.pack("!BBH", 12, 0, 0)),
        (_UNKNOWN_OPTION_TYPES[-1], b"\x00\x01\x02"),
    ]
    packet = _encode_prelogin(options)
    assert _parse_prelogin_response(packet)["version"] == "12.0.0"


# ---------------------------------------------------------------------------
# Header-length boundary handling
# ---------------------------------------------------------------------------


def test_zero_msg_len_yields_empty_payload() -> None:
    # msg_len 0 (< 9) with a full header present: data[9:0] is empty.
    packet = _encode_prelogin([(_OPT_VERSION, struct.pack("!BBH", 16, 0, 0))], msg_len=0)
    assert _parse_prelogin_response(packet) == {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }


def test_msg_len_shorter_than_payload_truncates() -> None:
    # Declare a length that cuts the payload mid-option; the parser must stop
    # at the boundary and never raise.
    options: list[tuple[int, bytes]] = [
        (_OPT_VERSION, struct.pack("!BBH", 16, 0, 0)),
        (_OPT_ENCRYPTION, b"\x01"),
    ]
    packet = _encode_prelogin(options, msg_len=9 + 2)  # only the version type/len
    result = _parse_prelogin_response(packet)
    _assert_shape(result)


# ---------------------------------------------------------------------------
# Short / empty / wrong-type handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [cast(Any, None), b"", b"a", b"\x00" * 8],
    ids=["none", "empty", "one", "eight"],
)
def test_short_or_empty_input_reports_error(payload: bytes) -> None:
    result = _parse_prelogin_response(payload)
    reported = len(payload) if payload else 0
    assert result["error"] == f"Response too short: {reported} bytes"
    _assert_shape(result)


@pytest.mark.parametrize("wrong_type", [0x10, 0x11, 0x19, 0xAD, 0x00, 0xFF])
def test_wrong_tds_type_reports_error(wrong_type: int) -> None:
    packet = _encode_prelogin([], tds_type=wrong_type)
    result = _parse_prelogin_response(packet)
    assert result["error"] == f"Expected PRELOGIN response, got type 0x{wrong_type:02x}"
    _assert_shape(result)


# ---------------------------------------------------------------------------
# Hostile input: the parser must only ever return a dict, never raise
# ---------------------------------------------------------------------------


def test_hostile_random_bytes_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(4000):
        length = rng.randint(0, 60)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        _assert_shape(_parse_prelogin_response(payload))


def test_hostile_structured_packets_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(4000):
        options: list[tuple[int, bytes]] = []
        for _ in range(rng.randint(0, 6)):
            opt_type = rng.randint(0, 255)
            value = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 12)))
            options.append((opt_type, value))
        packet = _encode_prelogin(
            options,
            tds_type=rng.choice([_TDS_PRELOGIN, rng.randint(0, 255)]),
            msg_len=rng.choice([None, 0, 9, rng.randint(0, 40)]),
            trailing=bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 6))),
        )
        _assert_shape(_parse_prelogin_response(packet))


def test_truncation_sweep_never_raises() -> None:
    # Every strict prefix of a valid all-options message must yield a dict with
    # exactly the documented key set (never raise).
    options: list[tuple[int, bytes]] = [
        (_OPT_VERSION, struct.pack("!BBH", 16, 0, 0)),
        (_OPT_ENCRYPTION, b"\x02"),
        (_OPT_INSTINST, b"INSTANCE1"),
        (_OPT_THREADID, struct.pack("!I", 7)),
    ]
    packet = _encode_prelogin(options)
    for end in range(len(packet) + 1):
        result = _parse_prelogin_response(packet[:end])
        _assert_shape(result)
        if end < 9:
            assert result["error"] == f"Response too short: {end} bytes"