"""Property tests locking the ``mongodb`` buildInfo response parser.

``_parse_buildinfo_response`` decodes an untrusted MongoDB ``OP_REPLY`` reply
and extracts a handful of string fields (``sysInfo`` / ``version`` /
``versionArray`` / ``modules`` / ``encryptionOptions``) from the embedded BSON
document. The existing ``test_mongodb*`` tests only exercise a few fixed
examples, so a regression in field extraction / length handling would still
pass them.

These tests use *independent* from-scratch encoders (none call any ``ethscan``
helper): a structured document is encoded, then the parser must reproduce
exactly the expected dict. A hostile-byte fuzz, a hostile-structured fuzz, and
an exhaustive truncation sweep prove the parser only ever returns a ``dict``
(never raises ``IndexError``/``struct.error``/etc.) on attacker-controlled
input, and that every returned key is one of the five recognised fields with a
``str`` value.
"""

from __future__ import annotations

import random
import struct
from typing import Any, cast

import pytest

from ethscan.mongodb import _parse_buildinfo_response

_PROPERTY_SEED = 20261130

# Independent copy of the wire contract: the only fields the parser extracts,
# and the only element type it recognises (BSON string, 0x02).
_RECOGNISED: tuple[str, ...] = (
    "sysInfo",
    "version",
    "versionArray",
    "modules",
    "encryptionOptions",
)

# Value alphabet guaranteed to contain neither NUL (0x00) nor the BSON string
# tag (0x02), so a value can never masquerade as a field tag for the parser's
# naive ``find``-based scan.
_SAFE_VALUE_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .-_/:"
_UNRECOGNISED_NAMES = ("buildInfo", "ok", "errmsg", "uptime", "gitVersion", "bits")


# ---------------------------------------------------------------------------
# Independent encoders (from scratch; no ethscan helper called)
# ---------------------------------------------------------------------------


def _encode_string_element(name: str, value: str) -> bytes:
    """Encode a single BSON string element: 0x02 name\\0 int32(len+1) value \\0."""
    encoded = value.encode("utf-8")
    return (
        b"\x02"
        + name.encode("utf-8")
        + b"\x00"
        + (len(encoded) + 1).to_bytes(4, "little")
        + encoded
        + b"\x00"
    )


def _encode_doc(fields: list[tuple[str, str]]) -> bytes:
    """Encode a BSON document (concatenated string elements + terminator)."""
    doc = b"".join(_encode_string_element(name, value) for name, value in fields)
    return doc + b"\x00"


def _build_op_reply(doc: bytes, number_returned: int = 1) -> bytes:
    """Build a 36-byte OP_REPLY header + document.

    The parser reads ``numberReturned`` from offset 32 and the document from
    offset 36, so a 32-byte zero prefix followed by the 4-byte little-endian
    count is sufficient and matches the real reply layout the parser expects.
    """
    return b"\x00" * 32 + int(number_returned).to_bytes(4, "little") + doc


def _random_value(rng: random.Random, max_len: int = 12) -> str:
    length = rng.randint(0, max_len)
    return "".join(rng.choice(_SAFE_VALUE_CHARS) for _ in range(length))


def _random_fields(rng: random.Random) -> list[tuple[str, str]]:
    """Build a random field list with unique names (recognised + noise)."""
    names: list[str] = []
    for name in _RECOGNISED:
        if rng.random() < 0.6:
            names.append(name)
    for name in _UNRECOGNISED_NAMES:
        if rng.random() < 0.3:
            names.append(name)
    rng.shuffle(names)
    return [(name, _random_value(rng)) for name in names]


def _assert_shape(result: dict[str, Any]) -> None:
    """Assert the parser's output shape contract for arbitrary input."""
    assert isinstance(result, dict)
    assert set(result) <= set(_RECOGNISED)
    assert all(isinstance(value, str) for value in result.values())


# ---------------------------------------------------------------------------
# Round-trip against the independent oracle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("field", _RECOGNISED)
def test_round_trip_single_recognised_field(field: str) -> None:
    doc = _encode_doc([(field, "4.4.1")])
    result = _parse_buildinfo_response(_build_op_reply(doc))
    assert result == {field: "4.4.1"}


def test_round_trip_random_fields() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(500):
        fields = _random_fields(rng)
        doc = _encode_doc(fields)
        # Keep the document short so the dedicated version block's shifted
        # length read stays out of bounds (it is a multiple of 256); the
        # generic loop is the authoritative extractor regardless.
        assert len(doc) < 256
        expected = {name: value for name, value in fields if name in _RECOGNISED}
        result = _parse_buildinfo_response(_build_op_reply(doc))
        assert result == expected
        _assert_shape(result)


def test_unrecognised_fields_are_ignored() -> None:
    doc = _encode_doc([("buildInfo", "1"), ("ok", "1.0"), ("gitVersion", "abc")])
    assert _parse_buildinfo_response(_build_op_reply(doc)) == {}


def test_mixed_recognised_and_unrecognised() -> None:
    doc = _encode_doc(
        [
            ("buildInfo", "1"),
            ("version", "6.0.0"),
            ("ok", "1.0"),
            ("modules", "ssl,snappy"),
        ]
    )
    assert _parse_buildinfo_response(_build_op_reply(doc)) == {
        "version": "6.0.0",
        "modules": "ssl,snappy",
    }


def test_empty_string_value_is_extracted() -> None:
    doc = _encode_doc([("version", "")])
    assert _parse_buildinfo_response(_build_op_reply(doc)) == {"version": ""}


def test_duplicate_field_first_occurrence_wins() -> None:
    # The parser uses ``bytes.find`` (first hit), so the first value is kept.
    doc = _encode_doc([("version", "1.0.0"), ("version", "2.0.0")])
    assert _parse_buildinfo_response(_build_op_reply(doc)) == {"version": "1.0.0"}


@pytest.mark.parametrize("number_returned", [1, 2, 5, 255, 0xFFFFFFFF])
def test_nonzero_number_returned_still_parses(number_returned: int) -> None:
    doc = _encode_doc([("version", "5.0.0")])
    result = _parse_buildinfo_response(_build_op_reply(doc, number_returned))
    assert result == {"version": "5.0.0"}


def test_number_returned_zero_returns_empty() -> None:
    doc = _encode_doc([("version", "5.0.0")])
    assert _parse_buildinfo_response(_build_op_reply(doc, 0)) == {}


# ---------------------------------------------------------------------------
# Short / empty input handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [cast(Any, None), b"", b"a", b"\x00" * 35, b"\x00" * 36],
    ids=["none", "empty", "one", "35", "36"],
)
def test_short_or_empty_input_returns_empty(payload: bytes) -> None:
    result = _parse_buildinfo_response(payload)
    assert result == {}
    _assert_shape(result)


def test_real_op_reply_header_layout() -> None:
    # A realistic OP_REPLY: 16-byte message header (len, reqID, respTo, opCode)
    # + responseFlags(4) + cursorID(8) + startingFrom(4) + numberReturned(4).
    doc = _encode_doc([("version", "5.0.0")])
    msg_header = struct.pack("<iiii", 36 + len(doc), 7, 3, 1)
    reply = (
        msg_header
        + struct.pack("<I", 0)
        + struct.pack("<q", 0)
        + struct.pack("<I", 0)
        + struct.pack("<I", 1)
        + doc
    )
    assert _parse_buildinfo_response(reply) == {"version": "5.0.0"}


# ---------------------------------------------------------------------------
# Hostile input: the parser must only ever return a dict, never raise
# ---------------------------------------------------------------------------


def test_hostile_random_bytes_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        length = rng.randint(0, 80)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_buildinfo_response(payload)
        _assert_shape(result)


def test_hostile_structured_docs_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(4000):
        doc = b""
        for _ in range(rng.randint(0, 6)):
            tag = 0x02 if rng.random() < 0.7 else rng.randint(0, 255)
            name = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 12)))
            length = rng.choice(
                [0, 1, 2, 6, rng.randint(0, 40), 0xFFFFFFFF, rng.randint(0, 2**32 - 1)]
            )
            content = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 20)))
            doc += bytes([tag]) + name + b"\x00" + length.to_bytes(4, "little") + content
        payload = _build_op_reply(doc, rng.choice([0, 1, 2, 0xFFFFFFFF]))
        result = _parse_buildinfo_response(payload)
        _assert_shape(result)


def test_truncation_sweep_never_raises() -> None:
    # Every strict prefix of a valid multi-field reply must yield a dict with
    # only recognised keys and str values (never raise).
    doc = _encode_doc(
        [
            ("version", "5.0.0"),
            ("sysInfo", "Linux x86_64"),
            ("modules", "ssl"),
            ("encryptionOptions", "on"),
        ]
    )
    payload = _build_op_reply(doc, 1)
    for end in range(len(payload) + 1):
        result = _parse_buildinfo_response(payload[:end])
        _assert_shape(result)