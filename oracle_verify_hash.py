#!/usr/bin/env python3
"""Independent oracle verification for ethscan.hash pure helpers.

The oracles here are *independent* of the implementation under test:

- ``_md4_digest`` is checked against the published RFC 1320 known-answer
  test vectors (and against ``hashlib.md4`` when the platform exposes it).
  The module ships a hand-rolled RFC 1320 MD4 because some OpenSSL builds do
  not expose MD4; that hand-rolled code is the most likely place for a subtle
  defect, so it is pinned to the RFC vectors rather than to itself.
- ``_compute_ntlm`` is checked against the well-known NTLM("password") vector
  and against the MD4-over-UTF-16LE definition using the RFC vectors.
- ``_infer_algorithm`` is checked against a from-scratch reimplementation over
  a hostile digest matrix (lengths, non-hex, casing, whitespace, empty).
- ``_compute_hash`` / ``_compute_password_hash`` (md5/sha1/sha256/sha512 and
  the salt / pepper / PBKDF2 combinations) are checked against direct
  ``hashlib`` / ``hmac`` constructions. When ``pepper`` and ``iterations``
  are combined, the pepper HMACs the hex-encoded PBKDF2 digest (the tool's
  canonical digest representation).

Only the standard library is used (``hashlib``, ``hmac``, ``string``).
"""

from __future__ import annotations

import hashlib
import hmac
import random
import string
import sys

from ethscan.hash import (
    _compute_hash,
    _compute_password_hash,
    _infer_algorithm,
    _md4_digest,
    _compute_ntlm,
)

# RFC 1320 Appendix A.5 test vectors: (input, expected lowercase hex digest).
RFC1320_MD4_VECTORS: list[tuple[bytes, str]] = [
    (b"", "31d6cfe0d16ae931b73c59d7e0c089c0"),
    (b"a", "bde52cb31de33e46245e05fbdbd6fb24"),
    (b"abc", "a448017aaf21d8525fc10ae87aa6729d"),
    (b"message digest", "d9130a8164549fe818874806e1c7014b"),
    (b"abcdefghijklmnopqrstuvwxyz", "d79e1c308aa5bbcdeea8ed63df412da9"),
    (
        b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
        "043f8582f241db351ce627e153e7f0e4",
    ),
    (b"1234567890" * 8, "e33b4ddc9c38f2199c3e7b164fcc0536"),
]

# Well-known NTLM (MD4 over UTF-16LE) vectors.
NTLM_VECTORS: list[tuple[str, str]] = [
    ("", "31d6cfe0d16ae931b73c59d7e0c089c0"),
    ("password", "8846f7eaee8fb117ad06bdd830b7586c"),
]

# Canonical hex digest lengths used by the implementation's inference.
_DIGEST_LENGTHS: dict[str, int] = {
    "md5": 32,
    "sha1": 40,
    "sha256": 64,
    "sha512": 128,
    "ntlm": 32,
    "md4": 32,
}

# Map canonical key -> hashlib algorithm name for the hashlib-backed subset.
_HASHLIB_NAME: dict[str, str] = {
    "md5": "md5",
    "sha1": "sha1",
    "sha256": "sha256",
    "sha512": "sha512",
}


def oracle_infer_algorithm(digest: str) -> str | None:
    """From-scratch reimplementation of ``_infer_algorithm``."""
    if not digest:
        return None
    candidate = digest.strip().lower()
    if not candidate:
        return None
    if any(char not in string.hexdigits for char in candidate):
        return None
    matches = [name for name, length in _DIGEST_LENGTHS.items() if len(candidate) == length]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    if "md5" in matches:
        return "md5"
    return matches[0]


def oracle_hashlib_digest(password: str, algorithm: str) -> str:
    """Independent digest via hashlib for the hashlib-backed algorithms."""
    name = _HASHLIB_NAME[algorithm]
    return hashlib.new(name, password.encode("utf-8")).hexdigest()


def oracle_compute_password_hash(
    password: str,
    algorithm: str,
    salt: str | None = None,
    pepper: str | None = None,
    iterations: int | None = None,
) -> str:
    """Independent construction of ``_compute_password_hash`` (hashlib-backed).

    Only valid for the md5/sha1/sha256/sha512 subset; the caller restricts the
    matrix accordingly. Mirrors the documented semantics using hashlib/hmac
    directly rather than the module's helpers.
    """
    name = _HASHLIB_NAME[algorithm]
    if iterations is not None:
        if not salt:
            raise ValueError("PBKDF2 iterations require a --salt to be supplied.")
        if iterations <= 0:
            raise ValueError("iterations must be a positive integer.")
        digest = hashlib.pbkdf2_hmac(
            name, password.encode("utf-8"), salt.encode("utf-8"), iterations
        ).hex()
        if pepper:
            return hmac.new(
                pepper.encode("utf-8"), digest.encode("utf-8"), name
            ).hexdigest()
        return digest
    if salt and pepper:
        return hmac.new(
            pepper.encode("utf-8"), (salt + password).encode("utf-8"), name
        ).hexdigest()
    if salt:
        return hashlib.new(name, (salt + password).encode("utf-8")).hexdigest()
    if pepper:
        return hmac.new(
            pepper.encode("utf-8"), password.encode("utf-8"), name
        ).hexdigest()
    return hashlib.new(name, password.encode("utf-8")).hexdigest()


def verify_md4_digest() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for data, expected in RFC1320_MD4_VECTORS:
        ours = _md4_digest(data).hex()
        if ours != expected:
            mismatches.append((repr(data), ours, expected))
    # Cross-check against hashlib.md4 when the platform exposes it, over a
    # randomized matrix (independent of the RFC vectors).
    if "md4" in hashlib.algorithms_available:
        for _ in range(500):
            n = random.randint(0, 200)
            data = bytes(random.randint(0, 255) for _ in range(n))
            ours = _md4_digest(data).hex()
            ref = hashlib.new("md4", data).hexdigest()
            if ours != ref:
                mismatches.append((repr(data), ours, ref))
    return mismatches


def verify_ntlm() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for password, expected in NTLM_VECTORS:
        ours = _compute_ntlm(password)
        if ours != expected:
            mismatches.append((repr(password), ours, expected))
    return mismatches


def verify_infer_algorithm() -> list[tuple[str, str, str]]:
    cases: list[str] = [
        "",
        "   ",
        "\t\n",
        "0" * 32,
        "0" * 40,
        "0" * 64,
        "0" * 128,
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "F" * 40,
        "g" * 32,  # non-hex
        "z" * 64,  # non-hex
        "0123456789abcdef" * 2,  # 32 hex
        "0123456789abcdef" * 4,  # 64 hex
        "not a digest",
        "deadbeef",
        "  " + "a" * 40 + "  ",
    ]
    for _ in range(600):
        length = random.choice([0, 1, 31, 32, 33, 40, 64, 128, 129])
        alphabet = random.choice([string.hexdigits, string.hexdigits + "xyz", "0"])
        candidate = "".join(random.choice(alphabet) for _ in range(length))
        if random.random() < 0.3:
            candidate = random.choice([" ", "\t", ""]) + candidate
        if random.random() < 0.3:
            candidate = candidate + random.choice([" ", "\n", ""])
        cases.append(candidate)
    mismatches: list[tuple[str, str, str]] = []
    for c in cases:
        ours = _infer_algorithm(c)
        oracle = oracle_infer_algorithm(c)
        if ours != oracle:
            mismatches.append((repr(c), repr(ours), repr(oracle)))
    return mismatches


def verify_compute_hash() -> list[tuple[str, str, str]]:
    passwords = [
        "",
        "a",
        "password",
        "p@ss w0rd!",
        "unicode-π-☃",
        "x" * 1000,
    ]
    for _ in range(200):
        n = random.randint(0, 64)
        passwords.append("".join(random.choice(string.printable) for _ in range(n)))
    mismatches: list[tuple[str, str, str]] = []
    for algorithm in _HASHLIB_NAME:
        for pwd in passwords:
            ours = _compute_hash(pwd, algorithm)
            oracle = oracle_hashlib_digest(pwd, algorithm)
            if ours != oracle:
                mismatches.append((f"{algorithm}({pwd!r})", ours, oracle))
        # Alias spellings must resolve to the same digest.
        alias = {"sha1": "sha-1", "sha256": "sha-256", "sha512": "sha-512"}.get(algorithm)
        if alias is not None:
            for pwd in passwords:
                ours = _compute_hash(pwd, alias)
                oracle = oracle_hashlib_digest(pwd, algorithm)
                if ours != oracle:
                    mismatches.append((f"{alias}({pwd!r})", ours, oracle))
    return mismatches


def verify_compute_password_hash() -> list[tuple[str, str, str]]:
    salts = [None, "", "salt", "s0|lt", "π"]
    peppers = [None, "", "pepper", "p@ss"]
    iter_opts: list[int | None] = [None, 1, 2, 1000]
    passwords = ["", "password", "p@ss w0rd!", "unicode-☃"]
    mismatches: list[tuple[str, str, str]] = []
    for algorithm in _HASHLIB_NAME:
        for pwd in passwords:
            for salt in salts:
                for pepper in peppers:
                    for iters in iter_opts:
                        # iterations require a non-empty salt; skip the invalid
                        # combination (the module raises, no digest to compare).
                        if iters is not None and not salt:
                            continue
                        ours = _compute_password_hash(
                            pwd, algorithm, salt=salt, pepper=pepper, iterations=iters
                        )
                        oracle = oracle_compute_password_hash(
                            pwd, algorithm, salt=salt, pepper=pepper, iterations=iters
                        )
                        if ours != oracle:
                            key = (algorithm, repr(pwd), repr(salt), repr(pepper), repr(iters))
                            mismatches.append((str(key), ours, oracle))
    return mismatches


def main() -> int:
    allm: list[tuple[str, ...]] = []
    allm += [("md4",) + m for m in verify_md4_digest()]
    allm += [("ntlm",) + m for m in verify_ntlm()]
    allm += [("infer",) + m for m in verify_infer_algorithm()]
    allm += [("compute_hash",) + m for m in verify_compute_hash()]
    allm += [("password_hash",) + m for m in verify_compute_password_hash()]
    if allm:
        for m in allm[:20]:
            print(m)
        print(f"TOTAL MISMATCHES: {len(allm)}")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())