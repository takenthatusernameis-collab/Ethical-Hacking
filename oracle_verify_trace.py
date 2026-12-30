#!/usr/bin/env python3
"""Independent oracle verification for ethscan.trace pure helpers.

This script verifies the pure report formatters in ethscan.trace against
stdlib-only oracles over a hostile input matrix.

Functions verified:
- format_trace_report_json
- format_trace_report_markdown
- format_trace_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``run_trace``/_trace_single perform
network I/O (socket connections) and are intentionally out of scope.
"""

from __future__ import annotations

import csv
import io
import json
import random
from typing import Any
import sys

from ethscan.trace import (
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_HOPS,
    DEFAULT_PORT,
    DEFAULT_PROBES_PER_HOP,
    DEFAULT_TIMEOUT,
    format_trace_report_csv,
    format_trace_report_json,
    format_trace_report_markdown,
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


def oracle_format_trace_report_json(data: object) -> str:
    """Oracle for format_trace_report_json using stdlib only.

    Mirrors the implementation: json.dumps with default=str, no coercion.
    """
    return json.dumps(data, indent=2, default=str)


def oracle_fmt_rtt(rtt_ms: object) -> str:
    """Independent re-implementation of ethscan.trace._fmt_rtt."""
    if rtt_ms is None:
        return "N/A"
    if isinstance(rtt_ms, bool):
        return "N/A"
    if isinstance(rtt_ms, (int, float)):
        return f"{rtt_ms:.2f}ms"
    if isinstance(rtt_ms, str):
        try:
            return f"{float(rtt_ms):.2f}ms"
        except (TypeError, ValueError):
            return "N/A"
    return "N/A"


def _trace_hop_row(h: dict[str, object]) -> str:
    """Render one markdown hop row exactly as the implementation does."""
    hop_no = h.get("hop", h.get("ttl", "?"))
    ip = h.get("ip") or "*"
    host_raw = h.get("host") or ip or "*"
    host = str(host_raw)
    resp = h.get("response_type") or ("REACHED" if h.get("reached") else "NO-RESPONSE")
    rtt = oracle_fmt_rtt(h.get("rtt_avg_ms") or h.get("rtt_ms"))
    reached = "Yes" if (h.get("reached_destination") or h.get("reached")) else "No"
    return f"| {hop_no} | {ip} | {host} | {resp} | {rtt} | {reached} |"


def oracle_format_trace_report_markdown(data: object) -> str:
    """Oracle for format_trace_report_markdown using stdlib only."""
    lines = ["# TCP Traceroute Report", ""]
    if not isinstance(data, dict):
        data = {}
    lines.append(f"**Target:** {data.get('target', data.get('host', 'N/A'))}")
    ip = data.get('dst_ip') or data.get('ip')
    if ip:
        lines.append(f"**Destination IP:** {ip}")
    lines.append(f"**Port:** {data.get('port', DEFAULT_PORT)}")
    lines.append(f"**Max Hops:** {data.get('max_hops', DEFAULT_MAX_HOPS)}")
    lines.append(f"**Timeout:** {data.get('timeout', DEFAULT_TIMEOUT)}s")
    lines.append(f"**Probes per Hop:** {data.get('probes_per_hop', DEFAULT_PROBES_PER_HOP)}")
    if data.get("recursive"):
        lines.append(f"**Recursive:** Yes (max depth: {data.get('max_depth', DEFAULT_MAX_DEPTH)})")
    if data.get("error"):
        lines.append(f"**Error:** {data.get('error')}")
    if data.get("notes"):
        notes = data.get("notes") or []
        if isinstance(notes, (list, tuple, set)):
            for n in notes:
                lines.append(f"**Note:** {n}")
    lines.append("")

    hops = data.get("hops", []) or []
    if not isinstance(hops, (list, tuple, set)):
        hops = []
    if hops:
        lines.append("## Hop Table")
        lines.append("")
        lines.append("| Hop | IP | Host | Response | RTT (avg) | Reached |")
        lines.append("|---|-----|------|----------|-----------|---------|")
        for h in hops:
            if not isinstance(h, dict):
                continue
            lines.append(_trace_hop_row(h))
    else:
        lines.append("No hops recorded.")
    lines.append("")

    reached_flag = (
        data.get("destination_reached")
        or data.get("reached_destination")
        or data.get("reached")
    )
    lines.append(f"**Reached target:** {'Yes' if bool(reached_flag) else 'No'}")

    recursive_traces = data.get("recursive_traces", [])
    if not isinstance(recursive_traces, (list, tuple, set)):
        recursive_traces = []
    if recursive_traces:
        lines.append("")
        lines.append("## Recursive Traces")
        lines.append("")
        for i, trace_res in enumerate(recursive_traces):
            if not isinstance(trace_res, dict):
                continue
            lines.append(f"### Recursive Trace {i + 1}: {trace_res.get('target', 'N/A')}")
            lines.append("")
            trace_ip = trace_res.get('dst_ip') or trace_res.get('ip')
            if trace_ip:
                lines.append(f"**Destination IP:** {trace_ip}")
            lines.append(f"**Port:** {trace_res.get('port', DEFAULT_PORT)}")
            lines.append(f"**Max Hops:** {trace_res.get('max_hops', DEFAULT_MAX_HOPS)}")
            lines.append(f"**Timeout:** {trace_res.get('timeout', DEFAULT_TIMEOUT)}s")
            lines.append(f"**Probes per Hop:** {trace_res.get('probes_per_hop', DEFAULT_PROBES_PER_HOP)}")
            if trace_res.get("error"):
                lines.append(f"**Error:** {trace_res.get('error')}")
            if trace_res.get("notes"):
                notes = trace_res.get("notes") or []
                if isinstance(notes, (list, tuple, set)):
                    for n in notes:
                        lines.append(f"**Note:** {n}")
            lines.append("")
            trace_hops = trace_res.get("hops", []) or []
            if not isinstance(trace_hops, (list, tuple, set)):
                trace_hops = []
            if trace_hops:
                lines.append("#### Hop Table")
                lines.append("")
                lines.append("| Hop | IP | Host | Response | RTT (avg) | Reached |")
                lines.append("|---|-----|------|----------|-----------|---------|")
                for h in trace_hops:
                    if not isinstance(h, dict):
                        continue
                    lines.append(_trace_hop_row(h))
            else:
                lines.append("No hops recorded.")
            lines.append("")
            trace_reached = (
                trace_res.get("destination_reached")
                or trace_res.get("reached_destination")
                or trace_res.get("reached")
            )
            lines.append(f"**Reached target:** {'Yes' if bool(trace_reached) else 'No'}")
            lines.append("")

    return "\n".join(lines)


def _csv_row(writer: Any, cells: list[object]) -> None:
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in cells])


def oracle_format_trace_report_csv(data: object) -> str:
    """Oracle for format_trace_report_csv using stdlib only.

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
            "hop",
            "ip",
            "host",
            "response_type",
            "rtt_ms",
            "reached_destination",
        ],
    )

    if isinstance(data, dict):
        target = data.get("target", "")
        hops_data = data.get("hops")
        recursive_traces_data = data.get("recursive_traces")
    else:
        target = ""
        hops_data = None
        recursive_traces_data = None
    if not isinstance(hops_data, (list, tuple, set)):
        hops_data = []
    if not isinstance(recursive_traces_data, (list, tuple, set)):
        recursive_traces_data = []

    def _write_hops(
        tgt: object, hops: list[object] | tuple[object, ...] | set[object]
    ) -> None:
        if not isinstance(hops, (list, tuple, set)):
            hops = []
        for hop in hops:
            if not isinstance(hop, dict):
                continue
            hop_no = hop.get("hop", hop.get("ttl", ""))
            rtt = hop.get("rtt_avg_ms")
            if rtt is None:
                rtt = hop.get("rtt_ms")
            _csv_row(
                writer,
                [
                    tgt,
                    hop_no,
                    hop.get("ip") or "",
                    hop.get("host") or "",
                    hop.get("response_type") or "",
                    rtt if rtt is not None else "",
                    "true" if (hop.get("reached_destination") or hop.get("reached")) else "false",
                ],
            )

    _write_hops(target, hops_data)
    for trace_res in recursive_traces_data:
        if not isinstance(trace_res, dict):
            continue
        _write_hops(trace_res.get("target", ""), trace_res.get("hops") or [])
    return output.getvalue().rstrip("\r\n")


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

_HOSTILE_SCALARS: list[object] = [
    None, 0, 1, -7, 3.14, True, False, "", "text", "1.1.1.1", "=cmd", "+cmd",
    "-1", "@x", "\ttab", "\rcr", "a,b", '"quoted"', "line\nbreak", [], {},
    b"bytes", bytearray(b"ab"),
]


def _hostile_ip_values() -> list[object]:
    """Hostile values for ``ip``/``dst_ip``/``host``/``target`` fields."""
    return [
        None, "1.2.3.4", "93.184.216.34", "", "=cmd", "10.0.0.1", "::1",
        "[::1]", 0, 3.14, True, False, [], {}, b"bytes", "\nhost",
    ]


def _hostile_hop_dicts() -> list[object]:
    """Whole ``hops`` lists (including non-list and hostile elements)."""
    well_formed = {
        "hop": 1,
        "ttl": 1,
        "ip": "10.0.0.1",
        "host": "10.0.0.1",
        "response_type": "ICMP_TTL_EXCEEDED",
        "rtt_ms": 1.5,
        "rtt_avg_ms": 1.5,
        "probes": [],
        "reached_destination": False,
        "reached": False,
        "error_code": None,
    }
    reached_hop = {
        "hop": 2,
        "ttl": 2,
        "ip": "93.184.216.34",
        "host": "93.184.216.34",
        "response_type": "REACHED",
        "rtt_ms": 20.0,
        "rtt_avg_ms": 20.0,
        "probes": [],
        "reached_destination": True,
        "reached": True,
        "error_code": None,
    }
    lists: list[object] = [
        [well_formed], [well_formed, reached_hop], [], None, "not-a-list", 5,
        [None], [42], ["text"], [{}],
        [{"hop": 1}], [{"ttl": 1}], [{"ip": "10.0.0.1"}], [{"host": "x"}],
        [{"response_type": "REACHED"}], [{"rtt_ms": 2.0}], [{"rtt_avg_ms": 2.0}],
        [{"probes": []}], [{"reached_destination": True}], [{"reached": True}],
        [{"error_code": "ECONNREFUSED"}],
        [
            {
                "hop": None, "ttl": None, "ip": None, "host": None,
                "response_type": None, "rtt_ms": None, "rtt_avg_ms": None,
                "probes": None, "reached_destination": None, "reached": None,
                "error_code": None,
            }
        ],
        [
            {
                "hop": "=cmd|A", "ttl": "=cmd", "ip": "=cmd", "host": "=cmd",
                "response_type": "=cmd", "rtt_ms": "=cmd", "rtt_avg_ms": "=cmd",
                "probes": "=cmd", "reached_destination": "=cmd", "reached": "=cmd",
                "error_code": "=cmd",
            }
        ],
        [{}, {}], [well_formed, None, 42], b"bytes", {"a": 1},
    ]
    return lists


def _hostile_trace_dicts() -> list[object]:
    """Whole ``recursive_traces`` lists (each entry a trace-like dict)."""
    well_formed = {
        "target": "10.0.0.1",
        "host": "10.0.0.1",
        "ip": None,
        "dst_ip": None,
        "port": 80,
        "max_hops": 30,
        "timeout": 2.0,
        "probes_per_hop": 3,
        "raw_socket_available": False,
        "hops": [],
        "hop_count": 0,
        "destination_reached": False,
        "reached_destination": False,
        "reached": False,
        "error": None,
        "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
        "recursive": False,
        "max_depth": 2,
    }
    lists: list[object] = [
        [well_formed], [], None, "not-a-list", 5, [{}], [{"target": "x"}],
        [{"hops": []}], [{"error": "boom"}], [{}, {}], [well_formed, None, 42],
        b"bytes", {"a": 1},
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
        "host": "example.com",
        "ip": "93.184.216.34",
        "dst_ip": "93.184.216.34",
        "port": 80,
        "max_hops": 30,
        "timeout": 2.0,
        "probes_per_hop": 3,
        "raw_socket_available": False,
        "hops": [
            {
                "hop": 1, "ttl": 1, "ip": "10.0.0.1", "host": "10.0.0.1",
                "response_type": "ICMP_TTL_EXCEEDED", "rtt_ms": 1.5,
                "rtt_avg_ms": 1.5, "probes": [], "reached_destination": False,
                "reached": False, "error_code": None,
            },
            {
                "hop": 2, "ttl": 2, "ip": "93.184.216.34", "host": "93.184.216.34",
                "response_type": "REACHED", "rtt_ms": 20.0, "rtt_avg_ms": 20.0,
                "probes": [], "reached_destination": True, "reached": True,
                "error_code": None,
            },
        ],
        "hop_count": 2,
        "destination_reached": True,
        "reached_destination": True,
        "reached": True,
        "error": None,
        "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
        "recursive": False,
        "max_depth": 2,
        "recursive_traces": [],
    }

    # One hostile scalar field at a time.
    for field in (
        "target", "host", "ip", "dst_ip", "port", "max_hops", "timeout",
        "probes_per_hop", "raw_socket_available", "hop_count", "error",
        "notes", "recursive", "max_depth",
    ):
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # hops hostile shapes.
    for hops in _hostile_hop_dicts():
        d = dict(base)
        d["hops"] = hops
        reports.append(d)

    # recursive_traces hostile shapes.
    for traces in _hostile_trace_dicts():
        d = dict(base)
        d["recursive_traces"] = traces
        reports.append(d)

    # Combined hostile: hops + recursive_traces at once.
    for hops in _hostile_hop_dicts()[:8]:
        for traces in _hostile_trace_dicts()[:8]:
            d = dict(base)
            d["hops"] = hops
            d["recursive_traces"] = traces
            reports.append(d)

    # Randomized reports over hostile field pools.
    rng = random.Random(20261219)
    ip_pool = _hostile_ip_values()
    for _ in range(2000):
        report: dict[str, object] = {}
        if rng.random() < 0.9:
            report["target"] = rng.choice(_HOSTILE_SCALARS + ip_pool)
        if rng.random() < 0.9:
            report["host"] = rng.choice(_HOSTILE_SCALARS + ip_pool)
        if rng.random() < 0.8:
            report["ip"] = rng.choice(ip_pool)
        if rng.random() < 0.8:
            report["dst_ip"] = rng.choice(ip_pool)
        if rng.random() < 0.8:
            report["port"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            report["max_hops"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            report["timeout"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            report["probes_per_hop"] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.8:
            report["raw_socket_available"] = rng.choice([True, False, None, 1, 0])
        if rng.random() < 0.8:
            report["hop_count"] = rng.choice(_HOSTILE_SCALARS)
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["hops"] = None
        elif pick == 1:
            report["hops"] = []
        elif pick == 2:
            report["hops"] = [
                {
                    "hop": rng.choice([1, 2, None, "x"]),
                    "ttl": rng.choice([1, 2, None]),
                    "ip": rng.choice(ip_pool),
                    "host": rng.choice(ip_pool),
                    "response_type": rng.choice(
                        ["ICMP_TTL_EXCEEDED", "REACHED", "NO-RESPONSE", None, "=cmd"]
                    ),
                    "rtt_ms": rng.choice([None, 1.5, 20.0, "=cmd"]),
                    "rtt_avg_ms": rng.choice([None, 1.5, 20.0, "=cmd"]),
                    "probes": rng.choice([[], None, [{}] ]),
                    "reached_destination": rng.choice([True, False, None]),
                    "reached": rng.choice([True, False, None]),
                    "error_code": rng.choice([None, "ECONNREFUSED", "=cmd"]),
                }
            ]
        elif pick == 3:
            report["hops"] = [
                {
                    "hop": rng.choice([1, 2, None]),
                    "ip": rng.choice(ip_pool),
                    "response_type": rng.choice(
                        ["ICMP_TTL_EXCEEDED", "REACHED", None]
                    ),
                    "rtt_avg_ms": rng.choice([None, 5.0]),
                    "reached": rng.choice([True, False]),
                },
                {
                    "hop": rng.choice([1, 2, None]),
                    "ip": rng.choice(ip_pool),
                    "response_type": rng.choice(
                        ["ICMP_TTL_EXCEEDED", "REACHED", None]
                    ),
                    "rtt_avg_ms": rng.choice([None, 5.0]),
                    "reached": rng.choice([True, False]),
                },
            ]
        elif pick == 4:
            report["hops"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["hops"] = rng.choice(_hostile_hop_dicts())
        pick = rng.randrange(0, 6)
        if pick == 0:
            report["recursive_traces"] = None
        elif pick == 1:
            report["recursive_traces"] = []
        elif pick == 2:
            report["recursive_traces"] = [
                {
                    "target": rng.choice(ip_pool),
                    "hops": rng.choice([[], None, [{ "ip": rng.choice(ip_pool) }]]),
                    "error": rng.choice([None, "timeout", "=cmd"]),
                }
            ]
        elif pick == 3:
            report["recursive_traces"] = [
                {
                    "target": rng.choice(ip_pool),
                    "hops": [
                        {"ip": rng.choice(ip_pool), "reached": rng.choice([True, False])}
                    ],
                },
                {
                    "target": rng.choice(ip_pool),
                    "hops": [{"ip": rng.choice(ip_pool)}],
                },
            ]
        elif pick == 4:
            report["recursive_traces"] = rng.choice(_HOSTILE_SCALARS)
        else:
            report["recursive_traces"] = rng.choice(_hostile_trace_dicts())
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
        ("format_trace_report_json", format_trace_report_json, oracle_format_trace_report_json),
        (
            "format_trace_report_markdown",
            format_trace_report_markdown,
            oracle_format_trace_report_markdown,
        ),
        (
            "format_trace_report_csv",
            format_trace_report_csv,
            oracle_format_trace_report_csv,
        ),
    ]
    for data in generate_hostile_reports():
        label = _short(data)
        for name, ours_fn, oracle_fn in spec:
            _, ours_out, ours_exc = _outcome(ours_fn, data)
            _, oracle_out, oracle_exc = _outcome(oracle_fn, data)
            if ours_exc is not None or oracle_exc is not None:
                # Both raising the same exception type is identical behaviour;
                # only a one-sided raise, or differing exception types mismatch.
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

    print("Verifying format_trace_report_{json,markdown,csv}...", file=sys.stderr)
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
