#!/usr/bin/env python3
"""Independent oracle verification for ethscan.passwords pure helpers.

Stdlib only. The oracles re-implement each helper's specification from
scratch using ``hashlib``/``hmac``/``re``/``math`` and are independent of the
implementation's internal helpers (e.g. the repeated-pattern oracle uses a
regex rather than the implementation's nested-loop scan). The audit report
formatters are rendered by independent stdlib builders (json/csv/markdown)
including an independent CWE-1236 CSV cell sanitizer.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import math
import random
import re
import string
import sys
from typing import Any, Callable, cast

from ethscan.passwords import (
    _character_pool,
    _compute_password_hash,
    _compute_peppered_hash,
    _sort_audit_pairs,
    estimate_entropy,
    evaluate_password,
    format_audit_report_csv,
    format_audit_report_json,
    format_audit_report_markdown,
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


def _call(fn: Callable[..., object], *args: object) -> tuple[str, object]:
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


def oracle_sort_pairs(
    results: list[tuple[str, dict[str, object]]],
    sort_by: object,
    sort_desc: object,
) -> list[tuple[str, dict[str, object]]]:
    if sort_by not in VALID_SORT_KEYS:
        return list(results)
    sort_by = cast(str, sort_by)
    defaults = {"score": 0.0, "verdict": "", "length": 0}

    def key(item: tuple[str, dict[str, object]]) -> Any:
        _, data = item
        value = data.get(sort_by)
        if value is None:
            value = defaults[sort_by]
        if sort_by == "verdict":
            return str(value).lower()
        return value

    return sorted(results, key=key, reverse=cast(bool, sort_desc))


def oracle_passwords_list(passwords: object) -> list[str]:
    """Oracle for the coercion shared by the audit formatters."""
    if isinstance(passwords, (list, tuple)):
        return [str(p) for p in passwords]
    if isinstance(passwords, str):
        return [passwords]
    return []


def oracle_audit_rows(
    results: object,
) -> list[tuple[str, dict[str, object]]]:
    """Oracle for the (password, eval_data) row coercion of the formatters."""
    rows: list[tuple[str, dict[str, object]]] = []
    if isinstance(results, (list, tuple)):
        for item in results:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                continue
            pwd, eval_data = item
            if not isinstance(pwd, str):
                pwd = str(pwd)
            rows.append((pwd, eval_data if isinstance(eval_data, dict) else {}))
    return rows


_FORMULA_TRIGGERS = (
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
    "\n",
    "\x00",
    "＝",
    "＋",
    "－",
    "＠",
)


def oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of the CWE-1236 cell sanitizer.

    String cells whose first character (after leading ASCII spaces) is a
    formula trigger are prefixed with a single quote unless the whole cell is
    float-parseable (purely numeric cells stay untouched). Non-strings are
    unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if stripped and stripped[0] in _FORMULA_TRIGGERS:
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def oracle_audit_row(
    pwd: str,
    eval_data: dict[str, object],
) -> dict[str, object]:
    """One rendered audit row, built field-by-field from the documented columns."""
    return {
        "password": pwd,
        "length": eval_data.get("length", 0),
        "entropy": eval_data.get("entropy", 0.0),
        "common": eval_data.get("common", False),
        "patterns": eval_data.get("patterns", False),
        "too_short": eval_data.get("too_short", False),
        "score": eval_data.get("score", 0.0),
        "verdict": eval_data.get("verdict", ""),
        "salt": eval_data.get("salt", False),
        "pepper": eval_data.get("pepper", False),
    }


def oracle_audit_report_json(
    passwords: object,
    results: object,
    min_length: object = None,
    sort_by: object = None,
    sort_desc: object = True,
    salt: object = None,
    pepper: object = None,
) -> str:
    """Oracle for format_audit_report_json (stdlib json.dumps only)."""
    report = {
        "passwords_audited": len(oracle_passwords_list(passwords)),
        "min_length": min_length,
        "salt": bool(salt),
        "pepper": bool(pepper),
        "sort_by": sort_by,
        "sort_desc": sort_desc,
        "results": [
            oracle_audit_row(pwd, eval_data)
            for pwd, eval_data in oracle_audit_rows(results)
        ],
    }
    return json.dumps(report, indent=2, default=str)


def oracle_audit_report_markdown(
    passwords: object,
    results: object,
    min_length: object = None,
    sort_by: object = None,
    sort_desc: object = True,
    salt: object = None,
    pepper: object = None,
) -> str:
    """Oracle for format_audit_report_markdown using list/f-string rendering."""
    rows = oracle_audit_rows(results)
    lines = ["# Password Audit Report", ""]
    lines.append(f"- **Passwords Audited:** {len(oracle_passwords_list(passwords))}")
    if min_length is not None:
        lines.append(f"- **Min Length:** {min_length}")
    if salt:
        lines.append("- **Salt:** applied (prepended to password)")
    if pepper:
        lines.append("- **Pepper:** applied (HMAC key)")
    if sort_by:
        direction = "Descending" if sort_desc else "Ascending"
        lines.append(f"- **Sorted By:** {sort_by} ({direction})")
    lines.append("")

    if rows:
        lines.append("| Password | Length | Entropy | Common | Patterns | Too Short | Score | Verdict |")
        lines.append("|----------|--------|---------|--------|----------|-----------|-------|---------|")
        for pwd, eval_data in rows:
            escaped_pwd = pwd.replace("|", "\\|")
            too_short = "Yes" if eval_data.get("too_short", False) else "No"
            lines.append(
                f"| {escaped_pwd} | {eval_data.get('length', 0)} | "
                f"{eval_data.get('entropy', 0.0)} | "
                f"{'Yes' if eval_data.get('common', False) else 'No'} | "
                f"{'Yes' if eval_data.get('patterns', False) else 'No'} | "
                f"{too_short} | "
                f"{eval_data.get('score', 0.0)} | "
                f"{eval_data.get('verdict', '')} |"
            )
    else:
        lines.append("*No passwords provided for audit.*")
    lines.append("")

    return "\n".join(lines)


def oracle_audit_report_csv(
    passwords: object,
    results: object,
    min_length: object = None,
    salt: object = None,
    pepper: object = None,
) -> str:
    """Oracle for format_audit_report_csv (csv.writer + independent sanitizer)."""
    rows = oracle_audit_rows(results)
    output = io.StringIO()
    writer = csv.writer(output)

    def write_row(cells: list[object]) -> None:
        writer.writerow([oracle_sanitize_csv_cell(cell) for cell in cells])

    write_row(
        [
            "password",
            "length",
            "entropy",
            "common",
            "patterns",
            "too_short",
            "score",
            "verdict",
            "salt",
            "pepper",
        ]
    )
    for pwd, eval_data in rows:
        write_row(
            [
                pwd,
                eval_data.get("length", 0),
                eval_data.get("entropy", 0.0),
                "true" if eval_data.get("common", False) else "false",
                "true" if eval_data.get("patterns", False) else "false",
                "true" if eval_data.get("too_short", False) else "false",
                eval_data.get("score", 0.0),
                eval_data.get("verdict", ""),
                "true" if eval_data.get("salt", False) else "false",
                "true" if eval_data.get("pepper", False) else "false",
            ]
        )
    return output.getvalue().rstrip("\r\n")


def _audit_hostile_evals() -> list[dict[str, object]]:
    return [
        {},
        {"length": None},
        {"length": "12"},
        {"length": True},
        {"length": 0},
        {"length": -3},
        {"length": 3.5},
        {"length": [1, 2]},
        {"length": {"a": 1}},
        {"length": b"\xff"},
        {"entropy": None},
        {"entropy": "high"},
        {"common": "yes"},
        {"common": 1},
        {"patterns": 0},
        {"too_short": ""},
        {"score": "high"},
        {"score": None},
        {"verdict": None},
        {"salt": []},
        {"pepper": {}},
        {
            "length": 1,
            "entropy": 2,
            "common": "yes",
            "patterns": 1,
            "too_short": 0,
            "score": "high",
            "verdict": None,
            "salt": [],
            "pepper": {},
        },
        {"extra": "ignored"},
        cast(dict[str, object], {1: "int key"}),
        {"length": {"nested": {"deep": [1, 2, {"x": None}]}}},
        {"length": object()},
    ]


def _audit_password_cases() -> list[object]:
    return [
        [],
        ["alpha", "password"],
        ("a", "b"),
        "single",
        None,
        42,
        b"bytes",
        {"a": 1},
        ["", "=1+1", "-1", "  -1", "\t=1", "＋1", "a|b", "café", "x" * 300],
        (1, 2.5, True, None),
        ["password", "correcthorsebatterystaple"],
    ]


def _audit_results_cases() -> list[object]:
    valid: list[tuple[str, dict[str, object]]] = [
        ("alpha", oracle_evaluate("alpha")),
        ("password", oracle_evaluate("password")),
        ("x", {}),
    ]
    hostile_evals = _audit_hostile_evals()
    cases: list[object] = [
        valid,
        tuple(valid),
        None,
        "not a list",
        42,
        {"a": 1},
        [("ok", {})],
        [("ok", {}), ("bad",)],
        [("bad",), ("ok", {})],
        ["not a tuple"],
        [("ok", {}), ("bad", {}, "extra")],
        [(b"bytespwd", {})],
        [(None, {})],
        [(3, {})],
        [("ok", None)],
        [("ok", [])],
        [("ok", "x")],
        [("ok", 7)],
        [("ok", {"length": [1, {"a": None}]})],
        [("ok", {1: "int key"})],
        [("ok", {"length": object()})],
    ]
    for ev in hostile_evals:
        cases.append([("hostile", ev)])
    for pwd in ["", "a|b", "=1+1", "-1", "  -1", "\t=1", "＋1"]:
        cases.append([(pwd, {}), ("other", {"length": 3, "verdict": "weak"})])
    return cases


def _audit_scalar_cases() -> list[tuple[object, ...]]:
    min_lengths: list[object] = [None, 0, 1, 4, 8, 100, -1, 3.5, "8", True, False]
    salts: list[object] = [None, "", "s", 0, 1, [], ["s"], False]
    sort_bys: list[object] = [None, "score", "verdict", "length", "bogus", 5, True]
    sort_descs: list[object] = [True, False, 0, 1, None, "yes"]
    cases: list[tuple[object, ...]] = []
    for min_length in min_lengths:
        for salt in salts:
            for pepper in [None, "", "p", 0, 1]:
                for sort_by in sort_bys:
                    for sort_desc in sort_descs:
                        cases.append(
                            (
                                ["alpha", "password"],
                                [("alpha", oracle_evaluate("alpha")),
                                 ("password", oracle_evaluate("password"))],
                                min_length,
                                sort_by,
                                sort_desc,
                                salt,
                                pepper,
                            )
                        )
    return cases


def _audit_random_cases(rng: random.Random, count: int) -> list[tuple[object, ...]]:
    password_pool = [
        "",
        "a",
        "password",
        "alpha",
        "a|b=c",
        "=1+1",
        "-1",
        "  -1",
        "\t=1",
        "＋1",
        "café",
        "x" * 120,
    ]
    eval_pool = _audit_hostile_evals() + [
        oracle_evaluate(pwd, min_length=m)
        for pwd in password_pool
        for m in (None, 4, 8)
    ]
    cases: list[tuple[object, ...]] = []
    for _ in range(count):
        n = rng.randint(0, 4)
        passwords = [rng.choice(password_pool) for _ in range(n)]
        results: list[object] = []
        for pwd in passwords:
            if rng.random() < 0.15:
                results.append((pwd, rng.choice(eval_pool)))
            elif rng.random() < 0.1:
                results.append(rng.choice(["bad", 1, None, ("short",)]))
            else:
                results.append((pwd, rng.choice(eval_pool)))
        cases.append(
            (
                rng.choice(password_pool) if rng.random() < 0.1 else passwords,
                results,
                rng.choice([None, 0, 4, 8, 100, -1, 3.5, "8", True]),
                rng.choice([None, "score", "verdict", "length", "bogus", 5]),
                rng.choice([True, False, 0, 1, None, "yes"]),
                rng.choice([None, "", "s", 0, 1, [], ["s"]]),
                rng.choice([None, "", "p", 0, 1]),
            )
        )
    return cases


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

    def report(label: str, got: object, exp: object, ctx: object) -> None:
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

    # Audit report formatters (json/markdown/csv)
    audit_cases: list[tuple[Any, ...]] = []
    audit_cases.extend(
        (passwords, results, None, None, True, None, None)
        for passwords in _audit_password_cases()
        for results in _audit_results_cases()
    )
    audit_cases.extend(_audit_scalar_cases())
    audit_cases.extend(_audit_random_cases(random.Random(98765), 2000))

    audit_checks = 0
    for idx, case in enumerate(audit_cases):
        passwords, results, min_length, sort_by, sort_desc, salt, pepper = case
        ctx = (
            idx,
            type(passwords).__name__,
            type(results).__name__,
            min_length,
            sort_by,
            sort_desc,
            salt,
            pepper,
        )
        g = format_audit_report_json(
            passwords, results, min_length, sort_by, sort_desc, salt, pepper
        )
        e = oracle_audit_report_json(
            passwords, results, min_length, sort_by, sort_desc, salt, pepper
        )
        audit_checks += 1
        if g != e:
            report("format_audit_report_json", g, e, ctx)
        g = format_audit_report_markdown(
            passwords, results, min_length, sort_by, sort_desc, salt, pepper
        )
        e = oracle_audit_report_markdown(
            passwords, results, min_length, sort_by, sort_desc, salt, pepper
        )
        audit_checks += 1
        if g != e:
            report("format_audit_report_markdown", g, e, ctx)
        g = format_audit_report_csv(passwords, results, min_length, salt, pepper)
        e = oracle_audit_report_csv(passwords, results, min_length, salt, pepper)
        audit_checks += 1
        if g != e:
            report("format_audit_report_csv", g, e, ctx)
    print(
        f"audit report formatters: {audit_checks} checks "
        f"across {len(audit_cases)} cases"
    )

    if mismatches:
        print(f"TOTAL MISMATCHES: {mismatches}")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())