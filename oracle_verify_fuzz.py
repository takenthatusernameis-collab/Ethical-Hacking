#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fuzz pure helpers.

This script verifies the pure report formatters in ethscan.fuzz against
stdlib-only oracles over a hostile input matrix.

Functions verified:
- format_fuzz_report_json
- format_fuzz_report_markdown
- format_fuzz_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``run_fuzz`` performs network I/O
(HTTP probing) and is intentionally out of scope.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any

from ethscan.fuzz import (
    format_fuzz_report_csv,
    format_fuzz_report_json,
    format_fuzz_report_markdown,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


_FORMULA_TRIGGERS = (
    "=", "+", "-", "@", "\t", "\r", "\n", "\x00", "＝", "＋", "－", "＠",
)


def oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of ethscan.fileio.sanitize_csv_cell.

    Neutralises CSV formula injection (CWE-1236): string cells whose first
    character (after stripping leading ASCII spaces) is a formula trigger are
    prefixed with a single quote unless they are purely numeric (float-parseable).
    Non-string values are unchanged.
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


def oracle_is_finding_status(status_code: object) -> bool:
    """Independent re-implementation of ethscan.fuzz._is_finding_status."""
    if not isinstance(status_code, int):
        return False
    if status_code == 404:
        return False
    if 500 <= status_code <= 599:
        return False
    if status_code == 429:
        return False
    return True


def oracle_format_fuzz_report_json(data: object) -> str:
    """Oracle for format_fuzz_report_json using stdlib only.

    Mirrors the implementation: json.dumps with default=str, no coercion.
    """
    return json.dumps(data, indent=2, default=str)


def oracle_format_fuzz_report_markdown(data: object) -> str:
    """Oracle for format_fuzz_report_markdown using stdlib only."""
    lines = ["# ethscan HTTP Fuzz Report", ""]
    if not isinstance(data, dict):
        lines.append("*No structured report data.*")
        return "\n".join(lines)
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Base URL:** {data.get('base_url', '')}")
    lines.append(f"- **Paths Tested:** {data.get('paths_tested', 0)}")
    findings_list = data.get("findings") or []
    if not isinstance(findings_list, list):
        findings_list = []
    lines.append(f"- **Findings:** {len(findings_list)}")
    lines.append("")

    if findings_list:
        lines.append("## Findings")
        lines.append("| Path | Status Code |")
        lines.append("|------|-------------|")
        for finding in findings_list:
            if not isinstance(finding, dict):
                continue
            code = finding.get("status_code", "N/A")
            path = finding.get("path", "")
            lines.append(f"| {path} | {code} |")
        lines.append("")

    lines.append("## All Results")
    lines.append("| Path | Status Code | Error |")
    lines.append("|------|-------------|-------|")
    all_results_list = data.get("all_results") or []
    if isinstance(all_results_list, list):
        for result in all_results_list:
            if not isinstance(result, dict):
                continue
            status_code = result.get("status_code")
            code = status_code if status_code is not None else "N/A"
            error = result.get("error") or ""
            lines.append(f"| {result.get('path', '')} | {code} | {error} |")
    return "\n".join(lines)


def _csv_row(writer: Any, cells: list[object]) -> None:
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in cells])


def oracle_format_fuzz_report_csv(data: object) -> str:
    """Oracle for format_fuzz_report_csv using stdlib only.

    Uses plain csv.writer plus the independent per-cell sanitizer (the
    implementation routes every cell through ethscan.fileio.SanitizingCSVWriter
    which applies sanitize_csv_cell per cell). Non-dict data yields the header
    only.
    """
    output = io.StringIO()
    writer = csv.writer(output)
    _csv_row(
        writer,
        [
            "target",
            "base_url",
            "path",
            "status_code",
            "error",
            "is_finding",
        ],
    )

    if isinstance(data, dict):
        findings = data.get("findings") or []
        all_results_data = data.get("all_results")
        target = data.get("target", "")
        base_url = data.get("base_url", "")
    else:
        findings = []
        all_results_data = None
        target = ""
        base_url = ""
    if not isinstance(findings, list):
        findings = []
    if not isinstance(all_results_data, list):
        all_results_data = []

    for result in all_results_data:
        if not isinstance(result, dict):
            continue
        status_code = result.get("status_code")
        is_finding = oracle_is_finding_status(status_code)
        _csv_row(
            writer,
            [
                target,
                base_url,
                result.get("path", ""),
                status_code if status_code is not None else "",
                result.get("error") or "",
                "true" if is_finding else "false",
            ],
        )

    # A findings section mirroring the Markdown report.
    if findings:
        _csv_row(writer, [])
        _csv_row(writer, ["finding_path", "finding_status_code"])
        for finding in findings:
            if isinstance(finding, dict):
                _csv_row(
                    writer,
                    [finding.get("path", ""), finding.get("status_code", "")],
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


def _hostile_path_values() -> list[object]:
    """Hostile values for a ``path`` field."""
    return [
        "",
        "/admin",
        "/nonexistent",
        "=cmd|A",
        None,
        1,
        3.14,
        True,
        [],
        {},
        b"bytes",
        bytearray(b"ab"),
        "\npath",
        '"/path"',
    ]


def _hostile_status_code_values() -> list[object]:
    """Hostile values for a ``status_code`` field."""
    return [
        None,
        200,
        201,
        301,
        403,
        404,
        429,
        500,
        503,
        -1,
        0,
        3.14,
        True,
        False,
        "200",
        "=cmd",
        [],
        {},
        b"bytes",
        bytearray(b"ab"),
    ]


def _hostile_error_values() -> list[object]:
    """Hostile values for an ``error`` field."""
    return [
        "",
        "Not Found",
        "Connection refused",
        "=cmd|A",
        "+cmd|A",
        None,
        0,
        3.14,
        True,
        False,
        [],
        {},
        b"bytes",
        bytearray(b"ab"),
        "\nerror",
    ]


def _hostile_findings_lists() -> list[object]:
    """Whole ``findings`` values (including non-list and hostile elements)."""
    well_formed = {"path": "/admin", "status_code": 200}
    lists: list[object] = [
        [well_formed],
        [],
        None,
        "not-a-list",
        5,
        [None],
        [42],
        ["text"],
        [{}],
        [{"path": "/x"}],
        [{"status_code": 200}],
        [{"path": None, "status_code": 200}],
        [{"path": "/x", "status_code": None}],
        [{"path": "/x", "status_code": "200"}],
        [{"path": "/x", "status_code": 404}],
        [{"path": "/x", "status_code": 500}],
        [{"path": "/x", "status_code": 429}],
        [{"path": "/x", "status_code": True}],
        [{"path": 1, "status_code": 200}],
        [{"path": "=cmd|A", "status_code": 200}],
        [{"path": "/x", "status_code": [1, 2]}],
        [{"path": "/x", "status_code": {"k": 1}}],
        [{"path": "/x", "status_code": b"raw"}],
        [{}, {}],
        [well_formed, None, 42],
        b"bytes",
        {"a": 1},
    ]
    return lists


def _hostile_results_lists() -> list[object]:
    """Whole ``all_results`` values (including non-list and hostile elements)."""
    well_formed = {"path": "/admin", "status_code": 200, "error": ""}
    lists: list[object] = [
        [well_formed],
        [],
        None,
        "not-a-list",
        5,
        [None],
        [42],
        ["text"],
        [{}],
        [{"path": "/x"}],
        [{"status_code": 200}],
        [{"path": None, "status_code": 200, "error": ""}],
        [{"path": "/x", "status_code": None, "error": ""}],
        [{"path": "/x", "status_code": "200", "error": ""}],
        [{"path": "/x", "status_code": 500, "error": ""}],
        [{"path": "/x", "status_code": 429, "error": ""}],
        [{"path": "/x", "status_code": 200, "error": None}],
        [{"path": "/x", "status_code": 200, "error": 0}],
        [{"path": "/x", "status_code": 200, "error": "=cmd|A"}],
        [{"path": "/x", "status_code": 200, "error": [1, 2]}],
        [{"path": "/x", "status_code": 200, "error": {"k": 1}}],
        [{"path": "/x", "status_code": 200, "error": b"raw"}],
        [{"path": "/x", "status_code": True, "error": ""}],
        [{"path": 1, "status_code": 200, "error": ""}],
        [{"path": "/x", "status_code": [1, 2], "error": ""}],
        [{}, {}, {}],
        [well_formed, None, "text"],
        b"bytes",
        {"a": 1},
    ]
    return lists


def generate_hostile_reports() -> list[object]:
    """Hostile top-level data values for the three report formatters."""
    reports: list[object] = []

    # Non-dict top-level data (markdown/csv coerce to empty; json passes through).
    reports.extend(
        [None, 0, 1, -3, 3.14, True, False, "report", b"bytes", [1, 2], {"k": "v"}]
    )

    base: dict[str, object] = {
        "target": "http://example.com",
        "base_url": "http://example.com",
        "paths_tested": 3,
        "findings": [{"path": "/admin", "status_code": 200}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": ""},
            {"path": "/nonexistent", "status_code": 404, "error": "Not Found"},
        ],
    }

    # One hostile scalar field at a time.
    for field in ("target", "base_url", "paths_tested"):
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # findings hostile shapes.
    for finding in _hostile_findings_lists():
        d = dict(base)
        d["findings"] = finding
        reports.append(d)

    # all_results hostile shapes.
    for result in _hostile_results_lists():
        d = dict(base)
        d["all_results"] = result
        reports.append(d)

    # Combined hostile: hostile findings and all_results at once.
    for finding in _hostile_findings_lists()[:8]:
        for result in _hostile_results_lists()[:8]:
            d = dict(base)
            d["findings"] = finding
            d["all_results"] = result
            reports.append(d)

    # Randomized reports over hostile field pools.
    rng = random.Random(20261206)
    path_pool = _hostile_path_values()
    status_pool = _hostile_status_code_values()
    error_pool = _hostile_error_values()
    for _ in range(2000):
        report: dict[str, object] = {}
        if rng.random() < 0.9:
            report["target"] = rng.choice(_HOSTILE_SCALARS + path_pool)
        if rng.random() < 0.9:
            report["base_url"] = rng.choice(_HOSTILE_SCALARS + path_pool)
        if rng.random() < 0.9:
            report["paths_tested"] = rng.choice(_HOSTILE_SCALARS)
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["findings"] = None
        elif pick == 1:
            report["findings"] = []
        elif pick == 2:
            report["findings"] = [
                {
                    "path": rng.choice(path_pool),
                    "status_code": rng.choice(status_pool),
                }
            ]
        elif pick == 3:
            report["findings"] = [
                {
                    "path": rng.choice(path_pool),
                    "status_code": rng.choice(status_pool),
                },
                {
                    "path": rng.choice(path_pool),
                    "status_code": rng.choice(status_pool),
                },
            ]
        elif pick == 4:
            report["findings"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["findings"] = rng.choice(_hostile_findings_lists())
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["all_results"] = None
        elif pick == 1:
            report["all_results"] = []
        elif pick == 2:
            report["all_results"] = [
                {
                    "path": rng.choice(path_pool),
                    "status_code": rng.choice(status_pool),
                    "error": rng.choice(error_pool),
                }
            ]
        elif pick == 3:
            report["all_results"] = [
                {
                    "path": rng.choice(path_pool),
                    "status_code": rng.choice(status_pool),
                    "error": rng.choice(error_pool),
                },
                {
                    "path": rng.choice(path_pool),
                    "status_code": rng.choice(status_pool),
                    "error": rng.choice(error_pool),
                },
            ]
        elif pick == 4:
            report["all_results"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["all_results"] = rng.choice(_hostile_results_lists())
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
        ("format_fuzz_report_json", format_fuzz_report_json, oracle_format_fuzz_report_json),
        (
            "format_fuzz_report_markdown",
            format_fuzz_report_markdown,
            oracle_format_fuzz_report_markdown,
        ),
        (
            "format_fuzz_report_csv",
            format_fuzz_report_csv,
            oracle_format_fuzz_report_csv,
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

    print("Verifying format_fuzz_report_{json,markdown,csv}...", file=sys.stderr)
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
