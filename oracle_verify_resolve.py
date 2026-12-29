#!/usr/bin/env python3
"""Independent oracle verification for ethscan.resolve pure helpers.

This script verifies the pure report formatters in ethscan.resolve against
stdlib-only oracles over a hostile input matrix.

Functions verified:
- format_resolve_report_json
- format_resolve_report_markdown
- format_resolve_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``run_resolve`` performs network I/O
(DNS resolution) and is intentionally out of scope.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any

from ethscan.resolve import (
    format_resolve_report_csv,
    format_resolve_report_json,
    format_resolve_report_markdown,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of ethscan.fileio.sanitize_csv_cell.

    Neutralises CSV formula injection (CWE-1236): string cells whose first
    character (after stripping leading ASCII spaces) is one of = + - @ TAB CR
    LF NUL or a full-width variant are prefixed with a single quote unless they
    are purely numeric (float-parseable). Non-string values are unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if stripped and stripped[0] in (
        "=", "+", "-", "@", "\t", "\r", "\n", "\x00", "＝", "＋", "－", "＠",
    ):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def oracle_format_resolve_report_json(data: object) -> str:
    """Oracle for format_resolve_report_json using stdlib only.

    Mirrors the implementation: no coercion, json.dumps with default=str.
    Non-dict serializable values pass through; non-serializable values raise.
    """
    return json.dumps(data, indent=2, default=str)


def oracle_as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _escape(value: str) -> str:
    return value.replace("|", "\\|")


def oracle_format_resolve_report_markdown(data: object) -> str:
    """Oracle for format_resolve_report_markdown using stdlib only."""
    data = oracle_as_dict(data)
    records_obj = data.get("records")
    records = records_obj if isinstance(records_obj, dict) else {}
    lines = ["# ethscan DNS Forward/Reverse Resolution Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Normalized:** {data.get('normalized', '')}")
    lines.append(
        f"- **Type:** {'IP Address' if data.get('is_ip') else 'Domain Name'}"
    )
    record_types_queried = data.get("record_types_queried", [])
    if isinstance(record_types_queried, (list, tuple, set)):
        lines.append(
            f"- **Record Types Queried:** {', '.join(str(r) for r in record_types_queried)}"
        )
    else:
        lines.append(f"- **Record Types Queried:** {record_types_queried}")
    dnspython_available = data.get("dnspython_available", False)
    lines.append(
        f"- **dnspython Available:** {'Yes' if dnspython_available else 'No (stdlib only)'}"
    )
    server = data.get("server")
    if server:
        lines.append(f"- **Custom Resolver:** {server}")
    lines.append("")

    for rtype, values in records.items():
        lines.append(f"## {rtype} Records")
        if values:
            if isinstance(values, (list, tuple, set)):
                for value in values:
                    lines.append(f"- {_escape(str(value))}")
            else:
                lines.append(f"- {_escape(str(values))}")
        else:
            lines.append("*No records found*")
        lines.append("")
    return "\n".join(lines)


def oracle_format_resolve_report_csv(data: object) -> str:
    """Oracle for format_resolve_report_csv using stdlib only.

    Uses plain csv.writer plus the independent sanitizer (the implementation
    routes every cell through ethscan.fileio.SanitizingCSVWriter which applies
    sanitize_csv_cell per cell). Non-dict data yields the header only.
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            oracle_sanitize_csv_cell("target"),
            oracle_sanitize_csv_cell("normalized"),
            oracle_sanitize_csv_cell("record_type"),
            oracle_sanitize_csv_cell("record_value"),
        ]
    )
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    records_obj = data.get("records") or {}
    records: dict[object, object] = records_obj if isinstance(records_obj, dict) else {}
    target = data.get("target", "")
    normalized = data.get("normalized", "")
    for rtype, values in records.items():
        record_type = str(rtype)
        if isinstance(values, (list, tuple, set)):
            for value in values:
                writer.writerow(
                    [
                        oracle_sanitize_csv_cell(target),
                        oracle_sanitize_csv_cell(normalized),
                        oracle_sanitize_csv_cell(record_type),
                        oracle_sanitize_csv_cell(str(value)),
                    ]
                )
        elif values is not None:
            writer.writerow(
                [
                    oracle_sanitize_csv_cell(target),
                    oracle_sanitize_csv_cell(normalized),
                    oracle_sanitize_csv_cell(record_type),
                    oracle_sanitize_csv_cell(str(values)),
                ]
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
    [],
    {},
    b"bytes",
    bytearray(b"ab"),
]


def _hostile_records_values() -> list[object]:
    """Hostile values for a single record type's ``values`` field."""
    return [
        None,
        0,
        1,
        3.14,
        True,
        False,
        "",
        "1.1.1.1",
        "=cmd|A",
        ["1.1.1.1", "2.2.2.2"],
        [None, 1, 2.5, True, ["nested"], {"k": 1}, b"raw"],
        {},
        {"A": ["1.1.1.1"]},
        b"bytes",
        bytearray(b"ab"),
        ("1.1.1.1", "2.2.2.2"),
        {"1.1.1.1"},
    ]


def _hostile_records_dicts() -> list[object]:
    """Whole ``records`` dict values (including non-dict and hostile shapes)."""
    well_formed = {"A": ["1.1.1.1"], "AAAA": ["2001:db8::1"]}
    dicts: list[object] = [
        well_formed,
        {},
        None,
        "not-a-dict",
        5,
        ["a", "b"],
        {"A": None},
        {"A": 42},
        {"A": "=cmd|A"},
        {"A": [None, 1, 2.5, ["nested"], {"k": 1}, b"raw"]},
        {"A": [], "AAAA": None, "MX": 42},
        {"=cmd|A": ["+cmd|A"], "@x": ["-cmd|x"]},
        {b"bytes": ["1.1.1.1"]},
        {("tuple", "key"): ["1.1.1.1"]},
    ]
    return dicts


def generate_hostile_records_values() -> list[object]:
    """Hostile values for a single record type's values field (incl. random)."""
    values: list[object] = list(_hostile_records_values())
    rng = random.Random(20261205)
    element_pool = _HOSTILE_SCALARS + [["nested"], {"k": 1}, b"raw"]
    for _ in range(2000):
        n = rng.randrange(0, 6)
        values.append([rng.choice(element_pool) for _ in range(n)])
        values.append(tuple(rng.choice(element_pool) for _ in range(n)))
    return values


def generate_hostile_reports() -> list[object]:
    """Hostile top-level data values for the three report formatters."""
    reports: list[object] = []

    # Non-dict top-level data (markdown/csv coerce to {}; json passes through).
    reports.extend([None, 0, 1, -3, 3.14, True, False, "report", b"bytes", [1, 2], {"k": "v"}])

    base: dict[str, object] = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A", "AAAA"],
        "records": {},
        "dnspython_available": False,
        "server": None,
    }

    # One hostile field at a time (scalar fields).
    for field in ("target", "normalized", "is_ip", "dnspython_available", "server"):
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # record_types_queried hostile shapes.
    for hostile in _HOSTILE_SCALARS + [["A", "MX"], ("A",), {"A": 1}, b"x"]:
        d = dict(base)
        d["record_types_queried"] = hostile
        reports.append(d)

    # records hostile shapes.
    for rec in _hostile_records_dicts():
        d = dict(base)
        d["records"] = rec
        reports.append(d)

    # Combined hostile: both scalar fields and records hostile at once.
    for rec in _hostile_records_dicts()[:6]:
        for hostile in _HOSTILE_SCALARS[:6]:
            d = dict(base)
            d["target"] = hostile
            d["records"] = rec
            reports.append(d)

    # Randomized reports over hostile field pools.
    rng = random.Random(20261205)
    record_pool = _hostile_records_dicts()
    for _ in range(2000):
        report: dict[str, object] = {}
        if rng.random() < 0.9:
            report["target"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["normalized"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["is_ip"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["dnspython_available"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["server"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            pick = rng.randrange(0, 5)
            if pick == 0:
                report["record_types_queried"] = None
            elif pick == 1:
                report["record_types_queried"] = ["A", "AAAA"]
            elif pick == 2:
                report["record_types_queried"] = "A"
            elif pick == 3:
                report["record_types_queried"] = ["A", "MX", "NS"]
            else:
                report["record_types_queried"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            pick = rng.randrange(0, 5)
            if pick == 0:
                report["records"] = None
            elif pick == 1:
                report["records"] = {}
            elif pick == 2:
                report["records"] = {"A": rng.choice(_hostile_records_values())}
            elif pick == 3:
                report["records"] = rng.choice(record_pool)
            else:
                report["records"] = rng.choice(_HOSTILE_SCALARS)  # non-dict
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


def _outcome(fn: Any, data: object) -> tuple[str, object | None, str | None]:
    """Run fn(data); return ('ok', output, None) or ('exc', None, type name)."""
    try:
        return ("ok", fn(data), None)
    except Exception:  # noqa: BLE001
        return ("exc", None, sys.exc_info()[1].__class__.__name__)


def verify_formatters() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    spec = [
        ("format_resolve_report_json", format_resolve_report_json, oracle_format_resolve_report_json),
        (
            "format_resolve_report_markdown",
            format_resolve_report_markdown,
            oracle_format_resolve_report_markdown,
        ),
        (
            "format_resolve_report_csv",
            format_resolve_report_csv,
            oracle_format_resolve_report_csv,
        ),
    ]
    for data in generate_hostile_reports():
        label = _short(data)
        for name, ours_fn, oracle_fn in spec:
            _, ours_out, ours_exc = _outcome(ours_fn, data)
            _, oracle_out, oracle_exc = _outcome(oracle_fn, data)
            if ours_exc is not None or oracle_exc is not None:
                # Both raising the same exception type is identical behaviour;
                # only a one-sided raise, or differing exception types, mismatch.
                if (
                    ours_exc is not None
                    and oracle_exc is not None
                    and ours_exc == oracle_exc
                ):
                    continue
                mismatches.append(
                    (
                        name,
                        label,
                        f"EXCEPTION {ours_exc}" if ours_exc else str(ours_out),
                        f"EXCEPTION {oracle_exc}" if oracle_exc else str(oracle_out),
                    )
                )
                continue
            if ours_out != oracle_out:
                mismatches.append((name, label, str(ours_out), str(oracle_out)))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[_MISMATCH] = []

    print("Verifying format_resolve_report_{json,markdown,csv}...", file=sys.stderr)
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

    total = len(generate_hostile_reports()) * 3
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
