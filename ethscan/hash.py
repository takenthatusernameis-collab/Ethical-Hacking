"""Password hash generation module for ethscan.

Generates cryptographic hashes for passwords using the stdlib ``hashlib``
module. Supports MD5, SHA-1, SHA-256, SHA-512, NTLM, and MD4. MD4 is not
exposed by every OpenSSL build, so a small, self-contained RFC 1320
implementation is used for MD4 (and therefore NTLM) when hashlib cannot
provide it. Fully offline and stdlib-only.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import string
import struct

from collections.abc import Mapping
from typing import TypedDict

from ethscan.fileio import read_lines, csv_writer

# Algorithms supported natively by hashlib on this platform.
# Maps canonical key -> hashlib algorithm name.
_HASHLIB_ALGORITHMS = {
    "md5": "md5",
    "sha1": "sha1",
    "sha224": "sha224",
    "sha256": "sha256",
    "sha384": "sha384",
    "sha512": "sha512",
    "sha3_224": "sha3_224",
    "sha3_256": "sha3_256",
    "sha3_384": "sha3_384",
    "sha3_512": "sha3_512",
    "blake2s": "blake2s",
    "blake2b": "blake2b",
}

# Alias map: input key -> canonical key.
_ALIASES = {
    "sha-1": "sha1",
    "sha-224": "sha224",
    "sha-256": "sha256",
    "sha-384": "sha384",
    "sha-512": "sha512",
    "sha3-224": "sha3_224",
    "sha3-256": "sha3_256",
    "sha3-384": "sha3_384",
    "sha3-512": "sha3_512",
    "blake2-s": "blake2s",
    "blake2-b": "blake2b",
}

# MD4 is only available natively when OpenSSL exposes it (some builds
# disable it). When it is, register it for HMAC/PBKDF2; hashing itself always
# works because ``_md4_digest`` is a self-contained RFC 1320 implementation.
try:
    hashlib.new("md4")
    _HASHLIB_ALGORITHMS["md4"] = "md4"  # pragma: no cover - platform dependent
except (ValueError, TypeError):
    pass

MD4_AVAILABLE = True

_MD4_MASK = 0xFFFFFFFF

# PBKDF2 iteration ceiling. The hashlib path is C-accelerated (~0.4s at
# 1M iterations), while the pure-Python MD4 fallback costs roughly 90us per
# iteration (~9s at 100k), so that path needs a much lower ceiling.
_MAX_PBKDF2_ITERATIONS = 1_000_000
_MAX_PBKDF2_ITERATIONS_PURE_PYTHON = 100_000


def _rol32(value: int, shift: int) -> int:
    """Rotate a 32-bit integer left by ``shift`` bits."""
    return ((value << shift) | (value >> (32 - shift))) & _MD4_MASK


def _md4_digest(data: bytes) -> bytes:
    """Return the raw RFC 1320 MD4 digest of ``data``.

    Pure Python so that MD4 (and NTLM, which is MD4 over UTF-16LE) works on
    OpenSSL builds that do not expose MD4 through ``hashlib``.
    """
    message = bytearray(data)
    bit_length = (len(data) * 8) & 0xFFFFFFFFFFFFFFFF
    message.append(0x80)
    while len(message) % 64 != 56:
        message.append(0)
    message += struct.pack("<Q", bit_length)

    a0, b0, c0, d0 = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    for offset in range(0, len(message), 64):
        words = struct.unpack("<16I", message[offset : offset + 64])
        a, b, c, d = a0, b0, c0, d0
        # Round 1: F(b, c, d) = (b & c) | (~b & d)
        for i in range(0, 16, 4):
            a = _rol32((a + ((b & c) | (~b & d)) + words[i]) & _MD4_MASK, 3)
            d = _rol32((d + ((a & b) | (~a & c)) + words[i + 1]) & _MD4_MASK, 7)
            c = _rol32((c + ((d & a) | (~d & b)) + words[i + 2]) & _MD4_MASK, 11)
            b = _rol32((b + ((c & d) | (~c & a)) + words[i + 3]) & _MD4_MASK, 19)
        # Round 2: G(b, c, d) = (b & c) | (b & d) | (c & d)
        for i in range(4):
            a = _rol32(
                (a + ((b & c) | (b & d) | (c & d)) + words[i] + 0x5A827999)
                & _MD4_MASK,
                3,
            )
            d = _rol32(
                (d + ((a & b) | (a & c) | (b & c)) + words[i + 4] + 0x5A827999)
                & _MD4_MASK,
                5,
            )
            c = _rol32(
                (c + ((d & a) | (d & b) | (a & b)) + words[i + 8] + 0x5A827999)
                & _MD4_MASK,
                9,
            )
            b = _rol32(
                (b + ((c & d) | (c & a) | (d & a)) + words[i + 12] + 0x5A827999)
                & _MD4_MASK,
                13,
            )
        # Round 3: H(b, c, d) = b ^ c ^ d
        for i in (0, 2, 1, 3):
            a = _rol32((a + (b ^ c ^ d) + words[i] + 0x6ED9EBA1) & _MD4_MASK, 3)
            d = _rol32((d + (a ^ b ^ c) + words[i + 8] + 0x6ED9EBA1) & _MD4_MASK, 9)
            c = _rol32((c + (d ^ a ^ b) + words[i + 4] + 0x6ED9EBA1) & _MD4_MASK, 11)
            b = _rol32((b + (c ^ d ^ a) + words[i + 12] + 0x6ED9EBA1) & _MD4_MASK, 15)
        a0 = (a0 + a) & _MD4_MASK
        b0 = (b0 + b) & _MD4_MASK
        c0 = (c0 + c) & _MD4_MASK
        d0 = (d0 + d) & _MD4_MASK

    return struct.pack("<4I", a0, b0, c0, d0)


def _md4_hmac(key: bytes, message: bytes) -> bytes:
    """Return raw HMAC-MD4 of ``message`` keyed by ``key`` (RFC 2104)."""
    block_size = 64
    if len(key) > block_size:
        key = _md4_digest(key)
    padded = key.ljust(block_size, b"\0")
    inner = _md4_digest(bytes(byte ^ 0x36 for byte in padded) + message)
    return _md4_digest(bytes(byte ^ 0x5C for byte in padded) + inner)


def _md4_hmac_hex(key: bytes, message: bytes) -> str:
    """Return hex HMAC-MD4 of ``message`` keyed by ``key`` (RFC 2104)."""
    return _md4_hmac(key, message).hex()


def _pbkdf2_hmac_md4(password: bytes, salt: bytes, iterations: int, dklen: int = 16) -> bytes:
    """PBKDF2-HMAC-MD4 (RFC 2898) with default dklen 16 (MD4 digest size)."""
    from math import ceil

    hlen = 16  # MD4 digest size
    if dklen > (2**32 - 1) * hlen:
        raise ValueError("dklen too large")
    l = ceil(dklen / hlen)
    result = bytearray()
    for i in range(1, l + 1):
        # U_1 = PRF(P, S || INT(i))
        u = _md4_hmac(password, salt + struct.pack(">I", i))
        t = bytearray(u)
        # U_j = PRF(P, U_{j-1}) for j = 2 to c
        for _ in range(1, iterations):
            u = _md4_hmac(password, u)
            for k in range(hlen):
                t[k] ^= u[k]
        result.extend(t)
    return bytes(result[:dklen])


def _normalize_algorithm(algorithm: str) -> str:
    """Normalize an algorithm name to a canonical lowercase key.

    Args:
        algorithm: Algorithm name (e.g. ``"SHA-256"``, ``"md5"``).

    Returns:
        Canonical lowercase key (e.g. ``"sha256"``).

    Raises:
        ValueError: If the algorithm is not supported.
    """
    key = algorithm.strip().lower().replace("_", "-")
    if key in _ALIASES:
        return _ALIASES[key]
    if key in _HASHLIB_ALGORITHMS:
        return key
    if key == "ntlm":
        return "ntlm"
    if key == "md4":
        return "md4"
    raise ValueError(f"Unsupported algorithm: {algorithm}")  # pragma: no cover - defensive


def _compute_md5(password: str) -> str:
    return hashlib.md5(password.encode("utf-8")).hexdigest()


def _compute_sha1(password: str) -> str:
    return hashlib.sha1(password.encode("utf-8")).hexdigest()


def _compute_sha256(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _compute_sha512(password: str) -> str:
    return hashlib.sha512(password.encode("utf-8")).hexdigest()


def _compute_md4(password: str) -> str:
    return _md4_digest(password.encode("utf-8")).hex()


def _compute_ntlm(password: str) -> str:
    """Compute the NTLM hash of a password.

    NTLM is the MD4 of the UTF-16LE-encoded password.
    """
    return _md4_digest(password.encode("utf-16-le")).hex()


def _compute_sha224(password: str) -> str:
    return hashlib.sha224(password.encode("utf-8")).hexdigest()


def _compute_sha384(password: str) -> str:
    return hashlib.sha384(password.encode("utf-8")).hexdigest()


def _compute_sha3_224(password: str) -> str:
    return hashlib.sha3_224(password.encode("utf-8")).hexdigest()


def _compute_sha3_256(password: str) -> str:
    return hashlib.sha3_256(password.encode("utf-8")).hexdigest()


def _compute_sha3_384(password: str) -> str:
    return hashlib.sha3_384(password.encode("utf-8")).hexdigest()


def _compute_sha3_512(password: str) -> str:
    return hashlib.sha3_512(password.encode("utf-8")).hexdigest()


def _compute_blake2s(password: str) -> str:
    return hashlib.blake2s(password.encode("utf-8")).hexdigest()


def _compute_blake2b(password: str) -> str:
    return hashlib.blake2b(password.encode("utf-8")).hexdigest()


def _compute_hash(password: str, algorithm: str) -> str:
    """Compute the hash for a password using the given canonical algorithm key."""
    if algorithm == "md5":
        return _compute_md5(password)
    if algorithm in ("sha1", "sha-1"):
        return _compute_sha1(password)
    if algorithm in ("sha224", "sha-224"):
        return _compute_sha224(password)
    if algorithm in ("sha256", "sha-256"):
        return _compute_sha256(password)
    if algorithm in ("sha384", "sha-384"):
        return _compute_sha384(password)
    if algorithm in ("sha512", "sha-512"):
        return _compute_sha512(password)
    if algorithm in ("sha3_224", "sha3-224"):
        return _compute_sha3_224(password)
    if algorithm in ("sha3_256", "sha3-256"):
        return _compute_sha3_256(password)
    if algorithm in ("sha3_384", "sha3-384"):
        return _compute_sha3_384(password)
    if algorithm in ("sha3_512", "sha3-512"):
        return _compute_sha3_512(password)
    if algorithm in ("blake2s", "blake2-s"):
        return _compute_blake2s(password)
    if algorithm in ("blake2b", "blake2-b"):
        return _compute_blake2b(password)
    if algorithm == "md4":
        return _compute_md4(password)
    if algorithm == "ntlm":
        return _compute_ntlm(password)
    raise ValueError(f"Unsupported algorithm: {algorithm}")


def _hmac_hex(algorithm: str, key: str, message: str) -> str:
    """Return the hex HMAC of ``message`` keyed by ``key``.

    MD4 is HMACed with the pure-Python implementation, so peppered MD4 works
    even when the OpenSSL build does not expose MD4 through ``hashlib``.
    NTLM has no hash function of its own and is therefore unsupported.

    Raises:
        ValueError: If the algorithm cannot be used for HMAC.
    """
    name = _hashlib_name(algorithm)
    if name is None:
        if algorithm == "md4":
            return _md4_hmac_hex(key.encode("utf-8"), message.encode("utf-8"))
        raise ValueError(
            f"Algorithm '{algorithm}' does not support HMAC (peppered hashing)."
        )
    return hmac.new(key.encode("utf-8"), message.encode("utf-8"), name).hexdigest()


def _compute_peppered_hash(password: str, algorithm: str, pepper: str) -> str:
    """Compute an HMAC keyed hash of the password using the pepper as the key.

    Only algorithms backed by a direct hash function (md5, sha1, sha256,
    sha512, md4) can be used for HMAC. NTLM has no hash function of its own
    and is therefore unsupported for peppered hashing.

    Args:
        password: Plaintext password (the HMAC message).
        algorithm: Canonical algorithm key.
        pepper: Secret pepper value (the HMAC key).

    Returns:
        Hex digest of ``HMAC(pepper, password, algorithm)``.

    Raises:
        ValueError: If the algorithm cannot be expressed as a hash function.
    """
    return _hmac_hex(algorithm, pepper, password)


def _compute_pbkdf2_hash(
    password: str,
    algorithm: str,
    salt: str,
    iterations: int,
) -> str:
    """Compute a PBKDF2-HMAC iterated hash of a password.

    Args:
        password: Plaintext password.
        algorithm: Canonical algorithm key (must be hashlib-backed or md4).
        salt: Salt bytes (encoded as UTF-8).
        iterations: Number of PBKDF2 iterations (must be positive).

    Returns:
        Hex digest of ``PBKDF2-HMAC(algorithm, password, salt, iterations)``.

    Raises:
        ValueError: If the algorithm does not support PBKDF2 (e.g. NTLM),
            iterations is not positive, or iterations exceeds the
            implementation-specific ceiling.
    """
    if iterations <= 0:
        raise ValueError("iterations must be a positive integer.")
    name = _hashlib_name(algorithm)
    if name is None:
        if algorithm == "md4":
            # The pure-Python MD4 fallback is orders of magnitude slower than
            # the C implementation, so cap it well below the hashlib ceiling.
            if iterations > _MAX_PBKDF2_ITERATIONS_PURE_PYTHON:
                raise ValueError(
                    "iterations must be <= 100000 for md4 "
                    "(pure-Python implementation)."
                )
            return _pbkdf2_hmac_md4(
                password.encode("utf-8"),
                salt.encode("utf-8"),
                iterations,
                16,
            ).hex()
        raise ValueError(
            f"Algorithm '{algorithm}' does not support PBKDF2 (no hashlib name)."
        )
    if iterations > _MAX_PBKDF2_ITERATIONS:
        raise ValueError("iterations must be <= 1000000.")
    try:
        return hashlib.pbkdf2_hmac(
            name,
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        ).hex()
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"PBKDF2 computation failed: {exc}") from exc


def _compute_password_hash(
    password: str,
    algorithm: str,
    salt: str | None = None,
    pepper: str | None = None,
    iterations: int | None = None,
) -> str:
    """Compute a (optionally salted/peppered/iterated) hash for a password.

    - ``salt`` is prepended to the password before hashing (a classic salted
      hash), e.g. ``hash(salt + password)``.
    - ``pepper`` is used as the HMAC key, with the password (or ``salt +
      password`` when both are supplied) as the message.
    - When both are supplied the salt is folded into the HMAC message and the
      pepper is the HMAC key: ``HMAC(pepper, salt + password, algorithm)``.
    - When ``iterations`` is supplied, PBKDF2-HMAC is used instead of the
      single-pass hash (requires ``salt``). When ``pepper`` is also supplied,
      the pepper is applied as an HMAC layer over the hex-encoded PBKDF2
      digest: ``HMAC(pepper, hex(PBKDF2(algorithm, password, salt, iterations)), algorithm)``.
    - When neither ``salt`` nor ``pepper`` nor ``iterations`` is supplied this
      behaves identically to ``_compute_hash``.

    Args:
        password: Plaintext password.
        algorithm: Canonical algorithm key.
        salt: Optional salt string prepended to the password.
        pepper: Optional pepper string used as the HMAC key.
        iterations: Optional positive iteration count for PBKDF2 (requires
            ``salt``).

    Returns:
        Hex digest string.

    Raises:
        ValueError: If the algorithm is unsupported, does not support HMAC
            when a pepper is supplied, or PBKDF2 is requested without a salt.
    """
    if iterations is not None:
        if not salt:
            raise ValueError(
                "PBKDF2 iterations require a --salt to be supplied."
            )
        pbkdf2_digest = _compute_pbkdf2_hash(
            password, algorithm, salt, iterations
        )
        if pepper:
            return _hmac_hex(algorithm, pepper, pbkdf2_digest)
        return pbkdf2_digest
    if salt and pepper:
        return _hmac_hex(algorithm, pepper, salt + password)
    if salt:
        return _compute_hash(salt + password, algorithm)
    if pepper:
        return _compute_peppered_hash(password, algorithm, pepper)
    return _compute_hash(password, algorithm)


def _hashlib_name(algorithm: str) -> str | None:
    """Return the hashlib algorithm name for a canonical key, or None."""
    return _HASHLIB_ALGORITHMS.get(algorithm)


def _supported_algorithms() -> list[str]:
    """Return the list of supported algorithm keys (sorted)."""
    algos = set(_HASHLIB_ALGORITHMS.keys()) | {"ntlm", "md4"}
    return sorted(algos)


def _normalize_passwords(passwords: list[str]) -> list[str]:
    """Strip whitespace and drop empty passwords.

    A hostile ``passwords`` argument (a non-iterable, or a list carrying
    non-string entries) must not crash hashing; invalid entries are ignored,
    mirroring ``ethscan.dns.run_dns`` / ``ethscan.resolve.run_resolve``.
    """
    if not isinstance(passwords, (list, tuple)):
        return []
    return [pwd.strip() for pwd in passwords if isinstance(pwd, str) and pwd.strip()]


def load_passwords_from_file(path: str) -> list[str]:
    """Load passwords from a file, one password per line.

    Args:
        path: Path to the password file.

    Returns:
        List of passwords (lines stripped, empty lines skipped).
    """
    return read_lines(path, skip_comments=False)


# ---------------------------------------------------------------------------
# Typed result shapes for run_hash / run_check.
# ---------------------------------------------------------------------------

class HashEntry(TypedDict):
    password: str
    algorithm: str
    salt: bool
    pepper: bool
    iterations: int | None
    salt_value: str | None
    hash: str | None
    error: str | None


class HashResult(TypedDict):
    algorithm: str
    salt: bool
    pepper: bool
    iterations: int | None
    salt_value: str | None
    passwords_hashed: int
    results: list[HashEntry]
    notes: list[str]


class CheckResult(TypedDict):
    password: str
    digest: str
    algorithm: str | None
    salt: bool
    pepper: bool
    iterations: int | None
    salt_value: str | None
    computed: str | None
    match: bool | None
    error: str | None


# ---------------------------------------------------------------------------
# Password check (compare plaintext against a known digest)
# ---------------------------------------------------------------------------

# Canonical digest lengths (hex) per algorithm, used to infer the algorithm
# from an unknown digest when ``--algorithm`` is not specified.
_DIGEST_LENGTHS: dict[str, int] = {
    "md5": 32,
    "sha1": 40,
    "sha224": 56,
    "sha256": 64,
    "sha384": 96,
    "sha512": 128,
    "sha3_224": 56,
    "sha3_256": 64,
    "sha3_384": 96,
    "sha3_512": 128,
    "blake2s": 64,
    "blake2b": 128,
    "ntlm": 32,
    "md4": 32,
}


def _candidate_algorithms(digest: str) -> list[str]:
    """Return every canonical algorithm whose hex digest length matches.

    Unlike :func:`_infer_algorithm`, which prefers MD5 for the ambiguous
    32/64/128-character lengths, this returns all candidates in canonical
    order so ``run_check`` can verify a digest against each of them when the
    algorithm is not supplied.
    """
    candidate = digest.strip().lower()
    if not candidate:
        return []
    if any(char not in string.hexdigits for char in candidate):
        return []
    return [name for name, length in _DIGEST_LENGTHS.items() if len(candidate) == length]


def _infer_algorithm(digest: str) -> str | None:
    """Infer the algorithm from a hex digest's length.

    Args:
        digest: Hex digest string (case-insensitive).

    Returns:
        Canonical algorithm key, or ``None`` if no match.
    """
    if not digest:
        return None
    candidate = digest.strip().lower()
    if not candidate:
        return None
    # Reject non-hex input before length matching so a mistyped or garbage
    # digest of a known length is not silently treated as that algorithm.
    if any(char not in string.hexdigits for char in candidate):
        return None
    # NTLM and MD4 share the 32-char length with MD5; prefer MD5 as the
    # most common guess. run_check tries the remaining candidates when the
    # preferred algorithm does not match, so disambiguation is not required.
    matches = [name for name, length in _DIGEST_LENGTHS.items() if len(candidate) == length]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    # Multiple matches (md5/ntlm/md4 all 32 chars): prefer md5.
    if "md5" in matches:
        return "md5"
    return matches[0]


def run_check(
    password: str,
    digest: str,
    algorithm: str | None = None,
    salt: str | None = None,
    pepper: str | None = None,
    iterations: int | None = None,
) -> CheckResult:
    """Compare a plaintext password against a known hash digest.

    Args:
        password: Plaintext password to check.
        digest: Expected hex digest to compare against.
        algorithm: Optional algorithm key (md5, sha1, sha256, sha512, ntlm,
            md4). When omitted, inferred from the digest length; all
            algorithms with that length are tried so ambiguous lengths
            (MD5/NTLM/MD4, SHA-256/SHA3-256/BLAKE2s, SHA-512/SHA3-512/
            BLAKE2b) still verify a valid digest.
        salt: Optional salt prepended to the password before hashing (needed to
            verify a salted digest).
        pepper: Optional pepper used as the HMAC key (needed to verify a
            peppered digest).
        iterations: Optional positive iteration count for PBKDF2 (requires
            ``salt``; needed to verify an iterated digest).

    Returns:
        Structured result with ``password``, ``digest``, ``algorithm``,
        ``salt``, ``pepper``, ``iterations``, ``salt_value``, ``computed``,
        ``match``, ``error`` fields.
    """
    error: str | None = None
    chosen_algorithm: str | None = None
    computed: str | None = None
    match: bool | None = None

    try:
        if algorithm:
            chosen_algorithm = _normalize_algorithm(algorithm)
        else:
            chosen_algorithm = _infer_algorithm(digest)

        if chosen_algorithm is None:
            error = (
                f"Could not infer algorithm from digest length {len(digest.strip())}; "
                "specify --algorithm explicitly."
            )
        else:
            computed = _compute_password_hash(
                password,
                chosen_algorithm,
                salt=salt,
                pepper=pepper,
                iterations=iterations,
            )
            match = computed.lower() == digest.strip().lower()
            if not match and not algorithm:
                # MD5/NTLM/MD4 share the 32-character length, SHA-256,
                # SHA3-256 and BLAKE2s share 64, and SHA-512, SHA3-512 and
                # BLAKE2b share 128. Try the remaining candidates so a valid
                # digest is not reported as a mismatch merely because the
                # preferred algorithm differs.
                for candidate in _candidate_algorithms(digest):
                    if candidate == chosen_algorithm:
                        continue
                    try:
                        candidate_computed = _compute_password_hash(
                            password,
                            candidate,
                            salt=salt,
                            pepper=pepper,
                            iterations=iterations,
                        )
                    except ValueError:
                        continue
                    if candidate_computed.lower() == digest.strip().lower():
                        chosen_algorithm = candidate
                        computed = candidate_computed
                        match = True
                        break
    except ValueError as exc:
        error = str(exc)

    return {
        "password": password,
        "digest": digest,
        "algorithm": chosen_algorithm,
        "salt": bool(salt),
        "pepper": bool(pepper),
        "iterations": iterations,
        "salt_value": salt,
        "computed": computed,
        "match": match,
        "error": error,
    }


def run_hash(
    passwords: list[str],
    algorithm: str = "md5",
    salt: str | None = None,
    pepper: str | None = None,
    iterations: int | None = None,
) -> HashResult:
    """Generate hashes for a list of passwords.

    Args:
        passwords: Passwords to hash.
        algorithm: Algorithm key (md5, sha1, sha256, sha512, ntlm, md4).
        salt: Optional salt prepended to each password before hashing.
        pepper: Optional pepper used as the HMAC key (with ``salt +
            password`` as the message when salt is also supplied).
        iterations: Optional positive iteration count for PBKDF2 (requires
            ``salt``).

    Returns:
        Structured results with the algorithm, salt/pepper/iterations
        indicators, per-password hashes, and notes.
    """
    # MD4 and NTLM are normalized explicitly: MD4 is always available through
    # the built-in RFC 1320 fallback and NTLM is MD4 over UTF-16LE.
    key = algorithm.strip().lower().replace("_", "-")
    if key in _ALIASES:
        normalized = _ALIASES[key]
    elif key in _HASHLIB_ALGORITHMS:
        normalized = key
    elif key == "ntlm":
        normalized = "ntlm"
    elif key == "md4":
        normalized = "md4"
    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")

    password_list = _normalize_passwords(passwords)

    results: list[HashEntry] = []
    for pwd in password_list:
        try:
            digest = _compute_password_hash(
                pwd,
                normalized,
                salt=salt,
                pepper=pepper,
                iterations=iterations,
            )
            error = None
        except ValueError as exc:
            digest = None
            error = str(exc)
        results.append(
            {
                "password": pwd,
                "algorithm": normalized,
                "salt": bool(salt),
                "pepper": bool(pepper),
                "iterations": iterations,
                "salt_value": salt,
                "hash": digest,
                "error": error,
            }
        )

    notes: list[str] = []
    if salt:
        notes.append("Salt applied: prepended to each password before hashing.")
    if pepper:
        notes.append(
            "Pepper applied: used as the HMAC key over the password (or "
            "salt+password when salt is also supplied)."
        )
    if iterations:
        notes.append(
            f"PBKDF2 iterations: {iterations} applied with the salt."
        )

    return {
        "algorithm": normalized,
        "salt": bool(salt),
        "pepper": bool(pepper),
        "iterations": iterations,
        "salt_value": salt,
        "passwords_hashed": len(password_list),
        "results": results,
        "notes": notes,
    }


def format_hash_report_json(data: Mapping[str, object]) -> str:
    """Format hash results as a JSON string."""
    import json

    return json.dumps(data, indent=2, default=str)


def format_check_report_json(data: Mapping[str, object]) -> str:
    """Format a password check result as a JSON string."""
    import json

    return json.dumps(data, indent=2, default=str)


def _escape(value: str) -> str:
    """Escape pipe characters for Markdown output."""
    return value.replace("|", "\\|")


def format_hash_report_markdown(data: Mapping[str, object]) -> str:
    """Format hash results as a Markdown string."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Password Hash Report", ""]
    algorithm = data.get("algorithm")
    lines.append(f"- **Algorithm:** {algorithm}")
    lines.append(f"- **Passwords Hashed:** {data.get('passwords_hashed')}")
    if data.get("salt"):
        lines.append("- **Salt:** applied (prepended to password)")
    if data.get("pepper"):
        lines.append("- **Pepper:** applied (HMAC key)")
    if data.get("iterations"):
        lines.append(f"- **Iterations:** {data.get('iterations')}")
    salt_value = data.get("salt_value")
    if salt_value:
        lines.append(f"- **Salt Value:** `{_escape(str(salt_value))}`")
    lines.append("")

    results_obj = data.get("results") or []
    results: list[dict[str, object]] = list(results_obj) if isinstance(results_obj, (list, tuple)) else []
    if results:
        lines.append("| Password | Algorithm | Hash |")
        lines.append("|----------|-----------|------|")
        for entry in results:
            if not isinstance(entry, dict):
                continue
            pwd = _escape(str(entry.get("password", "")))
            algo = _escape(str(entry.get("algorithm", "")))
            h = entry.get("hash")
            hash_str = "" if h is None else _escape(str(h))
            lines.append(f"| {pwd} | {algo} | {hash_str} |")
    else:
        lines.append("*No passwords provided for hashing.*")
    lines.append("")

    notes_val = data.get("notes")
    if notes_val:
        note_list = list(notes_val) if isinstance(notes_val, (list, tuple)) else [notes_val]
        if note_list:  # pragma: no branch - non-empty when notes_val is truthy
            lines.append("## Notes")
            for note in note_list:
                if isinstance(note, (str, int, float, bool)) or note is not None:
                    lines.append(f"- {note}")
            lines.append("")

    return "\n".join(lines)


def format_check_report_markdown(data: Mapping[str, object]) -> str:
    """Format a password check result as a Markdown string."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Password Check Report", ""]
    lines.append(f"- **Password:** `{_escape(str(data.get('password', '')))}`")
    lines.append(f"- **Digest:** `{_escape(str(data.get('digest', '')))}`")
    algorithm = data.get("algorithm")
    if algorithm:
        lines.append(f"- **Algorithm:** {algorithm}")
    if data.get("salt"):
        lines.append("- **Salt:** applied (prepended to password)")
    if data.get("pepper"):
        lines.append("- **Pepper:** applied (HMAC key)")
    if data.get("iterations"):
        lines.append(f"- **Iterations:** {data['iterations']}")
    if data.get("salt_value"):
        lines.append(f"- **Salt Value:** `{_escape(str(data['salt_value']))}`")
    computed = data.get("computed")
    if computed is not None:
        lines.append(f"- **Computed:** `{_escape(str(computed))}`")
    match = data.get("match")
    if match is True:
        lines.append("- **Result:** MATCH")
    elif match is False:
        lines.append("- **Result:** MISMATCH")
    else:
        lines.append("- **Result:** UNKNOWN")
    error = data.get("error")
    if error:
        lines.append("")
        lines.append("## Error")
        lines.append(f"```\n{error}\n```")
    lines.append("")
    return "\n".join(lines)


def format_check_report_csv(data: Mapping[str, object]) -> str:
    """Format a password check result as CSV."""
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "password",
        "digest",
        "algorithm",
        "salt",
        "pepper",
        "iterations",
        "computed",
        "match",
        "error",
    ])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    match = data.get("match")
    writer.writerow([
        data.get("password", ""),
        data.get("digest", ""),
        data.get("algorithm") or "",
        "true" if data.get("salt") else "false",
        "true" if data.get("pepper") else "false",
        data.get("iterations") if data.get("iterations") is not None else "",
        data.get("computed") or "",
        "true" if match is True else ("false" if match is False else ""),
        data.get("error") or "",
    ])
    return output.getvalue().rstrip("\r\n")


def format_hash_report_csv(data: Mapping[str, object]) -> str:
    """Format hash results as CSV."""
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "password",
        "hash",
        "algorithm",
        "salt",
        "pepper",
        "iterations",
        "error",
    ])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    results_obj = data.get("results") or []
    results: list[dict[str, object]] = list(results_obj) if isinstance(results_obj, (list, tuple)) else []
    algorithm = data.get("algorithm", "")
    for entry in results:
        if not isinstance(entry, dict):
            continue
        writer.writerow([
            entry.get("password", ""),
            entry.get("hash") or "",
            entry.get("algorithm") or algorithm,
            "true" if entry.get("salt") else "false",
            "true" if entry.get("pepper") else "false",
            entry.get("iterations") if entry.get("iterations") is not None else "",
            entry.get("error") or "",
        ])
    return output.getvalue().rstrip("\r\n")
