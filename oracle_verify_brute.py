#!/usr/bin/env python3
"""Independent oracle verification for ethscan.brute pure formatters.

This script verifies the pure helpers in ethscan.brute against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- format_brute_report_json
- format_brute_report_markdown
- format_brute_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with a non-zero code if any oracle mismatch is found.

Only the pure report formatters are verified. ``run_brute``, the FTP/SSH
probing logic and anything touching the network or ``paramiko`` are out of
scope for an offline oracle.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any, Callable

from ethscan.brute import (
    format_brute_report_csv,
    format_brute_report_json,
    format_brute_report_markdown,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of ethscan.fileio.sanitize_csv_cell.

    Neutralises CSV formula injection (CWE-1236): string cells whose first
    character is one of = + - @ TAB CR are prefixed with a single quote unless
    they are purely numeric (float-parseable). Non-string values are unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if stripped and stripped[0] in ("=", "+", "-", "@", "\t", "\r", "\n", "\x00",
                                   "＝", "＋", "－", "＠"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def _oracle_csv_row(writer: Any, row: list[object]) -> None:
    """Write one CSV row, sanitizing every cell (mirrors SanitizingCSVWriter)."""
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in row])


def oracle_format_brute_report_json(data: object) -> str:
    """Oracle for format_brute_report_json using stdlib only.

    Mirrors the implementation: json.dumps(data, indent=2, default=str) with
    no coercion of non-dict input.
    """
    return json.dumps(data, indent=2, default=str)


def oracle_format_brute_report_markdown(data: object) -> str:
    """Oracle for format_brute_report_markdown using stdlib only.

    Re-implements the markdown layout: a header block of scalar fields, a
    ``## Successful Logins`` table (stringified username/password, or the
    ``*No successful logins.*`` fallback), then a ``## All Attempts`` table
    with username/password/success/error columns.
    """
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Brute Force Report", ""]
    lines.append(f"- **Target:** {data.get('target')}")
    lines.append(f"- **Host:** {data.get('host')}")
    lines.append(f"- **Protocol:** {data.get('protocol')}")
    lines.append(f"- **Port:** {data.get('port')}")
    lines.append(f"- **Attempts:** {data.get('attempts')}")
    lines.append(f"- **Successful Logins:** {data.get('successful_count')}")
    lines.append("")

    successful_obj = data.get("successful")
    successful: list[dict[str, object]] = (
        list(successful_obj) if isinstance(successful_obj, (list, tuple)) else []
    )

    lines.append("## Successful Logins")
    if successful:
        lines.append("| Username | Password |")
        lines.append("|----------|----------|")
        for entry in successful:
            if not isinstance(entry, dict):
                continue
            username = entry.get("username") or ""
            password = entry.get("password") or ""
            lines.append(f"| {username} | {password} |")
    else:
        lines.append("*No successful logins.*")
    lines.append("")

    results_obj = data.get("results")
    results: list[dict[str, object]] = (
        list(results_obj) if isinstance(results_obj, (list, tuple)) else []
    )

    lines.append("## All Attempts")
    lines.append("| Username | Password | Success | Error |")
    lines.append("|----------|----------|---------|-------|")
    for result in results:
        if not isinstance(result, dict):
            continue
        password = result.get("password") or ""
        success = "Yes" if result.get("success") else "No"
        error = result.get("error") or ""
        username = result.get("username") or ""
        lines.append(f"| {username} | {password} | {success} | {error} |")

    return "\n".join(lines)


def oracle_format_brute_report_csv(data: object) -> str:
    """Oracle for format_brute_report_csv using stdlib only.

    Coerces non-dict input to a header-only CSV, writes one row per attempt
    with columns username/password/success/error, sanitizing every cell
    (mirrors SanitizingCSVWriter).
    """
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, ["username", "password", "success", "error"])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    results_obj = data.get("results", [])
    results: list[dict[str, object]] = (
        list(results_obj) if isinstance(results_obj, (list, tuple)) else []
    )
    for result in results:
        if not isinstance(result, dict):
            continue
        username = result.get("username")
        password = result.get("password") or ""
        success = bool(result.get("success"))
        error = result.get("error") or ""
        _oracle_csv_row(
            writer,
            [
                "" if username is None else str(username),
                "" if password is None else str(password),
                "true" if success else "false",
                "" if error is None else str(error),
            ],
        )
    return output.getvalue().rstrip("\r\n")


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

_HOSTILE_SCALARS: list[object] = [
    None,
    0,
    1,
    -7,
    3.14,
    True,
    False,
    "",
    "text",
    "1.1.1.1",
    "=cmd",
    "+cmd",
    "-1",
    "@x",
    "\ttab",
    "\rcr",
    "a,b",
    '"quoted"',
    "line\nbreak",
    b"bytes",
    bytearray(b"ab"),
    float("nan"),
    float("inf"),
    float("-inf"),
    [],
    {},
    [1, 2],
    {"k": "v"},
]


def generate_hostile_top_level_values() -> list[object]:
    """Hostile non-dict top-level values for every formatter."""
    return [
        None,
        0,
        1,
        -3,
        3.14,
        True,
        False,
        "brute",
        b"bytes",
        [1, 2],
        float("nan"),
        float("inf"),
        bytearray(b"ab"),
        {"version": "1.0.0"},
    ]


def generate_hostile_brute_reports() -> list[object]:
    """Hostile brute-force report dicts (nested results/successful sections)."""
    reports: list[object] = []
    reports.extend(generate_hostile_top_level_values())

    base_successful: list[dict[str, object]] = [
        {"username": "admin", "password": "password123"},
    ]
    base_results: list[dict[str, object]] = [
        {"username": "admin", "password": "password123", "success": True, "error": ""},
        {"username": "root", "password": "wrong", "success": False, "error": "auth failed"},
    ]

    entry_fields: tuple[str, ...] = ("username", "password", "success", "error")
    top_level_fields: tuple[str, ...] = (
        "target",
        "host",
        "protocol",
        "port",
        "attempts",
        "successful_count",
    )

    def fresh() -> dict[str, object]:
        return {
            "target": "example.com",
            "host": "example.com",
            "protocol": "ftp",
            "port": 21,
            "attempts": 3,
            "successful_count": 1,
            "successful": [dict(e) for e in base_successful],
            "results": [dict(r) for r in base_results],
        }

    # One hostile scalar field at a time (per entry in results/successful).
    for section in ("results", "successful"):
        base_list = base_results if section == "results" else base_successful
        for field in entry_fields:
            for hostile in _HOSTILE_SCALARS:
                d = fresh()
                entries = [dict(e) for e in base_list]
                entries[0][field] = hostile
                d[section] = entries
                reports.append(d)

    # One hostile scalar field at a time (top-level fields).
    for field in top_level_fields:
        for hostile in _HOSTILE_SCALARS:
            d = fresh()
            d[field] = hostile
            reports.append(d)

    # One hostile list field at a time (results, successful).
    _HOSTILE_LISTS: list[object] = [
        None,
        1,
        "text",
        {},
        [1, 2],
        [{"username": "u"}],
        [None, 1],
        [80],
        [{"username": "u", "password": "p"}],
    ]
    for section in ("results", "successful"):
        for hostile in _HOSTILE_LISTS:
            d = fresh()
            d[section] = hostile
            reports.append(d)

    # Formula-injection values in attacker-controlled text cells.
    formula_values = ["=cmd", "+cmd", "-1", "@x", "\ttab", "\rcr", "=SUM(A1:A2)"]
    for fv in formula_values:
        d = fresh()
        d["results"] = [
            {**base_results[0], "username": fv},
            {**base_results[0], "password": fv},
            {**base_results[0], "error": fv},
        ]
        reports.append(d)

    # Minimal / partial dicts.
    reports.extend(
        [
            {},
            {"target": "x"},
            {"results": []},
            {"successful": []},
            {"results": None},
            {"successful": None},
            {
                "target": "h",
                "host": "h",
                "protocol": "ftp",
                "port": 21,
                "attempts": 0,
                "successful_count": 0,
                "results": [],
                "successful": [],
            },
        ]
    )

    return reports


# Randomized brute reports over hostile field pools.
def generate_randomized_brute_reports() -> list[object]:
    rng = random.Random(20261205)
    reports: list[object] = []
    for _ in range(2000):
        report: dict[str, object] = {}
        for field in ("target", "host", "protocol", "port", "attempts", "successful_count"):
            if rng.random() < 0.7:
                report[field] = rng.choice(_HOSTILE_SCALARS)
        for section in ("results", "successful"):
            if rng.random() < 0.7:
                entries: list[object] = []
                for _ in range(rng.randint(0, 3)):
                    entries.append(rng.choice(_HOSTILE_SCALARS))
                report[section] = entries
        reports.append(report)
    return reports


# ──────────────────────────────────────────────────────────────────────────────
# Verification helpers
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _call(fn: Callable[[Any], str], data: object) -> tuple[str | None, str | None]:
    try:
        return fn(data), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_formatters(
    name: str,
    ours_fn: Callable[[Any], str],
    oracle_fn: Callable[[Any], str],
    datasets: list[list[object]],
) -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for dataset in datasets:
        for data in dataset:
            label = _short(data)
            ours, ours_err = _call(ours_fn, data)
            oracle, oracle_err = _call(oracle_fn, data)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match; only a differing
                # error is a mismatch.
                if ours_err != oracle_err:
                    mismatches.append((name, label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if ours != oracle:
                mismatches.append((name, label, str(ours), str(oracle)))
    return mismatches


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    spec = [
        (
            "format_brute_report_json",
            format_brute_report_json,
            oracle_format_brute_report_json,
        ),
        (
            "format_brute_report_markdown",
            format_brute_report_markdown,
            oracle_format_brute_report_markdown,
        ),
        (
            "format_brute_report_csv",
            format_brute_report_csv,
            oracle_format_brute_report_csv,
        ),
    ]

    reports = generate_hostile_brute_reports()
    randomized = generate_randomized_brute_reports()

    all_mismatches: list[_MISMATCH] = []
    total_checks = 0

    for name, ours_fn, oracle_fn in spec:
        print(f"Verifying {name}...", file=sys.stderr)
        mismatches = verify_formatters(name, ours_fn, oracle_fn, [reports, randomized])
        all_mismatches.extend(mismatches)
        print(
            f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}",
            file=sys.stderr,
        )

    total_checks = len(reports) * 3 + len(randomized) * 3

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print(f"\n=== ALL VERIFICATIONS PASSED ({total_checks} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
