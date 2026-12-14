#!/usr/bin/env python3
"""Independent oracle verification for ethscan.geo pure helpers.

Stdlib only. Each oracle re-implements a helper's specification from scratch
and is independent of the implementation's internal helpers. The CSV oracle
re-derives the formula-injection sanitisation (CWE-1236) from its documented
spec rather than calling ``ethscan.fileio.sanitize_csv_cell``, and the
Markdown oracle is a full, independent re-implementation of the formatter.
"""

from __future__ import annotations

import csv
import io
import math
import random
import string
import sys
from unittest import mock

from ethscan import geo
from ethscan.geo import (
    _exceeds_max_fetch_depth,
    _geo_csv_header,
    _geo_csv_row,
    _is_cache_valid,
    _markdown_escape,
    _normalize_geo,
    _normalize_hops,
    format_geo_report_csv,
    format_geo_report_markdown,
)

FIELDS_MAP = {
    "query": "Query IP",
    "country": "Country",
    "countryCode": "Country Code",
    "region": "Region Code",
    "regionName": "Region Name",
    "city": "City",
    "zip": "ZIP/Postal Code",
    "lat": "Latitude",
    "lon": "Longitude",
    "timezone": "Timezone",
    "isp": "ISP",
    "org": "Organization",
    "as": "AS Number/Name",
    "reverse": "Reverse DNS",
}

CSV_HEADER = [
    "target",
    "ip",
    "country",
    "region",
    "city",
    "lat",
    "lon",
    "isp",
    "org",
    "as_number",
    "reverse_dns",
    "cached",
    "offline_fallback",
    "hop",
    "host",
    "response_type",
    "rtt_avg_ms",
]


def oracle_is_cache_valid(entry: object, ttl: float, now: float) -> bool:
    if not isinstance(entry, dict) or "timestamp" not in entry:
        return False
    try:
        timestamp = float(entry["timestamp"])  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    if not math.isfinite(timestamp):
        return False
    return (now - timestamp) < ttl


def oracle_markdown_escape(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def oracle_normalize_hops(hops: object) -> list[dict[str, object]]:
    if not isinstance(hops, (list, tuple)):
        return []
    return [h for h in hops if isinstance(h, dict)]


def oracle_normalize_geo(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def oracle_exceeds_max_fetch_depth(value: object) -> bool:
    """Independent re-implementation of ethscan.geo._exceeds_max_fetch_depth.

    Iterative over the parsed structure; top-level object is depth 1; True
    when nesting strictly exceeds 500.
    """
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > 500:
            return True
        if isinstance(item, dict):
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)
    return False


def oracle_sanitize_cell(value: object) -> object:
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


def oracle_geo_csv_row(
    target: object,
    ip: object,
    geo_data: object,
    hop: dict[str, object] | None = None,
) -> list[object]:
    g = oracle_normalize_geo(geo_data)
    row: list[object] = [
        target,
        ip or g.get("query") or "",
        g.get("country", ""),
        g.get("region") or g.get("regionName") or "",
        g.get("city", ""),
        g.get("lat", ""),
        g.get("lon", ""),
        g.get("isp", ""),
        g.get("org", ""),
        g.get("as", ""),
        g.get("reverse", ""),
        "true" if g.get("cached") else "false",
        "true" if g.get("offline_fallback") else "false",
    ]
    if hop:
        row.extend([
            hop.get("hop") if hop.get("hop") is not None else "",
            hop.get("host") or "",
            hop.get("response_type") or "",
            hop.get("rtt_avg_ms") if hop.get("rtt_avg_ms") is not None else "",
        ])
    else:
        row.extend(["", "", "", ""])
    # _geo_csv_row returns the RAW row; formula-injection sanitisation is
    # applied later by the csv writer (see oracle_format_csv).
    return row


def oracle_format_csv(data: object) -> str:
    if not isinstance(data, dict):
        data = {}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([oracle_sanitize_cell(c) for c in CSV_HEADER])
    target = data.get("target", "")

    def emit(row: list[object]) -> None:
        writer.writerow([oracle_sanitize_cell(cell) for cell in row])

    emit(oracle_geo_csv_row(target, data.get("ip"), data.get("geolocation")))
    for hop in oracle_normalize_hops(data.get("hops")):
        emit(oracle_geo_csv_row(target, hop.get("ip"), hop.get("geolocation"), hop))
    return out.getvalue().rstrip("\r\n")


def oracle_format_markdown(data: object) -> str:
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan IP Geolocation Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    if data.get("ip"):
        lines.append(f"- **Resolved IP:** {data['ip']}")
    lines.append(f"- **Timeout:** {data.get('timeout', '')}s")
    lines.append(f"- **Cache Enabled:** {'Yes' if data.get('use_cache') else 'No'}")
    lines.append(
        f"- **Offline Fallback:** {'Yes' if data.get('offline_fallback') else 'No'}"
    )
    if data.get("recursive"):
        lines.append(
            f"- **Recursive Hop Geolocation:** Yes (max depth: {data.get('max_depth', 30)})"
        )
    lines.append("")

    g = oracle_normalize_geo(data.get("geolocation"))
    if g:
        lines.append("## Geolocation Data")
        if g.get("status") == "success":
            for key, label in FIELDS_MAP.items():
                value = g.get(key)
                if value is not None and value != "":
                    lines.append(f"- **{label}:** {value}")
            if g.get("cached"):
                lines.append("- **Cached:** Yes")
            if g.get("offline_fallback"):
                lines.append("- **Offline Fallback:** Yes")
        else:
            lines.append(f"- **Status:** {g.get('status', 'fail')}")
            if g.get("error"):
                lines.append(f"- **Error:** {g['error']}")
    else:
        lines.append("*No geolocation data available.*")
    lines.append("")

    hops = oracle_normalize_hops(data.get("hops"))
    if data.get("recursive") and hops:
        lines.append("## Hop Geolocation")
        lines.append("| Hop | IP | Host | Response | RTT Avg (ms) | Country | City | ISP |")
        lines.append("|-----|----|------|----------|--------------|---------|------|-----|")
        for hop in hops:
            hop_geo = oracle_normalize_geo(hop.get("geolocation"))
            lines.append(
                f"| {oracle_markdown_escape(hop.get('hop'))} | "
                f"{oracle_markdown_escape(hop.get('ip'))} | "
                f"{oracle_markdown_escape(hop.get('host'))} | "
                f"{oracle_markdown_escape(hop.get('response_type'))} | "
                f"{oracle_markdown_escape(hop.get('rtt_avg_ms'))} | "
                f"{oracle_markdown_escape(hop_geo.get('country', ''))} | "
                f"{oracle_markdown_escape(hop_geo.get('city', ''))} | "
                f"{oracle_markdown_escape(hop_geo.get('isp', ''))} |"
            )
        lines.append("")

    notes = data.get("notes") or []
    if not isinstance(notes, (list, tuple)):
        notes = []
    if notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)


def _rand_scalar(rng: random.Random) -> object:
    choice = rng.randint(0, 11)
    if choice == 0:
        return None
    if choice == 1:
        return ""
    if choice == 2:
        return rng.randint(-5, 200)
    if choice == 3:
        return round(rng.uniform(-180, 180), 4)
    if choice == 4:
        return rng.choice(["US", "Germany", "Mountain View", "dns.google"])
    if choice == 5:
        return rng.choice(["=cmd", "+1", "-1", "@x", "\trow", "\rcr", "3.14", "-42"])
    if choice == 6:
        return True
    if choice == 7:
        return False
    if choice == 8:
        return ["nested", "list"]
    if choice == 9:
        return {"nested": "dict"}
    if choice == 10:
        return "a|b\nc"
    return "".join(rng.choice(string.printable[:90]) for _ in range(rng.randint(0, 6)))


def _rand_geo(rng: random.Random) -> object:
    kind = rng.randint(0, 9)
    if kind == 0:
        return None
    if kind == 1:
        return rng.choice([1, 0, True, "x", 3.14, ["a"], b"b"])
    g: dict[str, object] = {}
    if rng.random() < 0.8:
        g["status"] = rng.choice(["success", "fail", None, "", "SUCCESS"])
    for key in FIELDS_MAP:
        if rng.random() < 0.5:
            g[key] = _rand_scalar(rng)
    if rng.random() < 0.5:
        g["cached"] = _rand_scalar(rng)
    if rng.random() < 0.5:
        g["offline_fallback"] = _rand_scalar(rng)
    if rng.random() < 0.3:
        g["error"] = _rand_scalar(rng)
    return g


def _rand_hop(rng: random.Random) -> object:
    if rng.random() < 0.2:
        return rng.choice([None, 1, "x", ["not", "dict"]])
    hop: dict[str, object] = {}
    for key in ("hop", "ip", "host", "response_type", "rtt_avg_ms"):
        if rng.random() < 0.7:
            hop[key] = _rand_scalar(rng)
    if rng.random() < 0.85:
        hop["geolocation"] = _rand_geo(rng)
    return hop


def _rand_payload(rng: random.Random) -> object:
    if rng.random() < 0.08:
        return rng.choice([None, 1, 0, True, "text", [1, 2], 3.14, b"bytes"])
    data: dict[str, object] = {}
    for key in ("target", "host", "ip", "timeout"):
        if rng.random() < 0.85:
            data[key] = _rand_scalar(rng)
    for key in ("use_cache", "offline_fallback", "recursive"):
        if rng.random() < 0.85:
            data[key] = rng.choice([True, False, None, 0, 1, "yes"])
    if rng.random() < 0.5:
        data["max_depth"] = rng.choice([30, 128, None, 0, "x"])
    if rng.random() < 0.9:
        data["geolocation"] = _rand_geo(rng)
    if rng.random() < 0.7:
        hops_kind = rng.randint(0, 4)
        if hops_kind == 0:
            data["hops"] = None
        elif hops_kind == 1:
            data["hops"] = "not a list"
        elif hops_kind == 2:
            data["hops"] = [rng.choice([None, 1, "x"])]
        else:
            data["hops"] = [_rand_hop(rng) for _ in range(rng.randint(0, 4))]
    if rng.random() < 0.7:
        notes_kind = rng.randint(0, 3)
        if notes_kind == 0:
            data["notes"] = None
        elif notes_kind == 1:
            data["notes"] = "not a list"
        elif notes_kind == 2:
            data["notes"] = [rng.choice([None, 1, "note", "a|b"])]
        else:
            data["notes"] = [f"note {i}" for i in range(rng.randint(0, 3))]
    return data


def main() -> int:
    mismatches = 0

    def report(label: str, got: object, exp: object, ctx: object) -> None:
        nonlocal mismatches
        mismatches += 1
        if mismatches <= 20:
            print(f"{label} mismatch: ctx={ctx!r}\n  got={got!r}\n  exp={exp!r}")

    # _is_cache_valid: fixed clock, unambiguous + boundary + hostile types.
    now = 1_700_000_000.0
    entries: list[object] = [
        None,
        1,
        "x",
        [],
        {},
        {"status": "success"},
        {"timestamp": now},
        {"timestamp": now - 10},
        {"timestamp": now - 100000},
        {"timestamp": now + 100000},
        {"timestamp": "not a number"},
        {"timestamp": None},
        {"timestamp": True},
        {"timestamp": 0},
        {"timestamp": float("nan")},
        {"timestamp": float("inf")},
        {"timestamp": float("-inf")},
        {"timestamp": str(now)},
        {"timestamp": [now]},
    ]
    for ttl in [60, 0, -1, 86400, 10**9]:
        for entry in entries:
            with mock.patch.object(geo.time, "time", return_value=now):
                got = _is_cache_valid(entry, ttl)  # type: ignore[arg-type]
            exp = oracle_is_cache_valid(entry, ttl, now)
            if got != exp:
                report("_is_cache_valid", got, exp, (entry, ttl))
    print(f"_is_cache_valid: {len(entries) * 5} cases")

    # _markdown_escape
    esc_cases: list[object] = [None, 1, 1.5, True, "", "a|b", "a\nb", "a|b\nc", ["x"], {"a": 1}]
    rng = random.Random(7)
    for _ in range(500):
        esc_cases.append("".join(rng.choice("ab|\n c") for _ in range(rng.randint(0, 8))))
    esc_mism = 0
    for value in esc_cases:
        if _markdown_escape(value) != oracle_markdown_escape(value):
            esc_mism += 1
            report("_markdown_escape", _markdown_escape(value), oracle_markdown_escape(value), value)
    print(f"_markdown_escape: {len(esc_cases)} cases, {esc_mism} mismatches")

    # _normalize_hops / _normalize_geo
    norm_cases: list[object] = [
        None, 1, 0, True, "x", 3.14, {"a": 1}, [], {}, [None, 1, "x"],
        [{"a": 1}, None, ["x"], 2], ({"a": 1}, "b"), b"bytes",
    ]
    norm_mism = 0
    for value in norm_cases:
        if _normalize_hops(value) != oracle_normalize_hops(value):
            norm_mism += 1
            report("_normalize_hops", _normalize_hops(value), oracle_normalize_hops(value), value)
        if _normalize_geo(value) != oracle_normalize_geo(value):
            norm_mism += 1
            report("_normalize_geo", _normalize_geo(value), oracle_normalize_geo(value), value)
    print(f"_normalize_hops/_normalize_geo: {len(norm_cases)} cases, {norm_mism} mismatches")

    # _geo_csv_header
    if _geo_csv_header() != CSV_HEADER:
        report("_geo_csv_header", _geo_csv_header(), CSV_HEADER, None)
    print("_geo_csv_header: 1 case")

    # _geo_csv_row (direct, value parity incl. sanitisation)
    row_rng = random.Random(99)
    row_cases = 0
    for _ in range(3000):
        target = _rand_scalar(row_rng)
        ip = _rand_scalar(row_rng)
        # The real caller always passes a dict ``geo`` (via _normalize_geo or
        # the hop-geo isinstance guard); non-dict geolocation is exercised
        # through the full formatter parity test below.
        g = oracle_normalize_geo(_rand_geo(row_rng))
        hop = _rand_hop(row_rng) if row_rng.random() < 0.5 else None
        # _geo_csv_row's contract is ``dict | None`` for hop (the real caller
        # only ever passes dicts produced by _normalize_hops); non-dict hops
        # are exercised through the full formatter parity test below.
        hop_arg = hop if isinstance(hop, dict) else None
        got_row = _geo_csv_row(target, ip, g, hop_arg)  # type: ignore[arg-type]
        exp_row = oracle_geo_csv_row(target, ip, g, hop_arg)
        row_cases += 1
        if got_row != exp_row:
            report("_geo_csv_row", got_row, exp_row, (target, ip, g, hop_arg))
    print(f"_geo_csv_row: {row_cases} cases")

    # fetch depth guard: shallow accepted, 500-deep and 2000-deep rejected
    def deep_lists(n: int) -> list:
        root: list = []
        cur: list = root
        for _ in range(n - 1):
            nxt: list = []
            cur.append(nxt)
            cur = nxt
        return root

    depth_cases: list[object] = [
        {},
        {"status": "success"},
        {"country": deep_lists(499)},
        deep_lists(499),
        {"country": deep_lists(500)},
        deep_lists(500),
        {"country": deep_lists(2000)},
        deep_lists(2000),
        "string",
        42,
        None,
    ]
    depth_mism = 0
    for cd in depth_cases:
        got = _exceeds_max_fetch_depth(cd)  # type: ignore[arg-type]
        exp = oracle_exceeds_max_fetch_depth(cd)
        if got != exp:
            depth_mism += 1
            if depth_mism <= 10:
                print("MISMATCH fetch depth", repr(cd)[:120], got, exp)
    print(f"_exceeds_max_fetch_depth: {len(depth_cases)} cases, {depth_mism} mismatches")
    mismatches += depth_mism

    # Full formatter parity over a large randomized matrix.
    payload_rng = random.Random(2024)
    matrix = [_rand_payload(payload_rng) for _ in range(4000)]
    csv_mism = 0
    md_mism = 0
    for data in matrix:
        gc = format_geo_report_csv(data)  # type: ignore[arg-type]
        ec = oracle_format_csv(data)
        if gc != ec:
            csv_mism += 1
            report("format_geo_report_csv", gc, ec, data)
        gm = format_geo_report_markdown(data)  # type: ignore[arg-type]
        em = oracle_format_markdown(data)
        if gm != em:
            md_mism += 1
            report("format_geo_report_markdown", gm, em, data)
    print(f"format_geo_report_csv: {len(matrix)} cases, {csv_mism} mismatches")
    print(f"format_geo_report_markdown: {len(matrix)} cases, {md_mism} mismatches")

    if mismatches:
        print(f"TOTAL MISMATCHES: {mismatches}")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())