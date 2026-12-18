"""TCP traceroute using TTL-incremented probes (stdlib-only).

A target that does not contain a usable host is rejected with a
:class:`~ethscan.target.TargetSpecError`, so the CLI can report it as a
usage error instead of letting a raw traceback escape.
"""
from __future__ import annotations

import contextlib
from ethscan.fileio import csv_writer
import io
import json
import socket
import time
from typing import Any

from ethscan.target import TargetSpecError, normalize_host

DEFAULT_PORT = 80
DEFAULT_MAX_HOPS = 30
DEFAULT_TIMEOUT = 2.0
DEFAULT_PROBES_PER_HOP = 3
DEFAULT_MAX_DEPTH = 2

__all__ = [
    "TargetSpecError",
    "format_trace_report_json",
    "format_trace_report_markdown",
    "run_trace",
]


def _normalize_host(target: str) -> str:
    """Wrapper around :func:`ethscan.target.normalize_host` for backward compatibility."""
    return normalize_host(target)


def _fmt_rtt(rtt_ms: float | None) -> str:
    if rtt_ms is None:
        return "N/A"
    if isinstance(rtt_ms, bool):
        return "N/A"
    if isinstance(rtt_ms, (int, float)):
        return f"{rtt_ms:.2f}ms"
    if isinstance(rtt_ms, str):
        with contextlib.suppress(TypeError, ValueError):
            return f"{float(rtt_ms):.2f}ms"
        return "N/A"
    return "N/A"


def _probe_once(dst: str | tuple[str, int] | tuple[str, int, int, int] | tuple[int, bytes], port: int, ttl: int, timeout: float,
                family: int = socket.AF_INET) -> dict[str, Any]:
    """Probe a single hop with a TTL-limited TCP connect.

    ``dst`` may be a host string (connected as ``(dst, port)``) or a resolved
    sockaddr tuple from :func:`socket.getaddrinfo` (connected directly). The
    resolved address family selects the socket family and the hop-limit socket
    option (``IP_TTL`` for IPv4, ``IPV6_UNICAST_HOPS`` for IPv6).
    """
    try:
        sock = socket.socket(family, socket.SOCK_STREAM)
    except Exception as e:  # noqa: BLE001 - socket() can raise any OSError subclass
        return {"hop_ip": None, "rtt_ms": None, "reached": False, "error": str(e)}

    try:
        if family == socket.AF_INET6:
            hop_limit_opt = getattr(socket, "IPV6_UNICAST_HOPS", None)
            if hop_limit_opt is not None:
                sock.setsockopt(socket.IPPROTO_IPV6, hop_limit_opt, ttl)
        else:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
        sock.settimeout(timeout)
        start = time.time()
        if isinstance(dst, tuple):
            sock.connect(dst)
            hop_ip = dst[0]
        else:
            sock.connect((dst, port))
            hop_ip = dst
        end = time.time()
        rtt_ms = (end - start) * 1000.0
    except socket.timeout:
        return {"hop_ip": None, "rtt_ms": None, "reached": False, "error": None}
    except OSError:
        return {"hop_ip": None, "rtt_ms": None, "reached": False, "error": None}
    else:
        return {"hop_ip": hop_ip, "rtt_ms": rtt_ms, "reached": True, "error": None}
    finally:
        with contextlib.suppress(Exception):
            sock.close()


def _trace_single(
    target: str,
    port: int,
    max_hops: int,
    timeout: float,
    probes_per_hop: int,
) -> dict[str, Any]:
    """Trace a single target and return the result.

    Raises:
        TargetSpecError: If the target does not contain a usable host. The
            error is a :class:`ValueError` subclass, so callers that treat
            an unusable target as a failed probe keep working unchanged.
    """
    host = normalize_host(target)

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM,
                                   proto=socket.IPPROTO_TCP)
    except Exception as e:  # noqa: BLE001 - getaddrinfo can raise any OSError subclass
        return {
            "target": host,
            "host": host,
            "ip": None,
            "dst_ip": None,
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "reached_destination": False,
            "reached": False,
            "error": str(e),
            "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
        }

    if not infos:
        err = OSError(f"no address found for {host}:{port}")
        return {
            "target": host,
            "host": host,
            "ip": None,
            "dst_ip": None,
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "reached_destination": False,
            "reached": False,
            "error": str(err),
            "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
        }

    family, _socktype, _proto, _canonname, sockaddr = infos[0]
    dst_ip = sockaddr[0]

    hops: list[dict[str, Any]] = []
    reached = False
    for ttl in range(1, max_hops + 1):
        rtt_list: list[float] = []
        hop_ip = None
        reached_hop = False
        probe_results: list[dict[str, Any]] = []
        for _probes_done in range(1, max(1, probes_per_hop) + 1):
            res = _probe_once(sockaddr, port, ttl, timeout, family)
            if res.get("error"):
                hop_obj = {
                    "hop": ttl,
                    "ttl": ttl,
                    "ip": None,
                    "host": "*",
                    "response_type": "ERROR",
                    "rtt_ms": None,
                    "rtt_avg_ms": None,
                    "probes": probe_results,
                    "reached_destination": False,
                    "reached": False,
                    "error_code": res.get("error"),
                }
                hops.append(hop_obj)
                return {
                    "target": host,
                    "host": host,
                    "ip": dst_ip,
                    "dst_ip": dst_ip,
                    "port": port,
                    "max_hops": max_hops,
                    "timeout": timeout,
                    "probes_per_hop": probes_per_hop,
                    "raw_socket_available": False,
                    "hops": hops,
                    "hop_count": len(hops),
                    "destination_reached": False,
                    "reached_destination": False,
                    "reached": False,
                    "error": res.get("error"),
                    "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
                }
            probe_rtt = res["rtt_ms"]
            probe_ip = res["hop_ip"]
            probe_results.append({
                "hop": ttl,
                "ttl": ttl,
                "ip": probe_ip,
                "host": probe_ip or "*",
                "response_type": "ICMP_TTL_EXCEEDED" if not res["reached"] else "REACHED",
                "rtt_ms": round(probe_rtt, 2) if probe_rtt is not None else None,
                "reached_destination": bool(res["reached"]),
                "error_code": None,
            })
            if res["reached"]:
                hop_ip = res["hop_ip"]
                if res["rtt_ms"] is not None:
                    rtt_list.append(res["rtt_ms"])
                reached_hop = True
                break
            if res["hop_ip"]:
                hop_ip = res["hop_ip"]
            if res["rtt_ms"] is not None:
                rtt_list.append(res["rtt_ms"])
        rtt_avg = sum(rtt_list) / len(rtt_list) if rtt_list else None
        hop_obj = {
            "hop": ttl,
            "ttl": ttl,
            "ip": hop_ip,
            "host": hop_ip or "*",
            "response_type": "REACHED" if reached_hop else ("NO-RESPONSE" if not rtt_list else "ICMP_TTL_EXCEEDED"),
            "rtt_ms": round(rtt_avg, 2) if rtt_avg is not None else None,
            "rtt_avg_ms": round(rtt_avg, 2) if rtt_avg is not None else None,
            "probes": probe_results,
            "reached_destination": reached_hop,
            "reached": reached_hop,
            "error_code": None,
        }
        hops.append(hop_obj)
        if reached_hop:
            reached = True
            break

    return {
        "target": host,
        "host": host,
        "ip": dst_ip,
        "dst_ip": dst_ip,
        "port": port,
        "max_hops": max_hops,
        "timeout": timeout,
        "probes_per_hop": probes_per_hop,
        "raw_socket_available": False,
        "hops": hops,
        "hop_count": len(hops),
        "destination_reached": reached,
        "reached_destination": reached,
        "reached": reached,
        "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
    }


def _extract_hop_ips(hops: list[dict[str, Any]]) -> list[str]:
    """Extract unique hop IPs from trace results (excluding the destination).

    The IPs are returned in first-seen order. A ``set`` would make the order
    depend on the process hash seed (``PYTHONHASHSEED``), so the recursive
    traceroute sections of the JSON/Markdown/CSV reports would list hops in a
    different order on every run; preserving insertion order keeps the output
    reproducible.
    """
    ips: list[str] = []
    seen: set[str] = set()
    for hop in hops:
        ip = hop.get("ip")
        if isinstance(ip, str) and ip and not hop.get("reached_destination", False):
            if ip not in seen:
                seen.add(ip)
                ips.append(ip)
    return ips


def run_trace(
    target: str,
    port: int = DEFAULT_PORT,
    max_hops: int = DEFAULT_MAX_HOPS,
    timeout: float = DEFAULT_TIMEOUT,
    probes_per_hop: int = DEFAULT_PROBES_PER_HOP,
    raw_socket: object = None,
    recursive: bool = False,
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> dict[str, Any]:
    """Run TCP traceroute, optionally recursively tracing intermediate hops."""
    # First, trace the main target
    main_result = _trace_single(target, port, max_hops, timeout, probes_per_hop)

    # If not recursive or destination not reached, return the main result
    if not recursive or not main_result.get("destination_reached", False):
        if recursive:
            main_result.setdefault("notes", []).append("Recursive tracing enabled but destination not reached")
        return main_result

    # Extract intermediate hop IPs
    hop_ips = _extract_hop_ips(main_result.get("hops", []) or [])
    if not hop_ips:
        main_result.setdefault("notes", []).append("Recursive tracing enabled but no intermediate hops found")
        main_result["recursive"] = True
        main_result["max_depth"] = max_depth
        main_result["recursive_traces"] = []
        return main_result

    # Recursively trace each hop IP up to max_depth
    recursive_results: list[dict[str, Any]] = []
    seen_targets: set[str] = {main_result.get("target", "").lower()}

    def _recursive_trace(targets: list[str], depth: int) -> None:
        if depth > max_depth or not targets:
            return
        next_targets: list[str] = []
        for t in targets:
            t_lower = t.lower()
            if t_lower in seen_targets:
                continue
            seen_targets.add(t_lower)
            res = _trace_single(t, port, max_hops, timeout, probes_per_hop)
            recursive_results.append(res)
            if res.get("destination_reached", False):
                next_targets.extend(_extract_hop_ips(res.get("hops", [])))
        if next_targets:
            _recursive_trace(next_targets, depth + 1)

    _recursive_trace(hop_ips, 1)

    # Combine results
    main_result["recursive"] = True
    main_result["max_depth"] = max_depth
    main_result["recursive_traces"] = recursive_results
    main_result.setdefault("notes", []).append(f"Recursive tracing completed for {len(recursive_results)} intermediate hops (max depth: {max_depth})")

    return main_result


def format_trace_report_json(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, default=str)


def format_trace_report_markdown(result: dict[str, Any]) -> str:
    if not isinstance(result, dict):
        result = {}
    lines: list[str] = []
    lines.append("# TCP Traceroute Report")
    lines.append("")
    lines.append(f"**Target:** {result.get('target', result.get('host', 'N/A'))}")
    ip = result.get('dst_ip') or result.get('ip')
    if ip:
        lines.append(f"**Destination IP:** {ip}")
    lines.append(f"**Port:** {result.get('port', DEFAULT_PORT)}")
    lines.append(f"**Max Hops:** {result.get('max_hops', DEFAULT_MAX_HOPS)}")
    lines.append(f"**Timeout:** {result.get('timeout', DEFAULT_TIMEOUT)}s")
    lines.append(f"**Probes per Hop:** {result.get('probes_per_hop', DEFAULT_PROBES_PER_HOP)}")
    if result.get("recursive"):
        lines.append(f"**Recursive:** Yes (max depth: {result.get('max_depth', DEFAULT_MAX_DEPTH)})")
    if result.get("error"):
        lines.append(f"**Error:** {result.get('error')}")
    if result.get("notes"):
        notes = result.get("notes") or []
        if isinstance(notes, (list, tuple, set)):
            for n in notes:
                lines.append(f"**Note:** {n}")
    lines.append("")

    hops = result.get("hops", []) or []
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
            hop_no = h.get("hop", h.get("ttl", "?"))
            ip = h.get("ip") or "*"
            host_raw = h.get("host") or ip or "*"
            host = str(host_raw)
            resp = h.get("response_type") or ("REACHED" if h.get("reached") else "NO-RESPONSE")
            rtt = _fmt_rtt(h.get("rtt_avg_ms") or h.get("rtt_ms"))
            reached = "Yes" if (h.get("reached_destination") or h.get("reached")) else "No"
            lines.append(f"| {hop_no} | {ip} | {host} | {resp} | {rtt} | {reached} |")
    else:
        lines.append("No hops recorded.")
    lines.append("")
    reached_flag = result.get("destination_reached") or result.get("reached_destination") or result.get("reached")
    lines.append(f"**Reached target:** {'Yes' if bool(reached_flag) else 'No'}")

    # Add recursive trace sections
    recursive_traces = result.get("recursive_traces", [])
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
                    hop_no = h.get("hop", h.get("ttl", "?"))
                    ip = h.get("ip") or "*"
                    host_raw = h.get("host") or ip or "*"
                    host = str(host_raw)
                    resp = h.get("response_type") or ("REACHED" if h.get("reached") else "NO-RESPONSE")
                    rtt = _fmt_rtt(h.get("rtt_avg_ms") or h.get("rtt_ms"))
                    reached = "Yes" if (h.get("reached_destination") or h.get("reached")) else "No"
                    lines.append(f"| {hop_no} | {ip} | {host} | {resp} | {rtt} | {reached} |")
            else:
                lines.append("No hops recorded.")
            lines.append("")
            trace_reached = trace_res.get("destination_reached") or trace_res.get("reached_destination") or trace_res.get("reached")
            lines.append(f"**Reached target:** {'Yes' if bool(trace_reached) else 'No'}")
            lines.append("")

    return "\n".join(lines)


def format_trace_report_csv(result: dict[str, Any]) -> str:
    """Format trace results as CSV."""
    if not isinstance(result, dict):
        result = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "hop",
        "ip",
        "host",
        "response_type",
        "rtt_ms",
        "reached_destination",
    ])

    def _write_hops(target: Any, hops: list[dict[str, Any]]) -> None:
        if not isinstance(hops, (list, tuple, set)):
            hops = []
        for hop in hops:
            if not isinstance(hop, dict):
                continue
            hop_no = hop.get("hop", hop.get("ttl", ""))
            rtt = hop.get("rtt_avg_ms")
            if rtt is None:
                rtt = hop.get("rtt_ms")
            writer.writerow([
                target,
                hop_no,
                hop.get("ip") or "",
                hop.get("host") or "",
                hop.get("response_type") or "",
                rtt if rtt is not None else "",
                "true" if (hop.get("reached_destination") or hop.get("reached")) else "false",
            ])

    _write_hops(result.get("target", ""), result.get("hops") or [])
    recursive_traces = result.get("recursive_traces", []) or []
    if not isinstance(recursive_traces, (list, tuple, set)):
        recursive_traces = []
    for trace_res in recursive_traces:
        if not isinstance(trace_res, dict):
            continue
        _write_hops(trace_res.get("target", ""), trace_res.get("hops") or [])
    return output.getvalue().rstrip("\r\n")
