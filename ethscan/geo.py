"""IP geolocation lookup module for ethscan.

Performs IP geolocation using a public IP-to-location API with caching
and offline fallback. Stdlib only.
"""
from __future__ import annotations

import io
import json
import math
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, cast

from ethscan.fileio import load_json, csv_writer, _sanitize_nonfinite
from ethscan.target import normalize_host, strip_userinfo_bracketed

DEFAULT_API_URL = "http://ip-api.com/json/"
DEFAULT_TIMEOUT = 5.0
CACHE_DIR = Path.home() / ".cache" / "ethscan"
CACHE_FILE = CACHE_DIR / "geo_cache.json"
CACHE_TTL = 86400
DEFAULT_MAX_DEPTH = 30

MAX_FETCH_DEPTH = 500


def _exceeds_max_fetch_depth(value: object) -> bool:
    """Return whether a parsed API body nests deeper than ``MAX_FETCH_DEPTH``.

    The JSON parser accepts nesting far deeper than the report formatters can
    render (they recurse per level via ``ethscan.fileio._sanitize_nonfinite``
    and ``json.dumps`` and raise ``RecursionError`` once the total approaches
    the interpreter limit). An over-deep body is therefore unreadable: reject
    it here so it never reaches the formatter or the on-disk cache. The check
    is iterative over the parsed structure, so it cannot recurse itself, and
    the top-level object counts as depth 1. The limit is kept well below the
    default recursion limit so accepted bodies always render.
    """
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > MAX_FETCH_DEPTH:
            return True
        if isinstance(item, dict):
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)
    return False

FIELDS = [
    "query",
    "status",
    "country",
    "countryCode",
    "region",
    "regionName",
    "city",
    "zip",
    "lat",
    "lon",
    "timezone",
    "isp",
    "org",
    "as",
    "reverse",
]


def _normalize_target(target: str) -> str:
    """Extract a bare hostname or IP from a target that may be a URL."""
    return normalize_host(target, default_scheme="http://")


def _resolve_host(host: str) -> str | None:
    """Resolve a hostname to an IP address (IPv4 or IPv6), returning None on failure."""
    try:
        infos = socket.getaddrinfo(
            host, None, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return None

    if not infos:
        return None

    info = infos[0]
    sockaddr: tuple[str, ...] = info[4]  # type: ignore[assignment]
    ip = sockaddr[0]
    return ip


def _load_cache() -> dict[str, dict[str, Any]]:
    """Load the geolocation cache from disk.

    The cache is written by the toolkit itself, so a cache file that cannot be
    used is an empty cache and never an error: it is read leniently, so a
    file that holds a stray byte is used as far as it can be read, and only
    the entries that are mappings are returned, so that the callers can copy
    them without a type check.
    """
    if not CACHE_FILE.exists():
        return {}
    try:
        data = load_json(str(CACHE_FILE))
    except (ValueError, OSError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: entry for key, entry in data.items() if isinstance(entry, dict)}


def _save_cache(cache: dict[str, dict[str, Any]]) -> None:
    """Save the geolocation cache to disk."""
    try:
        from ethscan.fileio import write_json

        write_json(CACHE_FILE, cache)
    except OSError:
        pass


def _is_cache_valid(entry: dict[str, Any], ttl: int = CACHE_TTL) -> bool:
    """Check if a cache entry is still valid.

    An entry that is not a mapping, or whose timestamp is not a finite
    number, is never fresh: it is stale data that must not be served as a
    current result.
    """
    if not isinstance(entry, dict) or "timestamp" not in entry:
        return False
    try:
        timestamp = float(entry["timestamp"])
    except (TypeError, ValueError):
        return False
    if not math.isfinite(timestamp):
        return False
    return (time.time() - timestamp) < ttl


def _fetch_geo_data(ip: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any] | None:
    """Fetch geolocation data from the public API."""
    url = f"{DEFAULT_API_URL}{ip}?fields={','.join(FIELDS)}"
    try:
        url = strip_userinfo_bracketed(url)
        req = urllib.request.Request(url, headers={"User-Agent": "ethscan/0.1"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            try:
                data = json.loads(response.read().decode("utf-8", errors="replace"))
            except (ValueError, TypeError, RecursionError):
                return None
        if _exceeds_max_fetch_depth(data):
            return None
        if data.get("status") == "success":
            data["timestamp"] = time.time()
        else:
            return None
    except Exception:  # noqa: BLE001 - urlopen/JSON can raise any failure; swallow to None
        return None
    else:
        return cast(dict[str, Any], data)


def _get_cached_or_fetch(
    ip: str, timeout: float, use_cache: bool, offline_fallback: bool
) -> dict[str, object]:
    """Get geolocation data from cache or fetch from API."""
    cache = _load_cache() if use_cache else {}

    if use_cache and ip in cache and _is_cache_valid(cache[ip]):
        result = dict(cache[ip])
        result["cached"] = True
        return result

    data = _fetch_geo_data(ip, timeout)

    if data is None:
        if offline_fallback and use_cache and ip in cache:
            result = dict(cache[ip])
            result["cached"] = True
            result["offline_fallback"] = True
            return result
        return {
            "query": ip,
            "status": "fail",
            "error": "Failed to fetch geolocation data",
            "cached": False,
        }

    if use_cache:
        cache[ip] = data
        _save_cache(cache)

    data["cached"] = False
    return data


def run_geo(
    target: str,
    timeout: float = DEFAULT_TIMEOUT,
    use_cache: bool = True,
    offline_fallback: bool = True,
    api_url: str | None = None,
    recursive: bool = False,
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> dict[str, object]:
    """Run IP geolocation lookup against target.

    Args:
        target: IP address, hostname, or URL (e.g., "8.8.8.8", "example.com", "https://example.com").
        timeout: API request timeout in seconds.
        use_cache: Whether to use local filesystem cache.
        offline_fallback: Whether to use stale cache when API is unavailable.
        api_url: Optional custom API base URL (must support same query format as ip-api.com).
        recursive: If True, run a traceroute to the target and geolocate each discovered hop IP.
        max_depth: Maximum number of traceroute hops when recursive is enabled (default 30, capped at 128).

    Returns:
        Structured results dict with geolocation data, metadata, and optional per-hop geolocation.
    """
    global DEFAULT_API_URL
    original_api = DEFAULT_API_URL
    if api_url:
        DEFAULT_API_URL = api_url.rstrip("/") + "/"

    try:
        host = _normalize_target(target)
        ip = _resolve_host(host)

        notes: list[str] = []

        if ip is None:
            notes.append(f"Could not resolve host {host!r} to an IP address")
            return {
                "target": target,
                "host": host,
                "ip": None,
                "timeout": timeout,
                "use_cache": use_cache,
                "offline_fallback": offline_fallback,
                "recursive": recursive,
                "max_depth": max_depth,
                "geolocation": None,
                "hops": [],
                "hop_count": 0,
                "notes": notes,
            }

        geo_data = _get_cached_or_fetch(ip, timeout, use_cache, offline_fallback)

        if geo_data.get("cached"):
            notes.append("Result served from cache")
        if geo_data.get("offline_fallback"):
            notes.append("API unavailable; used stale cached data (offline fallback)")

        hops: list[dict[str, object]] = []
        hop_count = 0

        if recursive:
            try:
                from ethscan.trace import run_trace

                trace_result = run_trace(
                    target,
                    timeout=timeout,
                    max_hops=max_depth,
                )
                seen_ips: set[str] = set()
                for hop in trace_result.get("hops", []):
                    hop_ip = hop.get("ip")
                    if not hop_ip or hop_ip in seen_ips:
                        continue
                    seen_ips.add(hop_ip)
                    hop_geo = _get_cached_or_fetch(hop_ip, timeout, use_cache, offline_fallback)
                    hops.append(
                        {
                            "hop": hop.get("hop"),
                            "ip": hop_ip,
                            "host": hop.get("host"),
                            "response_type": hop.get("response_type"),
                            "rtt_avg_ms": hop.get("rtt_avg_ms"),
                            "geolocation": hop_geo,
                        }
                    )
                hop_count = len(hops)
                if trace_result.get("notes"):
                    for trace_note in trace_result["notes"]:
                        notes.append(f"traceroute: {trace_note}")
            except Exception as exc:  # noqa: BLE001 - traceroute module failures are heterogeneous
                notes.append(f"recursive hop geolocation failed: {exc}")

        result = {
            "target": target,
            "host": host,
            "ip": ip,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "recursive": recursive,
            "max_depth": max_depth,
            "geolocation": geo_data,
            "hops": hops,
            "hop_count": hop_count,
            "notes": notes,
        }
        return result
    finally:
        DEFAULT_API_URL = original_api


def format_geo_report_json(data: dict[str, object]) -> str:
    """Format geolocation results as JSON."""
    return json.dumps(_sanitize_nonfinite(data), indent=2, default=str)


def _markdown_escape(text: object) -> str:
    """Escape pipe characters and newlines for Markdown table cells."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _normalize_hops(hops: Any) -> list[dict[str, object]]:
    """Coerce a hostile ``hops`` value into a list of dicts.

    Non-list/tuple values normalize to an empty list. List/tuple elements
    that are not dicts are dropped so the formatters never call ``.get``
    on a non-dict (which would raise ``AttributeError``).
    """
    if not isinstance(hops, (list, tuple)):
        return []
    return [h for h in hops if isinstance(h, dict)]


def _normalize_geo(geo: Any) -> dict[str, object]:
    """Coerce a hostile ``geolocation`` value into a dict.

    Non-dict values normalize to an empty dict so the formatters never
    call ``.get`` on a non-dict (which would raise ``AttributeError``).
    """
    if not isinstance(geo, dict):
        return {}
    return geo


def format_geo_report_markdown(data: dict[str, object]) -> str:
    """Format geolocation results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan IP Geolocation Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    if data.get("ip"):
        lines.append(f"- **Resolved IP:** {data['ip']}")
    lines.append(f"- **Timeout:** {data.get('timeout', '')}s")
    lines.append(f"- **Cache Enabled:** {'Yes' if data.get('use_cache') else 'No'}")
    lines.append(f"- **Offline Fallback:** {'Yes' if data.get('offline_fallback') else 'No'}")
    if data.get("recursive"):
        lines.append(
            f"- **Recursive Hop Geolocation:** Yes (max depth: {data.get('max_depth', 30)})"
        )
    lines.append("")

    geo = _normalize_geo(data.get("geolocation"))
    if geo:
        lines.append("## Geolocation Data")
        if geo.get("status") == "success":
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
                value = geo.get(key)
                if value is not None and value != "":
                    lines.append(f"- **{label}:** {value}")
            if geo.get("cached"):
                lines.append("- **Cached:** Yes")
            if geo.get("offline_fallback"):
                lines.append("- **Offline Fallback:** Yes")
        else:
            lines.append(f"- **Status:** {geo.get('status', 'fail')}")
            if geo.get("error"):
                lines.append(f"- **Error:** {geo['error']}")
    else:
        lines.append("*No geolocation data available.*")
    lines.append("")

    hops = _normalize_hops(data.get("hops"))
    if data.get("recursive") and hops:
        lines.append("## Hop Geolocation")
        lines.append("| Hop | IP | Host | Response | RTT Avg (ms) | Country | City | ISP |")
        lines.append("|-----|----|------|----------|--------------|---------|------|-----|")
        for hop in hops:
            hop_geo_raw = hop.get("geolocation")
            hop_geo = hop_geo_raw if isinstance(hop_geo_raw, dict) else {}
            country = hop_geo.get("country", "")
            city = hop_geo.get("city", "")
            isp = hop_geo.get("isp", "")
            lines.append(
                f"| {_markdown_escape(hop.get('hop'))} | "
                f"{_markdown_escape(hop.get('ip'))} | "
                f"{_markdown_escape(hop.get('host'))} | "
                f"{_markdown_escape(hop.get('response_type'))} | "
                f"{_markdown_escape(hop.get('rtt_avg_ms'))} | "
                f"{_markdown_escape(country)} | "
                f"{_markdown_escape(city)} | "
                f"{_markdown_escape(isp)} |"
            )
        lines.append("")

    notes = data.get("notes") or []
    if not isinstance(notes, (list, tuple)):
        notes = []
    notes = cast(list[object], notes)
    if notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {cast(str, note)}")
        lines.append("")

    return "\n".join(lines)


def _geo_csv_header() -> list[str]:
    """Return the CSV header row for geo output.

    The first 13 columns carry the primary target / hop geolocation fields
    (matching the Markdown formatter's geolocation fields). The trailing four
    columns surface hop transport metadata (hop number, host, response type,
    RTT) that the Markdown formatter's hop table renders; they are left empty
    on the primary target row and only populated on hop rows.
    """
    return [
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


def _geo_csv_row(
    target: str, ip: object, geo: dict[str, object], hop: dict[str, object] | None = None
) -> list[str]:
    """Build a single CSV row for a geolocation result (primary target or hop).

    When ``hop`` is provided the trailing hop transport columns
    (hop/host/response_type/rtt_avg_ms) are populated from it; otherwise they
    are left empty (primary target row).
    """
    row = [
        target,
        ip or geo.get("query") or "",
        geo.get("country", ""),
        geo.get("region") or geo.get("regionName") or "",
        geo.get("city", ""),
        geo.get("lat", ""),
        geo.get("lon", ""),
        geo.get("isp", ""),
        geo.get("org", ""),
        geo.get("as", ""),
        geo.get("reverse", ""),
        "true" if geo.get("cached") else "false",
        "true" if geo.get("offline_fallback") else "false",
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
    return cast(list[str], row)


def format_geo_report_csv(data: dict[str, object]) -> str:
    """Format geolocation results as CSV.

    Emits a header row followed by one row for the primary target's
    geolocation result and, when recursive hop geolocation data is present,
    one row per hop so that no hop result is silently dropped (mirroring the
    Markdown formatter's hop section). The header appends hop transport
    metadata columns (hop/host/response_type/rtt_avg_ms) that the Markdown
    formatter's hop table surfaces; the primary row leaves these empty while
    hop rows populate them. Non-recursive runs emit a single data row,
    preserving prior behavior.
    """
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(_geo_csv_header())
    target = cast(str, data.get("target", ""))
    geo = _normalize_geo(data.get("geolocation"))
    writer.writerow(_geo_csv_row(target, data.get("ip"), geo))
    for hop in _normalize_hops(data.get("hops")):
        hop_geo_raw = hop.get("geolocation")
        hop_geo = hop_geo_raw if isinstance(hop_geo_raw, dict) else {}
        writer.writerow(_geo_csv_row(target, hop.get("ip"), hop_geo, hop))
    return output.getvalue().rstrip("\r\n")
