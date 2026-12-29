#!/usr/bin/env python3
"""Independent oracle verification for ethscan.headers pure helpers.

This script verifies the pure formatter functions in ethscan.headers against
stdlib oracles over a hostile input matrix.

Functions verified:
- format_headers_report_json
- format_headers_report_markdown
- format_headers_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any, NamedTuple

from ethscan.headers import (
    format_headers_report_csv,
    format_headers_report_json,
    format_headers_report_markdown,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

SECURITY_HEADERS: tuple[str, ...] = (
    "Content-Security-Policy",
    "X-Content-Type-Options",
    "X-Frame-Options",
    "Strict-Transport-Security",
    "Referrer-Policy",
    "Permissions-Policy",
    "X-XSS-Protection",
)


def _sanitize_csv_cell(value: object) -> object:
    """Oracle for ethscan.fileio.sanitize_csv_cell (stdlib only)."""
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


def _csv_rows(rows: list[list[object]]) -> str:
    """Render rows with a sanitizing csv writer (stdlib only)."""
    output = io.StringIO()
    writer = csv.writer(output)
    for row in rows:
        writer.writerow([_sanitize_csv_cell(cell) for cell in row])
    return output.getvalue().rstrip("\r\n")


def oracle_format_headers_report_json(data: object) -> str:
    """Oracle for format_headers_report_json using stdlib only."""
    return json.dumps(data, indent=2, default=str)


def _security_headers_lines(sh: object) -> list[str]:
    """Oracle rendering of the security-headers section."""
    lines: list[str] = []
    if not isinstance(sh, dict):
        return lines
    lines.append("## Security Headers")
    lines.append(f"- Present: {sh.get('present_count', 0)}/{sh.get('total', 0)}")
    present = sh.get("present") or []
    missing = sh.get("missing") or []
    if isinstance(present, list) and present:
        lines.append("- Present headers:")
        for header in present:
            lines.append(f"  - `{header}`")
    if isinstance(missing, list) and missing:
        lines.append("- Missing headers:")
        for header in missing:
            lines.append(f"  - `{header}`")
    return lines


def oracle_format_headers_report_markdown(data: object) -> str:
    """Oracle for format_headers_report_markdown using stdlib only."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Security Headers Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Port:** {data.get('port', '')}")
    lines.append(f"- **HTTPS:** {'Yes' if data.get('secure') else 'No'}")
    if data.get("error"):
        lines.append(f"- **Error:** {data.get('error')}")
    status = data.get("status")
    if status is not None:
        lines.append(f"- **Status:** {status}")
    lines.append("")
    lines.extend(_security_headers_lines(data.get("security_headers") or {}))
    lines.append("")
    findings = data.get("findings") or []
    if isinstance(findings, list) and findings:
        lines.append("## Findings")
        for f in findings:
            lines.append(f"- {f}")
        lines.append("")
    return "\n".join(lines)


def oracle_format_headers_report_csv(data: object) -> str:
    """Oracle for format_headers_report_csv using stdlib only."""
    if not isinstance(data, dict):
        data = {}
    sh = data.get("security_headers") or {}
    if not isinstance(sh, dict):
        sh = {}
    rows: list[list[object]] = [
        ["field", "value"],
        ["target", data.get("target", "")],
        ["host", data.get("host", "")],
        ["port", data.get("port", "")],
        ["https", "true" if data.get("secure") else "false"],
        ["error", data.get("error") or ""],
    ]
    status = data.get("status")
    if status is not None:
        rows.append(["status", status])
    rows.extend([
        ["present_count", sh.get("present_count", 0)],
        ["missing_count", sh.get("missing_count", 0)],
        ["total", sh.get("total", 0)],
        [],
        ["header", "status"],
    ])
    present = sh.get("present")
    if isinstance(present, list):
        for header in present:
            rows.append([header, "present"])
    missing = sh.get("missing")
    if isinstance(missing, list):
        for header in missing:
            rows.append([header, "missing"])
    findings = data.get("findings")
    if isinstance(findings, list) and findings:
        rows.append([])
        rows.append(["finding"])
        for finding in findings:
            rows.append([finding])
    return _csv_rows(rows)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class HeadersCase(NamedTuple):
    data: object
    desc: str


def _hostile_values() -> list[object]:
    return [
        None,
        "",
        "   ",
        0,
        1,
        2.5,
        True,
        False,
        [],
        {},
        "text",
        "x" * 10000,
        "\x00\x01\x09\x0a\x0d\x1f\x7f",
        "=evil",
        "+evil",
        "-evil",
        "@evil",
        '\tevul',
        "a\rb",
        ["a", None, 1, 2.5, ["nested"], {"k": "v"}, True],
        {"a": 1},
    ]


def generate_headers_inputs() -> list[HeadersCase]:
    """Generate a comprehensive hostile matrix of report data dicts."""
    cases: list[HeadersCase] = []

    # Non-dict top-level data
    top_level_values: list[object] = [None, "", 0, [], "text", True]
    for value in top_level_values:
        cases.append(HeadersCase(value, f"top_level_{type(value).__name__}"))

    # Empty / minimal dict
    cases.append(HeadersCase({}, "empty"))
    cases.append(HeadersCase({"target": "https://example.com"}, "target_only"))

    # Well-formed full report
    full = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {"content-security-policy": "default-src 'self'"},
        "security_headers": {
            "present": ["Content-Security-Policy", "X-Frame-Options"],
            "missing": [h for h in SECURITY_HEADERS
                        if h not in ("Content-Security-Policy", "X-Frame-Options")],
            "total": len(SECURITY_HEADERS),
            "present_count": 2,
            "missing_count": len(SECURITY_HEADERS) - 2,
        },
        "error": None,
        "status": 200,
        "findings": ["Web server version: 1.3.3"],
    }
    cases.append(HeadersCase(full, "well_formed_full"))

    # Missing every optional field
    cases.append(HeadersCase({
        "target": "example.com",
    }, "minimal_target_only"))

    # Hostile top-level scalar fields
    hostile_values: list[object] = _hostile_values()
    for key in ("target", "host", "port", "error"):
        for value in hostile_values:
            cases.append(HeadersCase({key: value}, f"{key}_{repr(value)[:24]}"))

    # secure / status hostile
    for value in hostile_values:
        cases.append(HeadersCase({"secure": value}, f"secure_{repr(value)[:24]}"))
        cases.append(HeadersCase({"status": value}, f"status_{repr(value)[:24]}"))

    # security_headers hostile shapes
    sh_shapes: list[object] = [
        None, "", 0, 1, 2.5, True, [], "str",
        {},
        {"present_count": 0, "missing_count": 0, "total": 0},
        {"present": [], "missing": []},
        {"present": ["X-Frame-Options"], "missing": []},
        {"present": [], "missing": ["Content-Security-Policy"]},
        {"present": ["X-Frame-Options", None, 1], "missing": ["CSP"]},
        {"present": ["X-Frame-Options"], "missing": [None, 1, 2.5]},
        {"present": ["a", "b"], "missing": ["c"], "present_count": 2, "total": 3,
         "missing_count": 1},
        {"present": ["X-Frame-Options"], "missing": ["CSP"],
         "present_count": "many", "missing_count": None, "total": []},
    ]
    for sh in sh_shapes:
        cases.append(HeadersCase({"security_headers": sh}, f"security_headers_{repr(sh)[:20]}"))

    # findings hostile shapes
    findings_shapes: list[object] = [
        None, "", 0, 1, 2.5, True, {}, "finding",
        [], ["ok"], ["Web server version: 1.3.3"],
        [None, 1, 2.5, ["nested"], {"k": "v"}, True, "ok"],
        [None],
        [1],
        ["a", None, "b"],
    ]
    for findings in findings_shapes:
        cases.append(HeadersCase({"findings": findings}, f"findings_{repr(findings)[:20]}"))

    # Combined hostile: all fields hostile at once
    combined = {
        "target": "\x00evil",
        "host": ["hostile"],
        "port": None,
        "secure": {"not": "a bool"},
        "error": 123,
        "status": "not-an-int",
        "headers": {"server": None},
        "security_headers": [None, 1],
        "findings": {"not": "a list"},
    }
    cases.append(HeadersCase(combined, "combined_hostile"))

    # control characters everywhere
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        cases.append(HeadersCase({"target": f"target{c}here", "error": f"err{c}"},
                                 f"control_{ord(c)}"))
        cases.append(HeadersCase({"findings": [f"f{c}inding"], "security_headers": {
            "present": [f"p{c}resent"], "missing": [f"m{c}issing"]}},
                                 f"control_multi_{ord(c)}"))

    # formula-injection cells (CSV-specific)
    for bad in ["=cmd", "+cmd", "-cmd", "@cmd", "\ttab", "\rcr"]:
        cases.append(HeadersCase({"target": bad}, f"formula_{bad[:6]}"))
        cases.append(HeadersCase({"findings": [bad]}, f"formula_finding_{bad[:6]}"))
        cases.append(HeadersCase({"security_headers": {"present": [bad], "missing": [bad]}},
                                 f"formula_sh_{bad[:6]}"))

    # Randomized data dicts
    rng = random.Random(20261205 + 9)
    keys = ["target", "host", "port", "secure", "error", "status",
            "headers", "security_headers", "findings"]
    for trial in range(400):
        data: dict[str, object] = {}
        for key in keys:
            if rng.random() < 0.4:
                data[key] = rng.choice(_hostile_values())
        if rng.random() < 0.3 and "security_headers" not in data:
            security_headers_shape: dict[str, object] = {}
            for skey in ("present", "missing", "present_count",
                         "missing_count", "total"):
                if rng.random() < 0.5:
                    security_headers_shape[skey] = rng.choice(_hostile_values())
            data["security_headers"] = security_headers_shape
        cases.append(HeadersCase(data, f"random_{trial}"))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _call(fn: Any, data: object) -> tuple[object | None, Exception | None]:
    """Call a formatter, returning (output, exception) — never raises itself."""
    try:
        return fn(data), None
    except Exception as exc:  # noqa: BLE001
        return None, exc


def _compare(
    desc: str,
    ours: object,
    our_exc: Exception | None,
    oracle: object,
    oracle_exc: Exception | None,
) -> tuple[str, str, str] | None:
    """Return a mismatch tuple when the two implementations disagree.

    Two implementations that both reject the same input with the same
    exception type agree; only a difference in outcome or exception type is
    a mismatch.
    """
    if our_exc is not None and oracle_exc is not None:
        if type(our_exc) is type(oracle_exc):
            return None
        return (
            desc,
            f"EXCEPTION ours={type(our_exc).__name__} "
            f"oracle={type(oracle_exc).__name__}",
            "ORACLE_N/A",
        )
    if our_exc is not None or oracle_exc is not None:
        return (
            desc,
            "EXCEPTION "
            f"ours={type(our_exc).__name__ if our_exc else None} "
            f"oracle={type(oracle_exc).__name__ if oracle_exc else None}",
            "ORACLE_N/A",
        )
    if ours != oracle:
        return (desc, str(ours), str(oracle))
    return None


def verify_json() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_headers_inputs():
        our_out, our_exc = _call(format_headers_report_json, case.data)
        oracle_out, oracle_exc = _call(oracle_format_headers_report_json, case.data)
        mismatch = _compare(case.desc, our_out, our_exc, oracle_out, oracle_exc)
        if mismatch is not None:
            mismatches.append(mismatch)
    return mismatches


def verify_markdown() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_headers_inputs():
        our_out, our_exc = _call(format_headers_report_markdown, case.data)
        oracle_out, oracle_exc = _call(oracle_format_headers_report_markdown, case.data)
        mismatch = _compare(case.desc, our_out, our_exc, oracle_out, oracle_exc)
        if mismatch is not None:
            mismatches.append(mismatch)
    return mismatches


def verify_csv() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_headers_inputs():
        our_out, our_exc = _call(format_headers_report_csv, case.data)
        oracle_out, oracle_exc = _call(oracle_format_headers_report_csv, case.data)
        mismatch = _compare(case.desc, our_out, our_exc, oracle_out, oracle_exc)
        if mismatch is not None:
            mismatches.append(mismatch)
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("format_headers_report_json", verify_json()),
        ("format_headers_report_markdown", verify_markdown()),
        ("format_headers_report_csv", verify_csv()),
    ]

    total_cases = len(generate_headers_inputs())
    for func_name, mismatches in checks:
        if mismatches:
            all_mismatches.extend([(func_name,) + m for m in mismatches])
            print(f"  FAIL: {func_name}: {len(mismatches)} mismatches", file=sys.stderr)
        else:
            print(f"  OK: {func_name} ({total_cases} cases)", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours}, oracle={oracle}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print(f"\n=== ALL VERIFICATIONS PASSED "
          f"({total_cases} cases x 3 formatters) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
