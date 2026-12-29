#!/usr/bin/env python3
"""Independent oracle verification for ethscan.stale pure helpers.

This script verifies the pure helpers in ethscan.stale against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- _normalize_records
- format_stale_report_json
- format_stale_report_markdown
- format_stale_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any

from ethscan.stale import (
    _normalize_records,
    format_stale_report_csv,
    format_stale_report_json,
    format_stale_report_markdown,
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


def oracle_normalize_records(value: object) -> list[str]:
    """Oracle for _normalize_records using stdlib only.

    Coerces hostile A/AAAA/stale_reasons values into a list of strings:
    - list/tuple/set -> stringified elements
    - None/bytes/bytearray -> empty list
    - anything else -> single-element [str(value)]
    """
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value]
    if value is None or isinstance(value, (bytes, bytearray)):
        return []
    return [str(value)]


def oracle_format_stale_report_json(data: object) -> str:
    """Oracle for format_stale_report_json using stdlib only.

    Mirrors the implementation: no coercion, json.dumps with default=str.
    """
    return json.dumps(data, indent=2, default=str)


def _oracle_entry_row_stale_records_markdown(entry: object) -> str | None:
    """Render one markdown row for the "Stale Records" table (last col: reasons)."""
    if not isinstance(entry, dict):
        return None
    a_list = oracle_normalize_records(entry.get("A"))
    aaaa_list = oracle_normalize_records(entry.get("AAAA"))
    a_str = ", ".join(a_list) if a_list else "None"
    aaaa_str = ", ".join(aaaa_list) if aaaa_list else "None"
    cname_str = entry.get("CNAME") or "None"
    reasons = oracle_normalize_records(entry.get("stale_reasons"))
    reasons_str = "; ".join(reasons)
    return f"| {entry.get('domain', '')} | {a_str} | {aaaa_str} | {cname_str} | {reasons_str} |"


def _oracle_entry_row_all_results_markdown(entry: object) -> str | None:
    """Render one markdown row for the "All Results" table (last col: Yes/No)."""
    if not isinstance(entry, dict):
        return None
    a_list = oracle_normalize_records(entry.get("A"))
    aaaa_list = oracle_normalize_records(entry.get("AAAA"))
    a_str = ", ".join(a_list) if a_list else "None"
    aaaa_str = ", ".join(aaaa_list) if aaaa_list else "None"
    cname_str = entry.get("CNAME") or "None"
    stale_str = "Yes" if entry.get("stale") else "No"
    return f"| {entry.get('domain', '')} | {a_str} | {aaaa_str} | {cname_str} | {stale_str} |"


def _oracle_entry_row_csv(entry: object) -> list[object] | None:
    """Render one CSV row's cell values for an entry, or None for non-dict entries."""
    if not isinstance(entry, dict):
        return None
    a_list = oracle_normalize_records(entry.get("A"))
    aaaa_list = oracle_normalize_records(entry.get("AAAA"))
    a_str = ", ".join(a_list)
    aaaa_str = ", ".join(aaaa_list)
    cname_str = entry.get("CNAME") or ""
    stale_str = "true" if entry.get("stale") else "false"
    reasons = oracle_normalize_records(entry.get("stale_reasons"))
    reasons_str = "; ".join(reasons)
    return [
        entry.get("domain", ""),
        a_str,
        aaaa_str,
        cname_str,
        stale_str,
        reasons_str,
    ]


def oracle_format_stale_report_markdown(data: object) -> str:
    """Oracle for format_stale_report_markdown using stdlib only."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Stale DNS Record Detection Report", ""]
    lines.append(f"- **Total Checked:** {data.get('total_checked', 0)}")
    lines.append(f"- **Stale Records:** {data.get('stale_count', 0)}")
    lines.append(f"- **Fresh Records:** {data.get('fresh_count', 0)}")
    lines.append("")

    stale_results = data.get("stale_results") or []
    if isinstance(stale_results, list) and stale_results:
        lines.append("## Stale Records")
        lines.append("| Domain | A Records | AAAA Records | CNAME | Stale Reasons |")
        lines.append("|--------|-----------|--------------|-------|---------------|")
        for entry in stale_results:
            row = _oracle_entry_row_stale_records_markdown(entry)
            if row is not None:
                lines.append(row)
        lines.append("")

    results = data.get("results") or []
    if isinstance(results, list) and results:
        lines.append("## All Results")
        lines.append("| Domain | A Records | AAAA Records | CNAME | Stale |")
        lines.append("|--------|-----------|--------------|-------|-------|")
        for entry in results:
            row = _oracle_entry_row_all_results_markdown(entry)
            if row is not None:
                lines.append(row)
        lines.append("")

    return "\n".join(lines)


def oracle_format_stale_report_csv(data: object) -> str:
    """Oracle for format_stale_report_csv using stdlib only.

    Uses plain csv.writer plus the independent sanitizer (the implementation
    routes every cell through ethscan.fileio.SanitizingCSVWriter which applies
    sanitize_csv_cell per cell).
    """
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["domain", "A_records", "AAAA_records", "CNAME", "stale", "stale_reasons"])

    results = data.get("results", []) or []
    if isinstance(results, list):
        for entry in results:
            row = _oracle_entry_row_csv(entry)
            if row is not None:
                writer.writerow([oracle_sanitize_csv_cell(cell) for cell in row])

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
    [],
    {},
    b"bytes",
    bytearray(b"ab"),
]


def _hostile_entries() -> list[object]:
    """Entry dicts (and non-dicts) that may appear in stale_results/results."""
    well_formed = {
        "domain": "example.com",
        "A": ["1.1.1.1", "2.2.2.2"],
        "AAAA": ["2001:db8::1"],
        "CNAME": "alias.example.com",
        "stale": True,
        "stale_reasons": ["IP 1.1.1.1 unreachable"],
    }
    entries: list[object] = [
        well_formed,
        {},
        None,
        "not-a-dict",
        5,
        ["a", "b"],
        {"domain": None, "A": None, "AAAA": None, "CNAME": None, "stale": None, "stale_reasons": None},
        {
            "domain": 42,
            "A": 42,
            "AAAA": 42,
            "CNAME": 42,
            "stale": 42,
            "stale_reasons": 42,
        },
        {
            "domain": "hostile",
            "A": [None, 1, 2.5, True, ["nested"], {"k": 1}, b"raw"],
            "AAAA": None,
            "CNAME": None,
            "stale": False,
            "stale_reasons": ["reason", None, 3],
        },
        {
            "domain": "=cmd|A",
            "A": ["+cmd|A"],
            "AAAA": ["@cmd|A"],
            "CNAME": "-cmd|A",
            "stale": True,
            "stale_reasons": ["\tcmd|A", "\rcmd|A"],
        },
        {
            "domain": "example.com",
            "A": ["1.1.1.1"],
            "stale_reasons": ["reason"],
        },
        {
            "domain": "example.com",
            "AAAA": ["::1"],
            "CNAME": "cname.example.com",
            "stale_reasons": [],
        },
    ]
    return entries


def _hostile_lists() -> list[list[object]]:
    """Whole stale_results / results lists (including non-list and hostile shapes)."""
    entries = _hostile_entries()
    lists: list[list[object]] = [
        [],
        [entries[0]],
        [entries[0], entries[1]],
        entries,  # all entry shapes in one list
        [None],
        ["not-a-dict"],
        [5],
        [None, "skip", 5, {}],
        [entries[3], entries[4]],
    ]
    return lists


def generate_hostile_records_values() -> list[object]:
    """Hostile values for _normalize_records."""
    values: list[object] = list(_HOSTILE_SCALARS)
    values.extend([[], ["1.1.1.1"], ["1.1.1.1", None, 5, 2.5, ["nested"], {"k": 1}],
                   [], (), ("a", "b"), (1, 2), set(), {"x", "y"},
                   [None], [b"raw"], [{"a": 1}]])
    rng = random.Random(20261205)
    element_pool = _HOSTILE_SCALARS + [["nested"], {"k": 1}]
    for _ in range(3000):
        n = rng.randrange(0, 6)
        values.append([rng.choice(element_pool) for _ in range(n)])
        values.append((rng.choice(element_pool) for _ in range(n)))
    return values


def generate_hostile_reports() -> list[object]:
    """Hostile top-level data values for the three report formatters."""
    reports: list[object] = []

    # Non-dict top-level data (implementation guards markdown/csv; json passes through).
    reports.extend([None, 0, 1, -3, 3.14, True, False, "report", b"bytes", [1, 2], {"k": "v"}])

    base: dict[str, object] = {
        "total_checked": 0,
        "stale_count": 0,
        "fresh_count": 0,
        "stale_results": [],
        "results": [],
    }

    # One hostile field at a time (scalar fields).
    for field in ("total_checked", "stale_count", "fresh_count"):
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # stale_results hostile shapes (results stays empty/well-formed).
    for sr in _hostile_lists():
        d = dict(base)
        d["stale_results"] = sr
        reports.append(d)

    # results hostile shapes.
    for rs in _hostile_lists():
        d = dict(base)
        d["results"] = rs
        reports.append(d)

    # Combined hostile: both sections hostile at once.
    for sr in _hostile_lists()[:6]:
        for rs in _hostile_lists()[:6]:
            d = dict(base)
            d["stale_results"] = sr
            d["results"] = rs
            reports.append(d)

    # Randomized reports over hostile field pools.
    rng = random.Random(20261205)
    entry_pool = _hostile_entries()
    for _ in range(3000):
        report: dict[str, object] = {}
        if rng.random() < 0.9:
            report["total_checked"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["stale_count"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["fresh_count"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            pick = rng.randrange(0, 5)
            if pick == 0:
                report["stale_results"] = None
            elif pick == 1:
                report["stale_results"] = []
            elif pick == 2:
                report["stale_results"] = [rng.choice(entry_pool)]
            elif pick == 3:
                report["stale_results"] = [rng.choice(entry_pool), rng.choice(entry_pool)]
            else:
                report["stale_results"] = rng.choice(entry_pool)  # non-list
        if rng.random() < 0.8:
            pick = rng.randrange(0, 5)
            if pick == 0:
                report["results"] = None
            elif pick == 1:
                report["results"] = []
            elif pick == 2:
                report["results"] = [rng.choice(entry_pool)]
            elif pick == 3:
                report["results"] = [rng.choice(entry_pool), rng.choice(entry_pool)]
            else:
                report["results"] = rng.choice(entry_pool)  # non-list
        if rng.random() < 0.3:
            report["extra_hostile_key"] = {"nested": [None, 1, "x"]}
        reports.append(report)

    return reports


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def verify_normalize_records() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_records_values():
        try:
            ours = _normalize_records(value)
        except Exception as e:  # noqa: BLE001
            mismatches.append(("_normalize_records", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_normalize_records(value)
        except Exception as e:  # noqa: BLE001
            mismatches.append(("_normalize_records", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_normalize_records", _short(value), str(ours), str(oracle)))
    return mismatches


def _call(fn: Any, data: object) -> tuple[object | None, str | None]:
    try:
        return fn(data), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_formatters() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    spec = [
        ("format_stale_report_json", format_stale_report_json, oracle_format_stale_report_json),
        ("format_stale_report_markdown", format_stale_report_markdown, oracle_format_stale_report_markdown),
        ("format_stale_report_csv", format_stale_report_csv, oracle_format_stale_report_csv),
    ]
    for data in generate_hostile_reports():
        label = _short(data)
        for name, ours_fn, oracle_fn in spec:
            ours, ours_err = _call(ours_fn, data)
            oracle, oracle_err = _call(oracle_fn, data)
            if ours_err is not None or oracle_err is not None:
                mismatches.append((name, label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if ours != oracle:
                mismatches.append((name, label, str(ours), str(oracle)))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[_MISMATCH] = []

    print("Verifying _normalize_records...", file=sys.stderr)
    mismatches = verify_normalize_records()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying format_stale_report_{json,markdown,csv}...", file=sys.stderr)
    mismatches = verify_formatters()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    total = len(generate_hostile_records_values()) + len(generate_hostile_reports()) * 3
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
