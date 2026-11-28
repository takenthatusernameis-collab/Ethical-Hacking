#!/usr/bin/env python3
"""Independent oracle verification for ethscan.passwords pure helpers.

Stdlib only. The oracles re-implement each helper's specification from
scratch using ``hashlib``/``hmac``/``re``/``math`` and are independent of the
implementation's internal helpers (e.g. the repeated-pattern oracle uses a
regex rather than the implementation's nested-loop scan).
"""

from __future__ import annotations

import hashlib
import hmac
import math
import random
import re
import string
import sys

from ethscan.passwords import (
    _character_pool,
    _compute_password_hash,
    _compute_peppered_hash,
    _sort_audit_pairs,
    estimate_entropy,
    evaluate_password,
    has_repeated_patterns,
    is_common_password,
)

LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
SYMBOL = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
COMMON = {
    "password", "123456", "123456789", "12345678", "12345", "1234",
    "111111", "1234567", "qwerty", "abc123", "password1", "admin",
    "letmein", "welcome", "monkey", "dragon", "master", "login",
    "princess", "football", "shadow", "sunshine", "trustno1", "iloveyou",
    "batman", "access", "hello", "freedom", "whatever", "qazwsx",
    "jordan", "hunter", "buster", "soccer", "harley", "ranger",
    "george", "pepper", "killer", "samuel", "charlie", "michael",
    "thomas", "jessica", "ashley", "andrew", "maggie", "superman",
    "1q2w3e4r", "qwerty123", "123123", "000000", "654321", "666666",
}
_HMAC_ALGOS = {"md5", "sha1", "sha256", "sha512"}
VALID_SORT_KEYS = ("score", "verdict", "length")


def oracle_character_pool(password: str) -> int:
    has_lower = any(ch in LOWER for ch in password)
    has_upper = any(ch in UPPER for ch in password)
    has_digit = any(ch in DIGITS for ch in password)
    has_symbol = any(ch in SYMBOL for ch in password)
    pool = (26 if has_lower else 0) + (26 if has_upper else 0)
    pool += 10 if has_digit else 0
    pool += 33 if has_symbol else 0
    return pool if pool else 1


def oracle_entropy(password: str) -> float:
    if not password:
        return 0.0
    return len(password) * math.log2(oracle_character_pool(password))


def oracle_is_common(password: str) -> bool:
    return password.lower() in COMMON


_REPEATED_RE = re.compile(r"(.{2,})\1", re.DOTALL)


def oracle_has_repeated(password: str) -> bool:
    return _REPEATED_RE.search(password.lower()) is not None


def _call(fn, *args):
    """Return ('ok', value) or ('err', ExceptionTypeName)."""
    try:
        return ("ok", fn(*args))
    except Exception as exc:  # noqa: BLE001 - oracle compares error type only
        return ("err", type(exc).__name__)


def oracle_peppered(password: str, algorithm: str, pepper: str) -> str:
    if algorithm not in _HMAC_ALGOS:
        raise ValueError("unsupported")
    return hmac.new(
        pepper.encode("utf-8"), password.encode("utf-8"), algorithm
    ).hexdigest()


def oracle_password_hash(
    password: str,
    algorithm: str,
    salt: str | None = None,
    pepper: str | None = None,
) -> str:
    if salt and pepper:
        if algorithm not in _HMAC_ALGOS:
            raise ValueError("unsupported")
        return hmac.new(
            pepper.encode("utf-8"),
            (salt + password).encode("utf-8"),
            algorithm,
        ).hexdigest()
    if salt:
        return hashlib.new(algorithm, (salt + password).encode("utf-8")).hexdigest()
    if pepper:
        return oracle_peppered(password, algorithm, pepper)
    return hashlib.new(algorithm, password.encode("utf-8")).hexdigest()


def oracle_evaluate(
    password: str,
    min_length: int | None = None,
    salt: str | None = None,
    pepper: str | None = None,
    algorithm: str = "sha256",
) -> dict[str, object]:
    eval_password = password
    if salt and pepper:
        eval_password = oracle_password_hash(password, algorithm, salt=salt, pepper=pepper)
    elif salt:
        eval_password = oracle_password_hash(password, algorithm, salt=salt)
    elif pepper:
        eval_password = oracle_password_hash(password, algorithm, pepper=pepper)

    length = len(eval_password)
    entropy = oracle_entropy(eval_password)
    common = oracle_is_common(eval_password)
    patterns = oracle_has_repeated(eval_password)
    too_short = min_length is not None and length < min_length

    score = min(100.0, entropy * 2.5)
    if common:
        score = min(score, 20.0)
    if patterns:
        score = min(score, score - 15.0 if score > 15 else 0.0)
    if length < 8:
        score = min(score, 30.0)
    if too_short:
        score = min(score, 10.0)

    if score >= 80:
        verdict = "strong"
    elif score >= 50:
        verdict = "fair"
    elif score >= 20:
        verdict = "weak"
    else:
        verdict = "very weak"

    return {
        "length": length,
        "entropy": round(entropy, 2),
        "common": common,
        "patterns": patterns,
        "too_short": too_short,
        "score": round(score, 1),
        "verdict": verdict,
        "salt": bool(salt),
        "pepper": bool(pepper),
    }


def oracle_sort_pairs(results, sort_by, sort_desc):
    if sort_by not in VALID_SORT_KEYS:
        return list(results)
    defaults = {"score": 0.0, "verdict": "", "length": 0}

    def key(item):
        _, data = item
        value = data.get(sort_by)
        if value is None:
            value = defaults[sort_by]
        if sort_by == "verdict":
            return str(value).lower()
        return value

    return sorted(results, key=key, reverse=sort_desc)


def _password_matrix() -> list[str]:
    rng = random.Random(1234)
    samples = [
        "",
        "a",
        "ab",
        "abc",
        "password",
        "PASSWORD",
        "Password1",
        "correcthorsebatterystaple",
        "aaaaaaaa",
        "abab",
        "abcabc",
        "aabb",
        "xyzxyzxyz",
        "1234",
        "!!",
        "aA1!",
        "   ",
        "\t\n",
        "p@ssw0rd!",
        "Ünïcödé",
        "日本語",
        "x" * 200,
        "ab" * 100,
        "qwerty",
        "letmein",
        "trustno1",
    ]
    alphabet = string.ascii_letters + string.digits + SYMBOL + " \t"
    for _ in range(4000):
        n = rng.randint(0, 24)
        samples.append("".join(rng.choice(alphabet) for _ in range(n)))
    return samples


def main() -> int:
    mismatches = 0

    def report(label: str, got, exp, ctx) -> None:
        nonlocal mismatches
        mismatches += 1
        if mismatches <= 20:
            print(f"{label} mismatch: ctx={ctx!r} got={got!r} exp={exp!r}")

    matrix = _password_matrix()

    # _character_pool / estimate_entropy / is_common / has_repeated
    for pwd in matrix:
        g: object = _character_pool(pwd)
        e: object = oracle_character_pool(pwd)
        if g != e:
            report("_character_pool", g, e, pwd)
        g = estimate_entropy(pwd)
        e = oracle_entropy(pwd)
        if g != e:
            report("estimate_entropy", g, e, pwd)
        g = is_common_password(pwd)
        e = oracle_is_common(pwd)
        if g != e:
            report("is_common_password", g, e, pwd)
        g = has_repeated_patterns(pwd)
        e = oracle_has_repeated(pwd)
        if g != e:
            report("has_repeated_patterns", g, e, pwd)
    print(f"scoring helpers: {len(matrix)} cases each")

    # _compute_peppered_hash / _compute_password_hash (value + error parity)
    algos = ["md5", "sha1", "sha256", "sha512", "sha3_256", "blake2b", "nope"]
    salts = [None, "", "s", "salty", " pepper ", "x" * 40]
    peppers = [None, "", "p", "secret", "p@ss"]
    crypto_cases = 0
    for pwd in matrix[:400]:
        for algo in algos:
            for salt in salts:
                for pepper in peppers:
                    crypto_cases += 1
                    g = _call(_compute_password_hash, pwd, algo, salt, pepper)
                    e = _call(oracle_password_hash, pwd, algo, salt, pepper)
                    if g != e:
                        report("_compute_password_hash", g, e, (pwd, algo, salt, pepper))
                    g = _call(_compute_peppered_hash, pwd, algo, pepper or "k")
                    e = _call(oracle_peppered, pwd, algo, pepper or "k")
                    if g != e:
                        report("_compute_peppered_hash", g, e, (pwd, algo, pepper))
    print(f"crypto helpers: {crypto_cases} cases each")

    # evaluate_password (full report parity, incl. error parity)
    eval_cases = 0
    for pwd in matrix[:600]:
        for algo in ["md5", "sha1", "sha256", "sha512", "nope"]:
            for salt, pepper in [
                (None, None),
                ("s", None),
                (None, "p"),
                ("s", "p"),
                ("", ""),
            ]:
                for min_length in [None, 0, 4, 8, 12]:
                    eval_cases += 1
                    g = _call(evaluate_password, pwd, min_length, salt, pepper, algo)
                    e = _call(oracle_evaluate, pwd, min_length, salt, pepper, algo)
                    if g != e:
                        report(
                            "evaluate_password",
                            g,
                            e,
                            (pwd, algo, salt, pepper, min_length),
                        )
    print(f"evaluate_password: {eval_cases} cases")

    # _sort_audit_pairs
    sort_cases = 0
    base_rows: list[tuple[str, dict[str, object]]] = [
        ("a", {"score": 10.0, "verdict": "weak", "length": 3}),
        ("b", {"score": 90.0, "verdict": "Strong", "length": 20}),
        ("c", {"score": 50.0, "verdict": "fair", "length": 8}),
        ("d", {"score": 50.0, "verdict": "FAIR", "length": 8}),
        ("e", {}),
        ("f", {"score": 50.0}),
        ("g", {"verdict": "weak"}),
        ("h", {"length": 8}),
        ("i", {"score": None, "verdict": None, "length": None}),
    ]
    for sort_by in [None, "score", "verdict", "length", "bogus"]:
        for sort_desc in [True, False]:
            sort_cases += 1
            gs = _sort_audit_pairs(base_rows, sort_by, sort_desc)
            es = oracle_sort_pairs(base_rows, sort_by, sort_desc)
            if gs != es:
                report("_sort_audit_pairs", gs, es, (sort_by, sort_desc))
    print(f"_sort_audit_pairs: {sort_cases} cases")

    if mismatches:
        print(f"TOTAL MISMATCHES: {mismatches}")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())