"""Property tests for ``ethscan.mongodb._build_mongodb_message``.

``_build_mongodb_message`` (mongodb.py:110) is a pure binary builder: it frames
an arbitrary payload with the 16-byte MongoDB Wire Protocol message header and
concatenates the payload. The header layout is::

    int32  messageLength;  // total message size, including this header
    int32  requestID;      // identifier for this message
    int32  responseTo;     // requestID from the corresponding request
    int32  opcode;         // request type

The existing ``test_mongodb*`` tests only exercise the buildInfo request
end-to-end; a regression in the header framing (field order, byte order, or the
``messageLength`` arithmetic) would still pass them.

These tests use an *independent* from-scratch oracle (``struct.pack`` with the
documented little-endian layout, never calling the production helper) to lock
the exact contract:

- Spec vectors: known ``(request_id, response_to, opcode, data)`` -> exact bytes.
- ``bytes`` type guarantee (never ``bytearray``/``str``/``None``).
- Header field agreement with the independent oracle over a seeded fuzz.
- ``messageLength`` always equals ``16 + len(data)`` and the total length.
- ``data`` is preserved verbatim as the trailing bytes (suffix identity).
- Idempotence / determinism: identical inputs -> identical bytes.
- Input non-mutation: the caller's ``data`` byte string is unchanged.
"""

from __future__ import annotations

import random
import struct

import pytest

from ethscan.mongodb import _build_mongodb_message

_PROPERTY_SEED = 20261203

# The MongoDB Wire Protocol header is exactly 16 bytes (four little-endian int32).
_HEADER_SIZE = 16


# ---------------------------------------------------------------------------
# Independent oracle (from scratch; never calls _build_mongodb_message)
# ---------------------------------------------------------------------------


def _oracle_build(
    request_id: int, response_to: int, opcode: int, data: bytes
) -> bytes:
    """Ground truth: 16-byte little-endian header + payload."""
    message_length = _HEADER_SIZE + len(data)
    header = struct.pack(
        "<IIII", message_length, request_id, response_to, opcode
    )
    return header + data


# ---------------------------------------------------------------------------
# Spec vectors (curated)
# ---------------------------------------------------------------------------

# (request_id, response_to, opcode, data, expected_hex)
_SPEC_VECTORS: list[tuple[int, int, int, bytes, str]] = [
    (
        1,
        0,
        2004,
        b"",
        "10000000" "01000000" "00000000" "d4070000",
    ),
    (
        1,
        0,
        2004,
        b"\x00\x00\x00\x00admin.$cmd\x00",
        "1f000000" "01000000" "00000000" "d4070000"
        "00000000" "61646d696e2e24636d6400",
    ),
    (
        0,
        0,
        0,
        b"",
        "10000000" "00000000" "00000000" "00000000",
    ),
    (
        0xFFFFFFFF,
        0xFFFFFFFF,
        0xFFFFFFFF,
        b"\xff\xff\xff\xff",
        "14000000" "ffffffff" "ffffffff" "ffffffff" "ffffffff",
    ),
    (
        7,
        3,
        1,
        b"abc",
        "13000000" "07000000" "03000000" "01000000" "616263",
    ),
]


@pytest.mark.parametrize(
    "request_id,response_to,opcode,data,expected_hex",
    _SPEC_VECTORS,
    ids=["buildinfo-empty", "buildinfo-query", "zeros", "max-ints", "small"],
)
def test_spec_vectors(
    request_id: int, response_to: int, opcode: int, data: bytes, expected_hex: str
) -> None:
    result = _build_mongodb_message(request_id, response_to, opcode, data)
    assert isinstance(result, bytes)
    assert result.hex() == expected_hex


# ---------------------------------------------------------------------------
# Type + structural guarantees
# ---------------------------------------------------------------------------


def test_returns_bytes_type() -> None:
    result = _build_mongodb_message(1, 0, 2004, b"payload")
    assert type(result) is bytes


def test_total_length_is_header_plus_data() -> None:
    for data in (b"", b"a", b"abc", bytes(range(64))):
        result = _build_mongodb_message(1, 2, 3, data)
        assert len(result) == _HEADER_SIZE + len(data)


def test_message_length_field_matches_total() -> None:
    # The first 4 bytes (little-endian) must equal the total message length.
    for data in (b"", b"x", b"hello world", bytes(range(100))):
        result = _build_mongodb_message(42, 0, 2004, data)
        (message_length,) = struct.unpack("<I", result[0:4])
        assert message_length == len(result) == _HEADER_SIZE + len(data)


def test_data_preserved_verbatim_as_suffix() -> None:
    for data in (b"", b"\x00\x01\x02", b"admin.$cmd\x00", bytes(range(32))):
        result = _build_mongodb_message(1, 0, 2004, data)
        assert result[_HEADER_SIZE:] == data


def test_input_data_not_mutated() -> None:
    data = bytearray(b"original-payload")
    snapshot = bytes(data)
    _build_mongodb_message(1, 0, 2004, bytes(data))  # type: ignore[arg-type]
    assert bytes(data) == snapshot


def test_deterministic() -> None:
    a = _build_mongodb_message(9, 8, 2004, b"determinism")
    b = _build_mongodb_message(9, 8, 2004, b"determinism")
    assert a == b


# ---------------------------------------------------------------------------
# Agreement with the independent oracle over a seeded fuzz
# ---------------------------------------------------------------------------


def test_matches_oracle_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        request_id = rng.randint(0, 0xFFFFFFFF)
        response_to = rng.randint(0, 0xFFFFFFFF)
        opcode = rng.randint(0, 0xFFFFFFFF)
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 48)))
        result = _build_mongodb_message(request_id, response_to, opcode, data)
        assert result == _oracle_build(request_id, response_to, opcode, data)


def test_header_fields_match_oracle_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        request_id = rng.randint(0, 0xFFFFFFFF)
        response_to = rng.randint(0, 0xFFFFFFFF)
        opcode = rng.randint(0, 0xFFFFFFFF)
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 24)))
        result = _build_mongodb_message(request_id, response_to, opcode, data)
        (message_length, rid, rto, op) = struct.unpack("<IIII", result[:16])
        assert message_length == _HEADER_SIZE + len(data)
        assert rid == request_id
        assert rto == response_to
        assert op == opcode


# ---------------------------------------------------------------------------
# Boundary values for the int32 fields
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [0, 1, 0x7FFFFFFF, 0xFFFFFFFF],
    ids=["zero", "one", "max-signed", "max-unsigned"],
)
def test_int32_boundaries_round_trip(value: int) -> None:
    result = _build_mongodb_message(value, value, value, b"")
    _, rid, rto, op = struct.unpack("<IIII", result[:16])
    assert rid == value
    assert rto == value
    assert op == value


# ---------------------------------------------------------------------------
# Never-raise sweep on arbitrary payloads (framing must be total)
# ---------------------------------------------------------------------------


def test_never_raises_on_arbitrary_payloads() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(3000):
        request_id = rng.randint(0, 0xFFFFFFFF)
        response_to = rng.randint(0, 0xFFFFFFFF)
        opcode = rng.randint(0, 0xFFFFFFFF)
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 128)))
        result = _build_mongodb_message(request_id, response_to, opcode, data)
        assert isinstance(result, bytes)
        assert len(result) == _HEADER_SIZE + len(data)
        assert result[_HEADER_SIZE:] == data


def test_empty_payload_is_just_header() -> None:
    result = _build_mongodb_message(1, 0, 2004, b"")
    assert len(result) == _HEADER_SIZE
    assert result == _oracle_build(1, 0, 2004, b"")


def test_large_payload_length_field() -> None:
    data = b"\x00" * 100_000
    result = _build_mongodb_message(1, 0, 2004, data)
    (message_length,) = struct.unpack("<I", result[0:4])
    assert message_length == _HEADER_SIZE + len(data) == len(result)