"""Property tests locking ``ldap`` BER length/TLV/integer primitives.

``_read_length`` / ``_read_tlv`` decode the length and value of untrusted BER
elements read from a (possibly hostile or malformed) LDAP service, and
``_ber_length`` / ``_ber_tlv`` / ``_int_bytes`` encode the request side. An
off-by-one in the short/long length handling, an incomplete-value check that
accepts a truncated element, or a wrong ``next_offset`` could mis-parse a
response, loop, or silently truncate attacker-controlled data. The existing
``test_ldap*`` tests only exercise a handful of fixed examples, so a regression
in length arithmetic or boundary consumption would still pass them.

These tests use an *independent* BER encoder built from scratch (it does not
call any ``ethscan`` helper): a random element is encoded, then the reader must
reproduce exactly ``(tag, content)`` and report ``next_offset == len(encoded)``.
Further invariants are checked: trailing bytes after a complete TLV are left
unconsumed, every strict prefix of a single definite-length TLV is rejected with
``ValueError``, and hostile random bytes never raise anything other than
``ValueError`` (or return a valid tuple).
"""

from __future__ import annotations

import random

import pytest

from ethscan.ldap import (
    _ber_length,
    _ber_tlv,
    _int_bytes,
    _read_length,
    _read_tlv,
)

_PROPERTY_SEED = 20261130


def _oracle_ber_length(length: int) -> bytes:
    """Encode a definite-form BER length from scratch."""
    if length < 0x80:
        return bytes([length])
    octets: list[int] = []
    value = length
    while value > 0:
        octets.append(value & 0xFF)
        value >>= 8
    octets.reverse()
    return bytes([0x80 | len(octets)]) + bytes(octets)


def _oracle_ber_tlv(tag: int, content: bytes) -> bytes:
    """Encode one BER TLV (definite length) from scratch."""
    return bytes([tag]) + _oracle_ber_length(len(content)) + content


def _oracle_int_bytes(value: int) -> bytes:
    """Encode a non-negative integer as a minimal BER INTEGER value."""
    if value == 0:
        return b"\x00"
    octets: list[int] = []
    while value > 0:
        octets.append(value & 0xFF)
        value >>= 8
    octets.reverse()
    if octets[0] & 0x80:
        octets.insert(0, 0x00)
    return bytes(octets)


def _rand_length(rng: random.Random) -> int:
    return rng.choice(
        [
            0,
            1,
            2,
            127,
            128,
            129,
            255,
            256,
            300,
            0xFFFF,
            0x10000,
            0xFFFFFF,
            0x1000000,
            0xFFFFFFFF,
            rng.randint(0, 0xFFFFFFFF),
        ]
    )


def test_ber_length_matches_encoder_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        length = _rand_length(rng)
        encoded = _ber_length(length)
        assert encoded == _oracle_ber_length(length)
        assert _read_length(encoded, 0) == (length, len(encoded))


def test_read_length_consumes_exact_prefix() -> None:
    # A complete length followed by trailing bytes must consume only the length.
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        length = _rand_length(rng)
        encoded = _ber_length(length)
        data = encoded + b"\xde\xad\xbe\xef"
        assert _read_length(data, 0) == (length, len(encoded))


def test_read_length_truncated_raises() -> None:
    # Every strict prefix of a long-form length is an incomplete length.
    rng = random.Random(_PROPERTY_SEED + 2)
    checked = 0
    for _ in range(2000):
        length = rng.randint(0x80, 0xFFFFFFFF)
        encoded = _ber_length(length)
        if len(encoded) < 2:
            continue
        for cut in range(1, len(encoded)):
            with pytest.raises(ValueError):
                _read_length(encoded[:cut], 0)
        checked += 1
    assert checked > 0


def test_ber_tlv_roundtrip_matches_encoder_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(5000):
        tag = rng.randint(0, 255)
        content = bytes(rng.randint(0, 255) for _ in range(_rand_length(rng) % 64))
        data = _ber_tlv(tag, content)
        assert data == _oracle_ber_tlv(tag, content)
        parsed_tag, parsed_content, offset = _read_tlv(data, 0)
        assert parsed_tag == tag
        assert parsed_content == content
        assert offset == len(data)


def test_read_tlv_consumes_exact_prefix() -> None:
    # A complete TLV followed by trailing bytes must consume only the first TLV.
    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(3000):
        tag1 = rng.randint(0, 255)
        value1 = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 40)))
        tag2 = rng.randint(0, 255)
        value2 = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 40)))
        first = _ber_tlv(tag1, value1)
        data = first + _ber_tlv(tag2, value2)
        parsed_tag, parsed_value, offset = _read_tlv(data, 0)
        assert parsed_tag == tag1
        assert parsed_value == value1
        assert offset == len(first)


def test_read_tlv_truncated_raises() -> None:
    # Every strict prefix of a single definite-length TLV is an incomplete TLV.
    rng = random.Random(_PROPERTY_SEED + 5)
    checked = 0
    for _ in range(2000):
        tag = rng.randint(0, 255)
        value = bytes(rng.randint(0, 255) for _ in range(rng.randint(1, 40)))
        data = _ber_tlv(tag, value)
        for cut in range(1, len(data)):
            with pytest.raises(ValueError):
                _read_tlv(data[:cut], 0)
        checked += 1
    assert checked > 0


def test_int_bytes_matches_encoder_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 6)
    values = [0, 1, 127, 128, 255, 256, 0x7FFF, 0x8000, 0xFFFFFFFF]
    values += [rng.randint(0, 0xFFFFFFFF) for _ in range(3000)]
    for value in values:
        encoded = _int_bytes(value)
        assert encoded == _oracle_int_bytes(value)
        # The encoded INTEGER is non-negative (sign bit clear) and minimal: a
        # leading 0x00 appears only when the following byte has its high bit set.
        assert encoded[0] & 0x80 == 0
        if len(encoded) > 1 and encoded[0] == 0x00:
            assert encoded[1] & 0x80 != 0


def test_read_length_known_vectors() -> None:
    assert _read_length(b"\x00", 0) == (0, 1)
    assert _read_length(b"\x7f", 0) == (127, 1)
    # Long form: 0x81 0x80 -> 128 bytes.
    assert _read_length(b"\x81\x80", 0) == (128, 2)
    # Indefinite length (0x80) is rejected.
    with pytest.raises(ValueError):
        _read_length(b"\x80", 0)
    # Unsupported long form (count > 4) is rejected.
    with pytest.raises(ValueError):
        _read_length(b"\x85\x00\x00\x00\x00\x00", 0)
    # Missing length byte is rejected.
    with pytest.raises(ValueError):
        _read_length(b"", 0)
    # Truncated long-form length is rejected.
    with pytest.raises(ValueError):
        _read_length(b"\x82\x01", 0)


def test_read_tlv_known_vectors() -> None:
    assert _read_tlv(b"\x04\x03abc", 0) == (0x04, b"abc", 5)
    long_value = bytes(128)
    long_data = b"\x04\x81\x80" + long_value
    assert _read_tlv(long_data, 0) == (0x04, long_value, len(long_data))
    # Content shorter than the declared length is rejected.
    with pytest.raises(ValueError):
        _read_tlv(b"\x04\x05abc", 0)
    # Empty input is rejected.
    with pytest.raises(ValueError):
        _read_tlv(b"", 0)


def test_ber_readers_never_raise_on_hostile_bytes() -> None:
    # Random bytes must either parse or raise ValueError, never another type.
    rng = random.Random(_PROPERTY_SEED + 7)
    for _ in range(20000):
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 12)))
        try:
            _read_length(data, 0)
        except ValueError:
            pass
        try:
            _read_tlv(data, 0)
        except ValueError:
            pass