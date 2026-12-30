#!/usr/bin/env python3
"""Independent oracle verification for ethscan.report pure helpers.

This script verifies the pure helpers in ethscan.report against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- format_report_json
- format_report_markdown
- format_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure report formatters are verified. ``run_report``, ``scan_ports``,
``audit_passwords`` and ``_resolve_ports_and_defaults`` depend on network I/O,
password files or the scanner and are therefore out of scope for an offline
oracle. ``_as_list`` and ``_sort_audit_results`` are exercised indirectly
through the formatters; ``_parse_ports`` is a thin wrapper.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any, Callable

from ethscan.report import (
    CSV_COLUMNS,
    format_report_csv,
    format_report_json,
    format_report_markdown,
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


def _oracle_as_list(value: object) -> list[object]:
    """Coerce a list/tuple to a list, else return [] (mirrors _as_list)."""
    return list(value) if isinstance(value, (list, tuple)) else []


def oracle_format_report_json(data: object) -> str:
    """Oracle for format_report_json using stdlib only.

    Mirrors the implementation: json.dumps(data, indent=2, default=str) with
    no coercion of non-dict input.
    """
    return json.dumps(data, indent=2, default=str)


def oracle_format_report_markdown(data: object) -> str:
    """Oracle for format_report_markdown using stdlib only."""
    if not isinstance(data, dict):
        data = {}
    scan = data.get("scan", {}) or {}
    if not isinstance(scan, dict):
        scan = {}
    audit = data.get("audit", {}) or {}
    if not isinstance(audit, dict):
        audit = {}
    lines = ["# ethscan Report", ""]

    lines.append("## Port Scan")
    lines.append(f"- **Target:** {scan.get('target', '')}")
    lines.append(f"- **Ports Scanned:** {scan.get('ports_scanned', 0)}")
    open_ports = _oracle_as_list(scan.get("open_ports"))
    lines.append(
        f"- **Open Ports:** {', '.join(map(str, open_ports)) if open_ports else 'None'}"
    )
    lines.append(f"- **Open Only:** {'Yes' if scan.get('open_only') else 'No'}")
    lines.append("")
    lines.append("| Port | Status |")
    lines.append("|------|--------|")
    for detail in _oracle_as_list(scan.get("details")):
        if not isinstance(detail, dict):
            continue
        status = "Open" if detail.get("open") else "Closed"
        lines.append(f"| {detail.get('port', '')} | {status} |")
    lines.append("")

    lines.append("## Password Audit")
    lines.append(f"- **Passwords Audited:** {audit.get('passwords_audited', 0)}")
    if audit.get("min_length") is not None:
        lines.append(f"- **Min Length:** {audit['min_length']}")
    if audit.get("salt"):
        lines.append("- **Salt:** applied (prepended to password)")
    if audit.get("pepper"):
        lines.append("- **Pepper:** applied (HMAC key)")
    if audit.get("sort_by"):
        direction = "Descending" if audit.get("sort_desc") else "Ascending"
        lines.append(f"- **Sorted By:** {audit['sort_by']} ({direction})")
    lines.append("")
    if audit.get("results"):
        lines.append(
            "| Password | Length | Entropy | Common | Patterns | Too Short | Score | Verdict |"
        )
        lines.append("|----------|--------|---------|--------|----------|-----------|-------|---------|")
        for result in _oracle_as_list(audit.get("results")):
            if not isinstance(result, dict):
                continue
            too_short = "Yes" if result.get("too_short", False) else "No"
            lines.append(
                f"| {result.get('password', '')!r} | {result.get('length', 0)} | {result.get('entropy', 0.0)} | "
                f"{'Yes' if result.get('common', False) else 'No'} | {'Yes' if result.get('patterns', False) else 'No'} | "
                f"{too_short} | "
                f"{result.get('score', 0.0)} | {result.get('verdict', '')} |"
            )
    else:
        lines.append("*No passwords provided for audit.*")
    lines.append("")

    return "\n".join(lines)


def oracle_format_report_csv(data: object) -> str:
    """Oracle for format_report_csv using stdlib only.

    Coerces non-dict input to {}, writes the header row, then one row per scan
    detail and one row per audit result, sanitizing every cell (mirrors
    SanitizingCSVWriter).
    """
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, list(CSV_COLUMNS))

    scan = data.get("scan", {}) or {}
    if not isinstance(scan, dict):
        scan = {}
    for detail in _oracle_as_list(scan.get("details")):
        if not isinstance(detail, dict):
            continue
        _oracle_csv_row(
            writer,
            [
                "scan",
                detail.get("port", ""),
                "true" if detail.get("open") else "false",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ],
        )

    audit = data.get("audit", {}) or {}
    if not isinstance(audit, dict):
        audit = {}
    for result in _oracle_as_list(audit.get("results")):
        if not isinstance(result, dict):
            continue
        _oracle_csv_row(
            writer,
            [
                "audit",
                "",
                "",
                result.get("password", ""),
                result.get("length", 0),
                result.get("entropy", 0.0),
                "true" if result.get("common", False) else "false",
                "true" if result.get("patterns", False) else "false",
                "true" if result.get("too_short", False) else "false",
                result.get("score", 0.0),
                result.get("verdict", ""),
                "true" if result.get("salt", False) else "false",
                "true" if result.get("pepper", False) else "false",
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
        "report",
        b"bytes",
        [1, 2],
        float("nan"),
        float("inf"),
        bytearray(b"ab"),
        {"version": "1.0.0"},  # well-formed but not a report shape
    ]


_SCAN_SCALAR_FIELDS = ("target", "ports_scanned", "open_only")
_AUDIT_SCALAR_FIELDS = ("passwords_audited", "min_length", "salt", "pepper", "sort_by", "sort_desc")
_SCAN_LIST_FIELDS = ("open_ports", "details")
_AUDIT_LIST_FIELDS = ("results",)


def generate_hostile_report_reports() -> list[object]:
    """Hostile report dicts (nested scan/audit sections)."""
    reports: list[object] = []
    reports.extend(generate_hostile_top_level_values())

    base = {
        "scan": {
            "target": "example.com",
            "ports_scanned": 2,
            "open_ports": [80, 443],
            "details": [{"port": 80, "open": True}, {"port": 443, "open": False}],
            "open_only": False,
        },
        "audit": {
            "passwords_audited": 2,
            "min_length": 8,
            "salt": False,
            "pepper": False,
            "sort_by": "score",
            "sort_desc": True,
            "results": [
                {
                    "password": "alpha",
                    "length": 5,
                    "entropy": 2.0,
                    "common": False,
                    "patterns": False,
                    "too_short": True,
                    "score": 10.0,
                    "verdict": "very weak",
                    "salt": False,
                    "pepper": False,
                },
                {
                    "password": "beta",
                    "length": 8,
                    "entropy": 3.5,
                    "common": True,
                    "patterns": False,
                    "too_short": False,
                    "score": 40.0,
                    "verdict": "weak",
                    "salt": False,
                    "pepper": False,
                },
            ],
        },
    }

    base_result = {
        "password": "alpha",
        "length": 5,
        "entropy": 2.0,
        "common": False,
        "patterns": False,
        "too_short": True,
        "score": 10.0,
        "verdict": "very weak",
        "salt": False,
        "pepper": False,
    }

    # One hostile scalar field at a time (scan + audit sections).
    for section in ("scan", "audit"):
        fields: tuple[str, ...] = _SCAN_SCALAR_FIELDS if section == "scan" else _AUDIT_SCALAR_FIELDS
        for field in fields:
            for hostile in _HOSTILE_SCALARS:
                d = {"scan": dict(base["scan"]), "audit": dict(base["audit"])}
                d[section] = dict(d[section])
                d[section][field] = hostile
                reports.append(d)

    # One hostile list field at a time (scan.open_ports, scan.details, audit.results).
    _HOSTILE_LISTS: list[object] = [
        None,
        1,
        "text",
        {},
        [1, 2],
        [{"port": 80}],
        [None, 1],
        [80],
        [{"port": 80, "open": True}],
        [{"password": "p"}],
    ]
    for section in ("scan", "audit"):
        list_fields: tuple[str, ...] = _SCAN_LIST_FIELDS if section == "scan" else _AUDIT_LIST_FIELDS
        for field in list_fields:
            for hostile in _HOSTILE_LISTS:
                d = {"scan": dict(base["scan"]), "audit": dict(base["audit"])}
                d[section] = dict(d[section])
                d[section][field] = hostile
                reports.append(d)

    # Formula-injection values in attacker-controlled text cells.
    formula_passwords = ["=cmd", "+cmd", "-1", "@x", "\ttab", "\rcr", "=SUM(A1:A2)"]
    for pwd in formula_passwords:
        d = {"scan": dict(base["scan"]), "audit": dict(base["audit"])}
        d["audit"] = dict(d["audit"])
        d["audit"]["results"] = [{**base_result, "password": pwd}]
        reports.append(d)
        d2 = {"scan": dict(base["scan"]), "audit": dict(base["audit"])}
        d2["scan"] = dict(d2["scan"])
        d2["scan"]["target"] = pwd
        reports.append(d2)

    # Minimal / partial dicts.
    reports.extend(
        [
            {},
            {"scan": {"target": "x"}},
            {"audit": {"passwords_audited": 0}},
            {"scan": {}, "audit": {}},
            {"scan": None},
            {"audit": None},
            {"scan": {"target": "h", "ports_scanned": 0, "open_ports": [], "details": []}, "audit": {"passwords_audited": 0, "results": []}},
        ]
    )

    return reports


# Randomized reports over hostile field pools.
def generate_randomized_reports() -> list[object]:
    rng = random.Random(20261205)
    reports: list[object] = []
    for _ in range(2000):
        scan: dict[str, object] = {}
        for field in _SCAN_SCALAR_FIELDS + _SCAN_LIST_FIELDS:
            if rng.random() < 0.7:
                scan[field] = rng.choice(_HOSTILE_SCALARS)
        audit: dict[str, object] = {}
        for field in _AUDIT_SCALAR_FIELDS + _AUDIT_LIST_FIELDS:
            if rng.random() < 0.7:
                audit[field] = rng.choice(_HOSTILE_SCALARS)
        report: dict[str, object] = {}
        if rng.random() < 0.8:
            report["scan"] = scan
        if rng.random() < 0.8:
            report["audit"] = audit
        reports.append(report)
    return reports


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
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
            "format_report_json",
            format_report_json,
            oracle_format_report_json,
        ),
        (
            "format_report_markdown",
            format_report_markdown,
            oracle_format_report_markdown,
        ),
        (
            "format_report_csv",
            format_report_csv,
            oracle_format_report_csv,
        ),
    ]

    reports = generate_hostile_report_reports()
    randomized = generate_randomized_reports()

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
