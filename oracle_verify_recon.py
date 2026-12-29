#!/usr/bin/env python3
"""Independent oracle verification for ethscan.recon pure helpers.

This script verifies the pure helpers in ethscan.recon against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- _normalize_domain  (via ethscan.target.normalize_host)
- _markdown_escape
- _as_dict
- _as_list
- format_recon_report_json
- format_recon_report_markdown
- format_recon_report_csv

The script runs silently on success, prints mismatches on failure, and exits
with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``run_recon`` performs network I/O
(subdomains, dns, whois, geo, trace) and is intentionally out of scope.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from collections.abc import Mapping
from typing import Any, cast

from ethscan.recon import (
    _as_dict,
    _as_list,
    _markdown_escape,
    _normalize_domain,
    format_recon_report_csv,
    format_recon_report_json,
    format_recon_report_markdown,
)
from ethscan.target import normalize_host


def oracle_normalize_domain(target: object) -> str:
    return normalize_host(cast(str, target))


def oracle_markdown_escape(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def oracle_as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def oracle_as_list(value: object) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, (tuple, set)):
        return list(value)
    return []


def oracle_sanitize_csv_cell(value: Any) -> Any:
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


def oracle_format_json(data: Any) -> str:
    return json.dumps(data if isinstance(data, dict) else {}, indent=2, default=str)


def oracle_format_markdown(data: object) -> str:
    # Re-implement markdown formatter mirroring ethscan.recon
    data = oracle_as_dict(data)
    lines = ["# ethscan Reconnaissance Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Domain:** {data.get('domain', '')}")
    modules_run = oracle_as_list(data.get("modules_run"))
    modules_run_str = ", ".join(str(m) for m in modules_run) if modules_run else "None"
    lines.append(f"- **Modules Run:** {modules_run_str}")
    lines.append("")

    subdomains = data.get("subdomains")
    if isinstance(subdomains, dict):
        lines.append("## Subdomain Enumeration")
        lines.append(f"- **Subdomains Tested:** {subdomains.get('subdomains_tested', 0)}")
        lines.append(f"- **Resolved:** {subdomains.get('resolved_count', 0)}")
        resolver = subdomains.get("resolver")
        if resolver:
            lines.append(f"- **Resolver:** {resolver} (dnspython: {'Yes' if subdomains.get('dnspython_available') else 'No'})")
        lines.append("")
        resolved = oracle_as_list(subdomains.get("resolved"))
        if resolved:
            lines.append("### Resolved Subdomains")
            lines.append("| Subdomain | Hostname | IP |")
            lines.append("|-----------|----------|----|")
            for entry_raw in resolved:
                entry = oracle_as_dict(entry_raw)
                lines.append(
                    f"| {oracle_markdown_escape(entry.get('subdomain', ''))} | "
                    f"{oracle_markdown_escape(entry.get('hostname', ''))} | "
                    f"{oracle_markdown_escape(entry.get('ip', ''))} |"
                )
            lines.append("")

    dns = data.get("dns")
    if isinstance(dns, dict):
        lines.append("## DNS Record Enumeration")
        record_types_queried = oracle_as_list(dns.get("record_types_queried"))
        queried = ", ".join(str(r) for r in record_types_queried)
        lines.append(f"- **Record Types Queried:** {queried}")
        lines.append(f"- **dnspython Available:** {'Yes' if dns.get('dnspython_available') else 'No'}")
        lines.append("")
        records = oracle_as_dict(dns.get("records"))
        for rtype, values in records.items():
            lines.append(f"### {rtype} Records")
            if isinstance(values, (list, tuple, set)):
                if values:
                    for value in values:
                        lines.append(f"- {value}")
                else:
                    lines.append("*No records found*")
            elif values:
                lines.append(f"- {values}")
            else:
                lines.append("*No records found*")
            lines.append("")

    whois = data.get("whois")
    if isinstance(whois, dict):
        lines.append("## WHOIS Lookup")
        parsed = oracle_as_dict(whois.get("parsed"))
        lines.append(f"- **Server:** {whois.get('server', 'N/A')}:{whois.get('port', 'N/A')}")
        lines.append(f"- **Registrar:** {parsed.get('registrar') or 'N/A'}")
        lines.append(f"- **Creation Date:** {parsed.get('creation_date') or 'N/A'}")
        lines.append(f"- **Expiration Date:** {parsed.get('expiration_date') or 'N/A'}")
        lines.append(f"- **Registrant Organization:** {parsed.get('registrant_org') or 'N/A'}")
        lines.append("")
        nameservers = oracle_as_list(parsed.get("nameservers"))
        if nameservers:
            lines.append("### Nameservers")
            for ns in nameservers:
                lines.append(f"- {ns}")
            lines.append("")
        status_codes = oracle_as_list(parsed.get("status_codes"))
        if status_codes:
            lines.append("### Status Codes")
            for status in status_codes:
                lines.append(f"- {status}")
            lines.append("")

    geo = data.get("geo")
    if isinstance(geo, dict):
        lines.append("## IP Geolocation")
        geo_data = geo.get("geolocation")
        if isinstance(geo_data, dict):
            if geo_data.get("status") == "success":
                fields_map = {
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
                for key, label in fields_map.items():
                    value = geo_data.get(key)
                    if value is not None and value != "":
                        lines.append(f"- **{label}:** {value}")
                if geo_data.get("cached"):
                    lines.append("- **Cached:** Yes")
                if geo_data.get("offline_fallback"):
                    lines.append("- **Offline Fallback:** Yes")
            else:
                lines.append(f"- **Status:** {geo_data.get('status', 'fail')}")
                if geo_data.get("error"):
                    lines.append(f"- **Error:** {geo_data.get('error')}")
        else:
            lines.append("*No geolocation data available.*")
        lines.append("")

    trace = data.get("trace")
    if isinstance(trace, dict):
        lines.append("## TCP Traceroute")
        lines.append(f"- **Port:** {trace.get('port', 'N/A')}")
        lines.append(f"- **Max Hops:** {trace.get('max_hops', 'N/A')}")
        lines.append(f"- **Probes per Hop:** {trace.get('probes_per_hop', 'N/A')}")
        raw_avail = trace.get("raw_socket_available")
        lines.append(f"- **Raw Socket:** {'available' if raw_avail else 'unavailable (fallback mode)'}")
        dest = trace.get("destination_reached")
        lines.append(f"- **Destination Reached:** {'Yes' if dest else 'No'}")
        lines.append("")
        hops = oracle_as_list(trace.get("hops"))
        if hops:
            lines.append("### Hop Table")
            lines.append("| Hop | IP | RTT (ms) | Response | Reached |")
            lines.append("|-----|-----|----------|----------|---------|")
            for hop_raw in hops:
                hop = oracle_as_dict(hop_raw)
                hop_num = hop.get("hop", "")
                ip = str(hop.get("ip") or "*").replace("|", "\\|")
                rtt = hop.get("rtt_avg_ms")
                rtt_str = str(rtt) if rtt is not None else str(hop.get("rtt_ms") or "")
                response = str(hop.get("response_type") or "").replace("|", "\\|")
                reached = "Yes" if hop.get("reached_destination") else "No"
                lines.append(f"| {hop_num} | {ip} | {rtt_str} | {response} | {reached} |")
            lines.append("")

    notes = oracle_as_list(data.get("notes"))
    if notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)


def oracle_format_csv(data: object) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")
    # We'll sanitize manually per cell
    def wrow(row: list[object]) -> None:
        writer.writerow([oracle_sanitize_csv_cell(c) for c in row])
    wrow(["module", "field", "value"])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    wrow(["meta", "target", data.get("target", "")])
    wrow(["meta", "domain", data.get("domain", "")])
    modules_run = oracle_as_list(data.get("modules_run"))
    wrow(["meta", "modules_run", ",".join(str(m) for m in modules_run)])

    subdomains = data.get("subdomains")
    if isinstance(subdomains, dict):
        for entry_raw in oracle_as_list(subdomains.get("resolved")):
            entry = oracle_as_dict(entry_raw)
            wrow(["subdomains", entry.get("hostname", ""), entry.get("ip") or ""])

    dns = data.get("dns")
    if isinstance(dns, dict):
        records = oracle_as_dict(dns.get("records"))
        for rtype, values in records.items():
            if isinstance(values, (list, tuple, set)):
                for value in values:
                    wrow(["dns", str(rtype), str(value)])
            elif values is not None:
                wrow(["dns", str(rtype), str(values)])

    whois = data.get("whois")
    if isinstance(whois, dict):
        parsed = oracle_as_dict(whois.get("parsed"))
        for key in ("registrar", "creation_date", "expiration_date", "registrant_org"):
            if parsed.get(key):
                wrow(["whois", key, str(parsed.get(key))])
        for ns in oracle_as_list(parsed.get("nameservers")):
            wrow(["whois", "nameserver", str(ns)])
        for status in oracle_as_list(parsed.get("status_codes")):
            wrow(["whois", "status_code", str(status)])

    geo = data.get("geo")
    if isinstance(geo, dict):
        geo_data = oracle_as_dict(geo.get("geolocation"))
        if geo_data.get("error"):
            wrow(["geo", "error", str(geo_data["error"])])
        for key in ("query", "country", "regionName", "city", "lat", "lon", "isp", "org", "as", "reverse"):
            if geo_data.get(key) is not None and geo_data.get(key) != "":
                wrow(["geo", key, str(geo_data.get(key))])

    trace = data.get("trace")
    if isinstance(trace, dict):
        for hop_raw in oracle_as_list(trace.get("hops")):
            hop = oracle_as_dict(hop_raw)
            hop_num = hop.get("hop", hop.get("ttl", ""))
            wrow(["trace", f"hop_{hop_num}", hop.get("ip") or ""])

    for note in oracle_as_list(data.get("notes")):
        wrow(["notes", "", str(note)])

    return output.getvalue().rstrip("\r\n")


def check(name: str, actual: Any, expected: Any) -> bool:
    if actual != expected:
        print(f"MISMATCH {name}:")
        print(f"  actual:   {actual!r}")
        print(f"  expected: {expected!r}")
        return False
    return True


def main() -> int:
    random.seed(20261130)
    failures = 0

    # _normalize_domain
    for t in ["example.com", "https://example.com/path", "  EXAMPLE.COM  ", "192.168.1.1", "::1"]:
        if not check("_normalize_domain", _normalize_domain(t), oracle_normalize_domain(t)):
            failures += 1
    # hostile
    a: object
    b: object
    for bad_t in [None, 123, "", "http://[::1]:8080/x"]:
        try:
            a = _normalize_domain(bad_t)  # type: ignore[arg-type]
        except Exception as e:  # noqa
            a = ("EXC", type(e).__name__, str(e))
        try:
            b = oracle_normalize_domain(bad_t)  # type: ignore[arg-type]
        except Exception as e:  # noqa
            b = ("EXC", type(e).__name__, str(e))
        if not check("_normalize_domain hostile", a, b):
            failures += 1

    # _markdown_escape
    for text in ["a|b", "line1\nline2", 123, None, ""]:
        if not check("_markdown_escape", _markdown_escape(text), oracle_markdown_escape(text)):
            failures += 1

    # _as_dict / _as_list
    for v in [{}, {"a": 1}, None, "x", [1, 2], (1, 2), {1, 2}]:
        if not check("_as_dict", _as_dict(v), oracle_as_dict(v)):
            failures += 1
        if not check("_as_list", _as_list(v), oracle_as_list(v)):
            failures += 1

    # formatters over hostile matrix
    hostile_reports: list[Mapping[str, object]] = []
    hostile_reports.append({})
    hostile_reports.append({"target": "t", "domain": "d", "modules_run": ["dns"], "dns": {"records": {"A": "1.2.3.4"}}})
    hostile_reports.append({"target": "t", "domain": "d", "modules_run": [1, 2], "dns": {"records": {"A": ["1.2.3.4", "5.6.7.8"]}}})
    hostile_reports.append({"target": "=cmd", "domain": "d", "notes": ["note\nwith|pipe"]})
    # random
    for _ in range(3000):
        r = {
            "target": random.choice(["example.com", "=cmd", None, 123, ""]),
            "domain": random.choice(["example.com", None]),
            "modules_run": random.choice([None, [], ["dns", "whois"], [1, 2]]),
            "dns": random.choice([None, {"records": {"A": random.choice([None, "1.2.3.4", ["a", "b"], (1, 2)])}, "record_types_queried": ["A"]}, "notdict"]),
            "notes": random.choice([None, [], ["n1", "n2"]]),
        }
        hostile_reports.append(r)

    for data in hostile_reports:
        if not check("json", format_recon_report_json(data), oracle_format_json(data)):
            failures += 1
        if not check("md", format_recon_report_markdown(data), oracle_format_markdown(data)):
            failures += 1
        if not check("csv", format_recon_report_csv(data), oracle_format_csv(data)):
            failures += 1

    if failures:
        print(f"FAIL: {failures} mismatches")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
