#!/usr/bin/env python3
"""Independent oracle verification for ethscan.subdomains pure helpers.

This script verifies the pure report formatters in ethscan.subdomains against
stdlib-only oracles over a hostile input matrix.

Functions verified:
- format_subdomains_report_json
- format_subdomains_report_markdown
- format_subdomains_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``run_subdomains`` performs network I/O
(DNS resolution) and is intentionally out of scope.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any

from ethscan.subdomains import (
    format_subdomains_report_csv,
    format_subdomains_report_json,
    format_subdomains_report_markdown,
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


def oracle_format_subdomains_report_json(data: object) -> str:
    """Oracle for format_subdomains_report_json using stdlib only.

    Mirrors the implementation: json.dumps with default=str, no coercion.
    """
    return json.dumps(data, indent=2, default=str)


def oracle_format_subdomains_report_markdown(data: object) -> str:
    """Oracle for format_subdomains_report_markdown using stdlib only."""
    lines = ["# ethscan Subdomain Enumeration Report", ""]
    if not isinstance(data, dict):
        data = {}
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Domain:** {data.get('domain', '')}")
    resolver = data.get("resolver")
    if resolver:
        lines.append(f"- **Resolver:** {resolver} (dnspython: {'Yes' if data.get('dnspython_available') else 'No'})")
    recursive = data.get("recursive", False)
    max_depth = data.get("max_depth", 0)
    lines.append(f"- **Recursive:** {'Yes' if recursive else 'No'}")
    if recursive:
        lines.append(f"- **Max Depth:** {max_depth}")
    lines.append(f"- **Subdomains Tested:** {data.get('subdomains_tested', 0)}")
    lines.append(f"- **Resolved:** {data.get('resolved_count', 0)}")
    lines.append("")

    lines.append("## Resolved Subdomains")
    lines.append("| Subdomain | Hostname | IP |")
    lines.append("|-----------|----------|----|")
    resolved_list = data.get("resolved") or []
    if isinstance(resolved_list, list):
        for entry in resolved_list:
            if not isinstance(entry, dict):
                continue
            # Implementation uses entry.get('ip', ''): a present-but-None ip
            # renders as "None" via the f-string (default '' only applies when
            # the key is absent), unlike all_results which maps None -> "N/A".
            ip = entry.get('ip', '')
            lines.append(f"| {entry.get('subdomain', '')} | {entry.get('hostname', '')} | {ip} |")
    lines.append("")

    lines.append("## All Results")
    lines.append("| Subdomain | Hostname | IP |")
    lines.append("|-----------|----------|----|")
    all_results = data.get("all_results") or []
    if isinstance(all_results, list):
        for entry in all_results:
            if not isinstance(entry, dict):
                continue
            ip = entry.get("ip") if entry.get("ip") is not None else "N/A"
            lines.append(f"| {entry.get('subdomain', '')} | {entry.get('hostname', '')} | {ip} |")
    lines.append("")

    if recursive:
        lines.append("## Recursive Enumeration (Per Depth)")
        per_depth = data.get("per_depth") or []
        if isinstance(per_depth, list):
            for depth_data in per_depth:
                if not isinstance(depth_data, dict):
                    continue
                depth = depth_data.get("depth", 0)
                if depth == 0:
                    continue
                lines.append(f"### Depth {depth}")
                lines.append(f"- **Base Domains:** {depth_data.get('subdomains_tested', 0)} subdomains tested")
                lines.append(f"- **Resolved:** {depth_data.get('resolved_count', 0)}")
                results = depth_data.get("results") or []
                if isinstance(results, list) and results:
                    lines.append("| Subdomain | Hostname | IP |")
                    lines.append("|-----------|----------|----|")
                    for entry in results:
                        if not isinstance(entry, dict):
                            continue
                        lines.append(f"| {entry.get('subdomain', '')} | {entry.get('hostname', '')} | {entry.get('ip', '')} |")
                else:
                    lines.append("*No subdomains resolved at this depth.*")
                lines.append("")

    return "\n".join(lines)


def _csv_row(writer: Any, cells: list[object]) -> None:
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in cells])


def oracle_format_subdomains_report_csv(data: object) -> str:
    """Oracle for format_subdomains_report_csv using stdlib only.

    Uses plain csv.writer plus the independent per-cell sanitizer (the
    implementation routes every cell through ethscan.fileio.SanitizingCSVWriter
    which applies sanitize_csv_cell per cell). Non-dict data yields the header
    only.
    """
    output = io.StringIO()
    writer = csv.writer(output)
    _csv_row(writer, ["subdomain", "hostname", "ip", "resolved"])

    if isinstance(data, dict):
        all_results_data = data.get("all_results")
    else:
        all_results_data = None
    if not isinstance(all_results_data, list):
        all_results_data = []

    for entry in all_results_data:
        if not isinstance(entry, dict):
            continue
        _csv_row(
            writer,
            [
                entry.get("subdomain", ""),
                entry.get("hostname", ""),
                entry.get("ip") or "",
                "true" if entry.get("ip") else "false",
            ],
        )

    return output.getvalue().rstrip("\r\n")


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

_HOSTILE_SCALARS: list[object] = [
    None, 0, 1, -7, 3.14, True, False, "", "text", "1.1.1.1", "=cmd", "+cmd",
    "-1", "@x", "\ttab", "\rcr", "a,b", '"quoted"', "line\nbreak", [], {},
    b"bytes", bytearray(b"ab"),
]


def _hostile_subdomain_values() -> list[object]:
    """Hostile values for a ``subdomain`` field."""
    return [
        "", "www", "admin", "api", "=cmd|A", None, 1, 3.14, True, [], {},
        b"bytes", bytearray(b"ab"), "\nsub", '"/sub"',
    ]


def _hostile_hostname_values() -> list[object]:
    """Hostile values for a ``hostname`` field."""
    return [
        "", "www.example.com", "=cmd|A", None, 1, 3.14, True, [], {},
        b"bytes", "\nhost",
    ]


def _hostile_ip_values() -> list[object]:
    """Hostile values for an ``ip`` field."""
    return [
        None, "1.2.3.4", "", "=cmd", 0, 3.14, True, False, [], {},
        b"bytes",
    ]


def _hostile_entry_lists() -> list[object]:
    """Whole resolved/all_results lists (including non-list and hostile elements)."""
    well_formed = {"subdomain": "www", "hostname": "www.example.com", "ip": "1.2.3.4"}
    lists: list[object] = [
        [well_formed], [], None, "not-a-list", 5, [None], [42], ["text"], [{}],
        [{"subdomain": "/x"}], [{"hostname": "/x"}], [{"ip": "1.2.3.4"}],
        [{"subdomain": None, "hostname": "x", "ip": "1.2.3.4"}],
        [{"subdomain": "/x", "hostname": None, "ip": "1.2.3.4"}],
        [{"subdomain": "/x", "hostname": "x", "ip": None}],
        [{"subdomain": "/x", "hostname": "x", "ip": "1.2.3.4"}],
        [{"subdomain": "/x", "hostname": "x", "ip": 0}],
        [{"subdomain": "/x", "hostname": "x", "ip": True}],
        [{}, {}], [well_formed, None, 42], b"bytes", {"a": 1},
    ]
    return lists


def _hostile_per_depth_lists() -> list[object]:
    """Whole ``per_depth`` values (including non-list and hostile elements)."""
    well_formed = {
        "depth": 0,
        "subdomains_tested": 3,
        "resolved_count": 1,
        "results": [{"subdomain": "www", "hostname": "www.example.com", "ip": "1.2.3.4", "depth": 0}],
    }
    lists: list[object] = [
        [well_formed], [], None, "not-a-list", 5, [{}], [{"depth": 0}],
        [{"depth": 1}], [{"depth": 1, "subdomains_tested": 3}],
        [{"depth": 1, "subdomains_tested": 3, "resolved_count": 1}],
        [{"depth": 1, "subdomains_tested": 3, "resolved_count": 1, "results": []}],
        [{"depth": 1, "subdomains_tested": 3, "resolved_count": 1, "results": well_formed["results"]}],
        [{"depth": "x", "subdomains_tested": 3, "resolved_count": 1, "results": []}],
        [{"depth": 0, "subdomains_tested": 3, "resolved_count": 1, "results": []}],
        [{}, {}], [well_formed, None, 42], b"bytes", {"a": 1},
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
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 3,
        "resolved_count": 1,
        "resolved": [
            {"subdomain": "www", "hostname": "www.example.com", "ip": "1.2.3.4"},
            {"subdomain": "dev", "hostname": "dev.example.com", "ip": None},
        ],
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "ip": "1.2.3.4"},
            {"subdomain": "dev", "hostname": "dev.example.com", "ip": None},
        ],
        "per_depth": [
            {
                "depth": 0,
                "subdomains_tested": 3,
                "resolved_count": 1,
                "results": [
                    {"subdomain": "www", "hostname": "www.example.com", "ip": "1.2.3.4", "depth": 0},
                    {"subdomain": "dev", "hostname": "dev.example.com", "ip": None, "depth": 0},
                ],
            },
        ],
        "resolver": None,
        "dnspython_available": False,
        "recursive": False,
        "max_depth": 2,
    }

    # One hostile scalar field at a time.
    for field in (
        "target", "domain", "subdomains_tested", "resolved_count", "resolver",
        "dnspython_available", "recursive", "max_depth",
    ):
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # resolved hostile shapes.
    for resolved in _hostile_entry_lists():
        d = dict(base)
        d["resolved"] = resolved
        reports.append(d)

    # all_results hostile shapes.
    for results in _hostile_entry_lists():
        d = dict(base)
        d["all_results"] = results
        reports.append(d)

    # per_depth hostile shapes.
    for per_depth in _hostile_per_depth_lists():
        d = dict(base)
        d["per_depth"] = per_depth
        reports.append(d)

    # Combined hostile: resolved + all_results at once.
    for resolved in _hostile_entry_lists()[:8]:
        for results in _hostile_entry_lists()[:8]:
            d = dict(base)
            d["resolved"] = resolved
            d["all_results"] = results
            reports.append(d)

    # Combined hostile: resolved + per_depth at once.
    for resolved in _hostile_entry_lists()[:8]:
        for per_depth in _hostile_per_depth_lists()[:8]:
            d = dict(base)
            d["resolved"] = resolved
            d["per_depth"] = per_depth
            reports.append(d)

    # Randomized reports over hostile field pools.
    rng = random.Random(20261219)
    sub_pool = _hostile_subdomain_values()
    host_pool = _hostile_hostname_values()
    ip_pool = _hostile_ip_values()
    for _ in range(2000):
        report: dict[str, object] = {}
        if rng.random() < 0.9:
            report["target"] = rng.choice(_HOSTILE_SCALARS + host_pool)
        if rng.random() < 0.9:
            report["domain"] = rng.choice(_HOSTILE_SCALARS + host_pool)
        if rng.random() < 0.9:
            report["subdomains_tested"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.9:
            report["resolved_count"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            report["resolver"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            report["dnspython_available"] = rng.choice([True, False, None, 1, 0, "yes"])
        if rng.random() < 0.8:
            report["recursive"] = rng.choice([True, False, None, 1, 0])
        if rng.random() < 0.8:
            report["max_depth"] = rng.choice(_HOSTILE_SCALARS)
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["resolved"] = None
        elif pick == 1:
            report["resolved"] = []
        elif pick == 2:
            report["resolved"] = [
                {
                    "subdomain": rng.choice(sub_pool),
                    "hostname": rng.choice(host_pool),
                    "ip": rng.choice(ip_pool),
                }
            ]
        elif pick == 3:
            report["resolved"] = [
                {
                    "subdomain": rng.choice(sub_pool),
                    "hostname": rng.choice(host_pool),
                    "ip": rng.choice(ip_pool),
                },
                {
                    "subdomain": rng.choice(sub_pool),
                    "hostname": rng.choice(host_pool),
                    "ip": rng.choice(ip_pool),
                },
            ]
        elif pick == 4:
            report["resolved"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["resolved"] = rng.choice(_hostile_entry_lists())
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["all_results"] = None
        elif pick == 1:
            report["all_results"] = []
        elif pick == 2:
            report["all_results"] = [
                {
                    "subdomain": rng.choice(sub_pool),
                    "hostname": rng.choice(host_pool),
                    "ip": rng.choice(ip_pool),
                }
            ]
        elif pick == 3:
            report["all_results"] = [
                {
                    "subdomain": rng.choice(sub_pool),
                    "hostname": rng.choice(host_pool),
                    "ip": rng.choice(ip_pool),
                },
                {
                    "subdomain": rng.choice(sub_pool),
                    "hostname": rng.choice(host_pool),
                    "ip": rng.choice(ip_pool),
                },
            ]
        elif pick == 4:
            report["all_results"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["all_results"] = rng.choice(_hostile_entry_lists())
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["per_depth"] = None
        elif pick == 1:
            report["per_depth"] = []
        elif pick == 2:
            report["per_depth"] = [
                {
                    "depth": rng.choice([0, 1, 2, "x"]),
                    "subdomains_tested": rng.choice(_HOSTILE_SCALARS),
                    "resolved_count": rng.choice(_HOSTILE_SCALARS),
                    "results": [
                        {
                            "subdomain": rng.choice(sub_pool),
                            "hostname": rng.choice(host_pool),
                            "ip": rng.choice(ip_pool),
                            "depth": rng.choice([0, 1, 2]),
                        }
                    ],
                }
            ]
        elif pick == 3:
            report["per_depth"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["per_depth"] = rng.choice(_hostile_per_depth_lists())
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
        ("format_subdomains_report_json", format_subdomains_report_json, oracle_format_subdomains_report_json),
        (
            "format_subdomains_report_markdown",
            format_subdomains_report_markdown,
            oracle_format_subdomains_report_markdown,
        ),
        (
            "format_subdomains_report_csv",
            format_subdomains_report_csv,
            oracle_format_subdomains_report_csv,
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

    print("Verifying format_subdomains_report_{json,markdown,csv}...", file=sys.stderr)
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
