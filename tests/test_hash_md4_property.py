"""Property tests locking the ``hash`` pure MD4 / HMAC primitives.

``_rol32`` rotates a 32-bit integer left by ``shift`` bits (masked to 32
bits); it backs the pure-Python RFC 1320 MD4 in ``_md4_digest``. ``_md4_hmac``
is the RFC 2104 HMAC-MD4 construction over that digest and ``_hmac_hex`` is the
hex HMAC dispatcher used for peppered hashing (MD4 via the pure-Python path,
the hashlib-backed algorithms via :mod:`hmac`, and ``ntlm`` / unknown names
rejected with ``ValueError``).

The existing ``test_hash*`` tests exercise the public ``run_hash`` /
``run_check`` / ``_compute_*`` entry points end to end, but they never call
these three helpers directly, so a regression in the exact contract (a wrong
rotation direction, a missing 32-bit mask, an HMAC block-size or padding bug,
or a dispatch that silently accepts ``ntlm``) could still pass them. These
tests use an *independent* from-scratch oracle (none call the production
helpers) plus a seeded hostile-shape fuzz and a never-raise sweep.
"""

from __future__ import annotations

import hmac
import random
import struct

from typing import Any

import pytest

from ethscan.hash import _hmac_hex, _md4_hmac, _rol32

_PROPERTY_SEED = 20261202

_MD4_MASK = 0xFFFFFFFF


# ---------------------------------------------------------------------------
# Independent from-scratch MD4 (RFC 1320) and HMAC-MD4 (RFC 2104) oracles.
# Written separately from the production code and validated against the
# published RFC 1320 test vectors below; never calls the production helpers.
# ---------------------------------------------------------------------------


def _oracle_rol32(value: int, shift: int) -> int:
    """Independent oracle for ``_rol32`` via 32-bit binary-string rotation."""
    bits = format(value & _MD4_MASK, "032b")
    shift %= 32
    rotated = bits[shift:] + bits[:shift]
    return int(rotated, 2)


def _oracle_md4_digest(data: bytes) -> bytes:
    """Independent RFC 1320 MD4 digest."""
    message = bytearray(data)
    bit_length = (len(data) * 8) & 0xFFFFFFFFFFFFFFFF
    message.append(0x80)
    while len(message) % 64 != 56:
        message.append(0)
    message += struct.pack("<Q", bit_length)

    def rol32(v: int, s: int) -> int:
        v &= _MD4_MASK
        return ((v << s) | (v >> (32 - s))) & _MD4_MASK

    a0, b0, c0, d0 = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    for offset in range(0, len(message), 64):
        words = struct.unpack("<16I", message[offset : offset + 64])
        a, b, c, d = a0, b0, c0, d0
        for i in range(0, 16, 4):
            a = rol32((a + ((b & c) | (~b & d)) + words[i]) & _MD4_MASK, 3)
            d = rol32((d + ((a & b) | (~a & c)) + words[i + 1]) & _MD4_MASK, 7)
            c = rol32((c + ((d & a) | (~d & b)) + words[i + 2]) & _MD4_MASK, 11)
            b = rol32((b + ((c & d) | (~c & a)) + words[i + 3]) & _MD4_MASK, 19)
        for i in range(4):
            a = rol32((a + ((b & c) | (b & d) | (c & d)) + words[i] + 0x5A827999) & _MD4_MASK, 3)
            d = rol32((d + ((a & b) | (a & c) | (b & c)) + words[i + 4] + 0x5A827999) & _MD4_MASK, 5)
            c = rol32((c + ((d & a) | (d & b) | (a & b)) + words[i + 8] + 0x5A827999) & _MD4_MASK, 9)
            b = rol32((b + ((c & d) | (c & a) | (d & a)) + words[i + 12] + 0x5A827999) & _MD4_MASK, 13)
        for i in (0, 2, 1, 3):
            a = rol32((a + (b ^ c ^ d) + words[i] + 0x6ED9EBA1) & _MD4_MASK, 3)
            d = rol32((d + (a ^ b ^ c) + words[i + 8] + 0x6ED9EBA1) & _MD4_MASK, 9)
            c = rol32((c + (d ^ a ^ b) + words[i + 4] + 0x6ED9EBA1) & _MD4_MASK, 11)
            b = rol32((b + (c ^ d ^ a) + words[i + 12] + 0x6ED9EBA1) & _MD4_MASK, 15)
        a0 = (a0 + a) & _MD4_MASK
        b0 = (b0 + b) & _MD4_MASK
        c0 = (c0 + c) & _MD4_MASK
        d0 = (d0 + d) & _MD4_MASK
    return struct.pack("<4I", a0, b0, c0, d0)


def _oracle_md4_hmac(key: bytes, message: bytes) -> bytes:
    """Independent RFC 2104 HMAC-MD4."""
    block_size = 64
    if len(key) > block_size:
        key = _oracle_md4_digest(key)
    padded = key.ljust(block_size, b"\0")
    inner = _oracle_md4_digest(bytes(byte ^ 0x36 for byte in padded) + message)
    return _oracle_md4_digest(bytes(byte ^ 0x5C for byte in padded) + inner)


# Published RFC 1320 test vectors (used to anchor the from-scratch oracle).
_RFC1320_VECTORS: list[tuple[bytes, str]] = [
    (b"", "31d6cfe0d16ae931b73c59d7e0c089c0"),
    (b"a", "bde52cb31de33e46245e05fbdbd6fb24"),
    (b"abc", "a448017aaf21d8525fc10ae87aa6729d"),
    (b"message digest", "d9130a8164549fe818874806e1c7014b"),
    (b"abcdefghijklmnopqrstuvwxyz", "d79e1c308aa5bbcdeea8ed63df412da9"),
    (
        b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
        "043f8582f241db351ce627e153e7f0e4",
    ),
    (
        b"12345678901234567890123456789012345678901234567890123456789012345678901234567890",
        "e33b4ddc9c38f2199c3e7b164fcc0536",
    ),
]


def test_oracle_md4_matches_rfc1320_vectors() -> None:
    for data, expected_hex in _RFC1320_VECTORS:
        assert _oracle_md4_digest(data).hex() == expected_hex


# ---------------------------------------------------------------------------
# _rol32
# ---------------------------------------------------------------------------

_ROL32_SPEC_VECTORS: list[tuple[int, int, int]] = [
    (0x00000000, 0, 0x00000000),
    (0x00000000, 7, 0x00000000),
    (0xFFFFFFFF, 0, 0xFFFFFFFF),
    (0xFFFFFFFF, 13, 0xFFFFFFFF),
    (0x00000001, 0, 0x00000001),
    (0x00000001, 1, 0x00000002),
    (0x00000001, 31, 0x80000000),
    (0x80000000, 1, 0x00000001),
    (0x80000000, 31, 0x40000000),
    (0x12345678, 8, 0x34567812),
    (0x12345678, 16, 0x56781234),
    (0x12345678, 24, 0x78123456),
    (0xDEADBEEF, 4, 0xEADBEEFD),
    (0xDEADBEEF, 32, 0xDEADBEEF),
]


@pytest.mark.parametrize(("value", "shift", "expected"), _ROL32_SPEC_VECTORS)
def test_rol32_spec(value: int, shift: int, expected: int) -> None:
    assert _rol32(value, shift) == expected
    assert _oracle_rol32(value, shift) == expected


def test_rol32_masks_to_32_bits() -> None:
    for value in (0, 1, 0xFFFFFFFF, 0x12345678, 0xDEADBEEF):
        for shift in range(32):
            result = _rol32(value, shift)
            assert type(result) is int
            assert result == _oracle_rol32(value, shift)
            assert 0 <= result <= _MD4_MASK


def test_rol32_identity_shifts() -> None:
    for value in (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x12345678):
        assert _rol32(value, 0) == value & _MD4_MASK
        assert _rol32(value, 32) == value & _MD4_MASK


def test_rol32_rejects_shift_above_32() -> None:
    # The rotation amount is only defined for 0..32; a larger shift makes the
    # right-shift count negative and raises rather than silently wrapping.
    with pytest.raises(ValueError):
        _rol32(0x12345678, 33)


def test_rol32_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        value = rng.getrandbits(32)
        shift = rng.randint(0, 32)
        assert _rol32(value, shift) == _oracle_rol32(value, shift)


# ---------------------------------------------------------------------------
# _md4_hmac
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("key", "message"),
    [
        (b"", b""),
        (b"k", b"m"),
        (b"key", b"The quick brown fox jumps over the lazy dog"),
        (b"\x00" * 64, b"data"),
        (b"x" * 65, b"long key path"),
        (b"x" * 200, b""),
    ],
)
def test_md4_hmac_matches_oracle(key: bytes, message: bytes) -> None:
    result = _md4_hmac(key, message)
    oracle = _oracle_md4_hmac(key, message)
    assert type(result) is bytes
    assert len(result) == 16
    assert result == oracle


def test_md4_hmac_key_longer_than_block_is_hashed() -> None:
    # A key longer than the 64-byte block must be replaced by its digest; the
    # oracle performs the same step, so equality proves the branch is taken.
    key = b"k" * 100
    assert _md4_hmac(key, b"msg") == _oracle_md4_hmac(key, b"msg")
    # And it must differ from naively padding the long key (which would not
    # match the RFC construction).
    assert _md4_hmac(key, b"msg") != _md4_hmac(key.ljust(64, b"\0")[:64], b"msg")


def test_md4_hmac_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        key = bytes(rng.randrange(256) for _ in range(rng.randint(0, 90)))
        message = bytes(rng.randrange(256) for _ in range(rng.randint(0, 90)))
        assert _md4_hmac(key, message) == _oracle_md4_hmac(key, message)


# ---------------------------------------------------------------------------
# _hmac_hex dispatch
# ---------------------------------------------------------------------------

_HMAC_HEX_HASHLIB = [("md5", "md5"), ("sha1", "sha1"), ("sha256", "sha256"), ("sha512", "sha512")]


@pytest.mark.parametrize(("algorithm", "name"), _HMAC_HEX_HASHLIB)
def test_hmac_hex_hashlib_matches_stdlib(algorithm: str, name: str) -> None:
    key, message = "pepper", "password"
    result = _hmac_hex(algorithm, key, message)
    expected = hmac.new(key.encode("utf-8"), message.encode("utf-8"), name).hexdigest()
    assert result == expected


def test_hmac_hex_md4_matches_oracle() -> None:
    key, message = "pepper", "password"
    result = _hmac_hex("md4", key, message)
    expected = _oracle_md4_hmac(key.encode("utf-8"), message.encode("utf-8")).hex()
    assert result == expected


@pytest.mark.parametrize("algorithm", ["ntlm", "bogus", "", "MD4 ", "sha-1"])
def test_hmac_hex_rejects_unsupported(algorithm: str) -> None:
    with pytest.raises(ValueError):
        _hmac_hex(algorithm, "k", "m")


def test_hmac_hex_returns_lowercase_hex_of_correct_length() -> None:
    for algorithm, _ in _HMAC_HEX_HASHLIB + [("md4", "md4")]:
        digest = _hmac_hex(algorithm, "key", "message")
        assert type(digest) is str
        assert len(digest) == len(bytes.fromhex(digest)) * 2
        assert digest == digest.lower()


def test_hmac_hex_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    algorithms = [name for name, _ in _HMAC_HEX_HASHLIB] + ["md4"]
    for _ in range(2000):
        algorithm = rng.choice(algorithms)
        key = "".join(rng.choice("ab01") for _ in range(rng.randint(0, 20)))
        message = "".join(rng.choice("ab01") for _ in range(rng.randint(0, 20)))
        result = _hmac_hex(algorithm, key, message)
        if algorithm == "md4":
            expected = _oracle_md4_hmac(key.encode("utf-8"), message.encode("utf-8")).hex()
        else:
            expected = hmac.new(key.encode("utf-8"), message.encode("utf-8"), algorithm).hexdigest()
        assert result == expected


# ---------------------------------------------------------------------------
# Never-raise sweep over arbitrary shapes
# ---------------------------------------------------------------------------

_HOSTILE_BYTES: list[Any] = [
    b"",
    b"\x00",
    b"\xff" * 8,
    bytes(range(256)),
    b"k" * 64,
    b"k" * 65,
    b"message digest",
]


def test_md4_hmac_never_raises_on_arbitrary_bytes() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(3000):
        key = rng.choice(_HOSTILE_BYTES) if rng.random() < 0.5 else bytes(
            rng.randrange(256) for _ in range(rng.randint(0, 70))
        )
        message = rng.choice(_HOSTILE_BYTES) if rng.random() < 0.5 else bytes(
            rng.randrange(256) for _ in range(rng.randint(0, 70))
        )
        result = _md4_hmac(key, message)
        assert type(result) is bytes
        assert len(result) == 16
        # The exact operations the callers perform must not raise.
        result.hex()


def test_hmac_hex_never_raises_on_supported_algorithms() -> None:
    rng = random.Random(_PROPERTY_SEED + 4)
    algorithms = [name for name, _ in _HMAC_HEX_HASHLIB] + ["md4"]
    for _ in range(3000):
        algorithm = rng.choice(algorithms)
        key = "".join(rng.choice("ab01 \t") for _ in range(rng.randint(0, 24)))
        message = "".join(rng.choice("ab01 \t") for _ in range(rng.randint(0, 24)))
        digest = _hmac_hex(algorithm, key, message)
        assert type(digest) is str
        bytes.fromhex(digest)