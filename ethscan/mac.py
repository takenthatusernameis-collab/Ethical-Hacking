"""MAC address vendor lookup module for ethscan.

Resolves a MAC address to its vendor via OUI lookup using a public OUI
database API (api.macvendors.com) with filesystem caching and offline
fallback. Stdlib only.

A target that is a bare IP address, or a hostname that resolves to an IP
address (``socket.gethostbyname`` returns an IPv4 address, never a MAC),
is reported as unusable instead of being sent to the vendor API as a
made-up MAC, which would report a vendor for the IP's first 24 bits.
"""
from __future__ import annotations

import io
import json
import math
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ethscan.fileio import load_json, csv_writer, _sanitize_nonfinite
from ethscan.target import TargetSpecError, parse_url, strip_userinfo_bracketed

DEFAULT_API_URL = "https://api.macvendors.com/"
DEFAULT_TIMEOUT = 5.0
CACHE_DIR = Path.home() / ".cache" / "ethscan"
CACHE_FILE = CACHE_DIR / "mac_cache.json"
CACHE_TTL = 86400  # 24 hours

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _normalize_target(target: str) -> str:
    """Extract a bare MAC address from a target that may be a URL or MAC string."""
    normalized = (target or "").strip().lower()
    if "://" in normalized:
        parsed = parse_url(normalized)
        host = parsed.hostname or ""
        if not _is_mac_address(host):
            # The authority may be a colon-separated MAC, possibly with a
            # trailing ``:port`` (``urllib.parse`` keeps the port in the
            # netloc), e.g. ``https://00:1A:2B:3C:4D:5E:8080/``. The netloc
            # with the port stripped is a valid MAC exactly when the authority
            # is a MAC with an appended port; ``parsed.hostname`` is always a
            # MAC when the netloc itself is one, so the port-stripped form is
            # the only candidate that can differ from the hostname. The
            # authority may also carry userinfo, which ``parsed.hostname``
            # drops but which stays in ``parsed.netloc``; strip it so the
            # candidate is the host (not ``user:pass@host``), otherwise a MAC
            # authority with credentials is truncated to its first octet.
            authority = parsed.netloc
            if "@" in authority:
                authority = authority.rpartition("@")[2]
            candidate = _strip_mac_port(authority)
            if _is_mac_address(candidate):
                host = candidate
        normalized = host
    # A MAC may carry a trailing ``:port`` (e.g. from a URL authority or a
    # bare ``MAC:port`` target); drop the port so the MAC itself is preserved
    # instead of being truncated to its first octet.
    normalized = _strip_mac_port(normalized.strip())
    # mac's documented target form carries no port, so a bare ``host:suffix``
    # (exactly one colon: neither a colon-separated MAC nor an IPv6 literal)
    # that is not itself a MAC is stripped to the host part, matching
    # ``normalize_host``'s single-colon-suffix handling. A valid target port is
    # ignored the same way; only colon-separated MACs and ``MAC:port`` are
    # preserved whole.
    if normalized.count(":") == 1 and not _is_mac_address(normalized):
        head, _, _ = normalized.rpartition(":")
        if not head:
            # ``:port`` has no host part, so there is nothing to resolve;
            # raise instead of leaving the port-only string as a fake host.
            raise TargetSpecError(f"Could not parse host from target {target!r}")
        normalized = head
    if not normalized:
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    return normalized


def _resolve_host(host: str) -> str | None:
    """Resolve a hostname to an IPv4 address, returning None on failure."""
    try:
        import socket

        return socket.gethostbyname(host)
    # A host that is not a valid host name ("....") raises a UnicodeError,
    # which is a ValueError, when the resolver encodes it. A resolver that
    # fails with any other error type is a failed lookup as well.
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return None


def _load_cache() -> dict[str, dict[str, Any]]:
    """Load the MAC cache from disk.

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
    """Save the MAC cache to disk."""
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


def _normalize_mac_for_api(mac: str) -> str:
    """Return ``mac`` with all separators stripped and lowercased.

    The public OUI API at ``api.macvendors.com`` expects a bare hex MAC
    address (e.g. ``001a2b3c4d5e``) appended to the base URL. A MAC that still
    carries colons, dashes, or dots is rejected with a 4xx error, so a lookup
    that succeeds for ``001A2B3C4D5E`` fails for ``00:1A:2B:3C:4D:5E`` even
    though both denote the same address. This helper produces the bare form
    that the API accepts.
    """
    return mac.replace(":", "").replace("-", "").replace(".", "").lower()


def _fetch_mac_data(
    mac: str, timeout: float = DEFAULT_TIMEOUT, api_url: str | None = None
) -> dict[str, Any] | None:
    """Fetch MAC vendor data from the public OUI API."""
    base = (api_url or DEFAULT_API_URL).rstrip("/") + "/"
    url = f"{base}{_normalize_mac_for_api(mac)}"
    try:
        url = strip_userinfo_bracketed(url)
        req = urllib.request.Request(url, headers={"User-Agent": "ethscan/0.1"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
        return {"mac": mac, "vendor": raw, "timestamp": time.time()}
    except Exception:  # noqa: BLE001 - urlopen can raise any failure; swallow to None
        return None


def _get_cached_or_fetch(
    mac: str,
    timeout: float,
    use_cache: bool,
    offline_fallback: bool,
    api_url: str | None,
) -> dict[str, Any]:
    """Get MAC vendor data from cache or fetch from API."""
    cache = _load_cache() if use_cache else {}

    if use_cache and mac in cache and _is_cache_valid(cache[mac]):
        result = dict(cache[mac])
        result["cached"] = True
        return result

    data = _fetch_mac_data(mac, timeout, api_url)

    if data is None:
        if offline_fallback and use_cache and mac in cache:
            result = dict(cache[mac])
            result["cached"] = True
            result["offline_fallback"] = True
            return result
        return {
            "mac": mac,
            "vendor": None,
            "error": "Failed to fetch MAC vendor data",
            "cached": False,
        }

    if use_cache:
        cache[mac] = data
        _save_cache(cache)

    data["cached"] = False
    return data


def _extract_oui(mac: str) -> str:
    """Extract the first 6 hex characters (24-bit OUI, first 3 octets) from a MAC address."""
    cleaned = mac.replace(":", "").replace("-", "").replace(".", "").lower()
    return cleaned[:6]


def run_mac(
    target: str,
    timeout: float = DEFAULT_TIMEOUT,
    use_cache: bool = True,
    offline_fallback: bool = True,
    api_url: str | None = None,
) -> dict[str, Any]:
    """Look up the vendor for a MAC address (target).

    Args:
        target: MAC address, hostname, or URL (e.g., "00:1A:2B:3C:4D:5E", "00-1A:2B:3C:4D:5E").
        timeout: API request timeout in seconds.
        use_cache: Whether to use local filesystem cache.
        offline_fallback: Whether to use stale cache when API is unavailable.
        api_url: Optional custom OUI API base URL (api.macvendors.com compatible).

    Returns:
        Structured results dict with MAC vendor data and metadata.
    """
    global DEFAULT_API_URL
    original_api = DEFAULT_API_URL
    if api_url:
        DEFAULT_API_URL = api_url

    try:
        mac = _normalize_target(target)

        # If the target looks like a hostname or URL, try resolving to a MAC first
        # (only if it is not already a MAC address).
        notes: list[str] = []
        if not _is_mac_address(mac):
            # A bare IP address is not a MAC address and carries no OUI: it is
            # not a host whose MAC can be resolved, so it is reported the same
            # way as an unresolvable host instead of being sent to the vendor
            # API as a made-up MAC.
            if _is_ip_address(mac):
                notes.append(f"Target {mac!r} is an IP address, not a MAC address")
                return {
                    "target": target,
                    "mac": None,
                    "oui": None,
                    "timeout": timeout,
                    "use_cache": use_cache,
                    "offline_fallback": offline_fallback,
                    "mac_data": None,
                    "notes": notes,
                }
            resolved_mac = _resolve_host(mac)
            if resolved_mac is not None:
                # ``_resolve_host`` uses ``socket.gethostbyname``, which returns an
                # IPv4 address, never a MAC address. A hostname therefore resolves
                # to an IP, and that IP must not be sent to the vendor API as a
                # made-up MAC: it would report a vendor for the IP's first 24
                # bits. Such a target is reported the same way as an unresolvable
                # host instead.
                if _is_ip_address(resolved_mac):
                    notes.append(
                        f"Resolved host {mac!r} to {resolved_mac}, which is an IP "
                        f"address, not a MAC address"
                    )
                    return {
                        "target": target,
                        "mac": None,
                        "oui": None,
                        "timeout": timeout,
                        "use_cache": use_cache,
                        "offline_fallback": offline_fallback,
                        "mac_data": None,
                        "notes": notes,
                    }
                notes.append(f"Resolved host {mac!r} to {resolved_mac}")
                mac = resolved_mac
            else:
                notes.append(f"Could not resolve host {mac!r} to a MAC address")
                return {
                    "target": target,
                    "mac": None,
                    "oui": None,
                    "timeout": timeout,
                    "use_cache": use_cache,
                    "offline_fallback": offline_fallback,
                    "mac_data": None,
                    "notes": notes,
                }

        mac_data = _get_cached_or_fetch(mac, timeout, use_cache, offline_fallback, api_url)

        if mac_data.get("cached"):
            notes.append("Result served from cache")
        if mac_data.get("offline_fallback"):
            notes.append("API unavailable; used stale cached data (offline fallback)")

        result = {
            "target": target,
            "mac": mac,
            "oui": _extract_oui(mac),
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": mac_data,
            "notes": notes,
        }
        return result
    finally:
        DEFAULT_API_URL = original_api


def _is_mac_address(value: str) -> bool:
    """Return True if the value looks like a MAC address.

    A MAC address is exactly twelve hexadecimal digits once the ``:``, ``-``
    and ``.`` separators are removed. The check is deliberately strict: only
    ASCII hex digits are accepted, so a string that ``int(value, 16)`` would
    tolerate but that is not a MAC address (an embedded ``_`` separator, a
    leading ``+``/``-`` sign, surrounding whitespace, or non-ASCII digits) is
    rejected rather than being sent to the vendor API as a made-up MAC.
    """
    cleaned = value.replace(":", "").replace("-", "").replace(".", "")
    if len(cleaned) != 12:
        return False
    return set(cleaned) <= _HEX_DIGITS


def _strip_mac_port(value: str) -> str:
    """Strip a trailing ``:port`` from a MAC address string.

    A MAC address has six groups, while a ``host:port`` authority has exactly
    one colon. When the value is a MAC with an appended port (e.g.
    ``00:1A:2B:3C:4D:5E:8080``), drop the last group so the MAC itself is
    preserved. Values that are not MACs are returned unchanged, so bare hosts,
    IPs, and bracketed IPv6 URLs keep their form.
    """
    if not value:
        return value
    # ``urllib.parse`` preserves the original case of the netloc, so the MAC
    # check below normalizes separators itself.
    head, sep, tail = value.rpartition(":")
    if sep and _is_mac_address(head):
        return head
    return value


def _is_ip_address(value: str) -> bool:
    """Return True if the value is a bare IPv4 or IPv6 address.

    An IP address is not a MAC address and carries no OUI, so it must not be
    treated as a host whose MAC can be resolved: ``run_mac`` reports it the same
    way as an unresolvable host instead of fabricating an OUI from its octets
    and sending it to the vendor API.
    """
    import ipaddress

    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def format_mac_report_json(data: dict[str, Any]) -> str:
    """Format MAC vendor results as JSON."""
    if not isinstance(data, dict):
        return "{}"
    return json.dumps(_sanitize_nonfinite(data), indent=2, default=str)


def format_mac_report_markdown(data: dict[str, Any]) -> str:
    """Format MAC vendor results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan MAC Vendor Lookup Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    if data.get("mac"):
        lines.append(f"- **MAC Address:** {data.get('mac')}")
    if data.get("oui"):
        lines.append(f"- **OUI:** {data.get('oui')}")
    lines.append(f"- **Timeout:** {data.get('timeout', '')}s")
    lines.append(f"- **Cache Enabled:** {'Yes' if data.get('use_cache') else 'No'}")
    lines.append(f"- **Offline Fallback:** {'Yes' if data.get('offline_fallback') else 'No'}")
    lines.append("")

    mac_data = data.get("mac_data")
    if isinstance(mac_data, dict):
        lines.append("## MAC Vendor Data")
        if mac_data.get("error"):
            lines.append(f"- **Error:** {mac_data.get('error')}")
        else:
            vendor = mac_data.get("vendor")
            if vendor:
                lines.append(f"- **Vendor:** {vendor}")
            if mac_data.get("cached"):
                lines.append("- **Cached:** Yes")
            if mac_data.get("offline_fallback"):
                lines.append("- **Offline Fallback:** Yes")
        lines.append("")
    else:
        lines.append("*No MAC vendor data available.*")
        lines.append("")

    notes = data.get("notes") or []
    if isinstance(notes, list) and notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)


def format_mac_report_csv(data: dict[str, Any]) -> str:
    """Format MAC vendor results as CSV."""
    if not isinstance(data, dict):
            data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "mac",
        "oui",
        "vendor",
        "cached",
        "offline_fallback",
        "error",
    ])
    mac_data = data.get("mac_data") or {}
    if not isinstance(mac_data, dict):
        mac_data = {}
    writer.writerow([
        data.get("target", ""),
        data.get("mac") or "",
        data.get("oui") or "",
        mac_data.get("vendor") or "",
        "true" if mac_data.get("cached") else "false",
        "true" if mac_data.get("offline_fallback") else "false",
        mac_data.get("error") or "",
    ])
    return output.getvalue().rstrip("\r\n")