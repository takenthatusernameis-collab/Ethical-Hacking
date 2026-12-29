"""DNS forward/reverse resolution module for ethscan."""
from __future__ import annotations

from ethscan.fileio import csv_writer
import io
import ipaddress
import socket
from typing import Any, TypedDict
from collections.abc import Mapping

from ethscan.target import normalize_host

try:
    import dns.exception
    import dns.resolver
    import dns.reversename
    DNS_AVAILABLE = True
except Exception:  # noqa: BLE001
    dns = None  # type: ignore[assignment]
    DNS_AVAILABLE = False


DEFAULT_RECORD_TYPES = ["A", "AAAA", "CNAME"]
DEFAULT_TIMEOUT = 2.0


class ResolveResult(TypedDict):
    """Structured DNS resolution result returned by :func:`run_resolve`."""

    target: str
    normalized: str
    is_ip: bool
    record_types_queried: list[str]
    records: dict[str, list[str]]
    dnspython_available: bool
    server: str | None


def _normalize_target(target: str) -> str:
    """Extract a bare domain/IP from a target that may be a URL or host.

    Args:
        target: Bare domain (e.g. example.com), IP (e.g. 1.2.3.4), or URL.

    Returns:
        Lowercased domain/IP without scheme or path.
    """
    return normalize_host(target)


def _is_ip_address(value: str) -> bool:
    """Check if a string is a valid IP address (IPv4 or IPv6)."""
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    else:
        return True


def resolve_a_records(
    domain: str,
    timeout: float = DEFAULT_TIMEOUT,
    server: str | None = None,
) -> list[str]:
    """Resolve A records (IPv4 addresses) for a domain.

    When a custom ``server`` is given and dnspython is available the lookup
    is sent to that resolver; otherwise the stdlib resolver is used. Without
    dnspython the custom server cannot be honored, so the stdlib resolver is
    used (the ``server`` option requires dnspython, as documented).
    """
    if server and DNS_AVAILABLE:
        try:
            resolver = dns.resolver.Resolver()
            resolver.timeout = timeout
            resolver.lifetime = timeout
            resolver.nameservers = [server]
            answers = resolver.resolve(domain, "A")
            return sorted({str(rdata) for rdata in answers})
        except Exception:  # noqa: BLE001 - resolver can raise any type
            return []

    try:
        previous = socket.getdefaulttimeout()
        try:
            socket.setdefaulttimeout(timeout)
            results = socket.getaddrinfo(domain, None, socket.AF_INET)
            ips_list: set[str] = set()
            for r in results:
                addr = r[4][0]
                if isinstance(addr, str):
                    ips_list.add(addr)
            return sorted(ips_list)
        finally:
            socket.setdefaulttimeout(previous)
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def resolve_aaaa_records(
    domain: str,
    timeout: float = DEFAULT_TIMEOUT,
    server: str | None = None,
) -> list[str]:
    """Resolve AAAA records (IPv6 addresses) for a domain.

    When a custom ``server`` is given and dnspython is available the lookup
    is sent to that resolver; otherwise the stdlib resolver is used. Without
    dnspython the custom server cannot be honored, so the stdlib resolver is
    used (the ``server`` option requires dnspython, as documented).
    """
    if server and DNS_AVAILABLE:
        try:
            resolver = dns.resolver.Resolver()
            resolver.timeout = timeout
            resolver.lifetime = timeout
            resolver.nameservers = [server]
            answers = resolver.resolve(domain, "AAAA")
            return sorted({str(rdata) for rdata in answers})
        except Exception:  # noqa: BLE001 - resolver can raise any type
            return []

    try:
        previous = socket.getdefaulttimeout()
        try:
            socket.setdefaulttimeout(timeout)
            results = socket.getaddrinfo(domain, None, socket.AF_INET6)
            ips_list: set[str] = set()
            for r in results:
                addr = r[4][0]
                if isinstance(addr, str):
                    ips_list.add(addr)
            return sorted(ips_list)
        finally:
            socket.setdefaulttimeout(previous)
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def resolve_cname_records(
    domain: str, timeout: float = DEFAULT_TIMEOUT, server: str | None = None
) -> list[str]:
    """Resolve CNAME records using dnspython if available."""
    if not DNS_AVAILABLE:
        return []

    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = timeout
        resolver.lifetime = timeout
        if server:
            resolver.nameservers = [server]

        answers = resolver.resolve(domain, "CNAME")
        return sorted({str(rdata) for rdata in answers})
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def resolve_ptr_records(ip: str, timeout: float = DEFAULT_TIMEOUT, server: str | None = None) -> list[str]:
    """Resolve PTR records (reverse DNS) for an IP address."""
    if not DNS_AVAILABLE:
        try:
            previous = socket.getdefaulttimeout()
            try:
                socket.setdefaulttimeout(timeout)
                hostname, _, _ = socket.gethostbyaddr(ip)
                return [hostname]
            finally:
                socket.setdefaulttimeout(previous)
        except Exception:  # noqa: BLE001 - resolver can raise any type
            return []

    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = timeout
        resolver.lifetime = timeout
        if server:
            resolver.nameservers = [server]

        rev_name = dns.reversename.from_address(ip)
        answers = resolver.resolve(rev_name, "PTR")
        return sorted({str(rdata) for rdata in answers})
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def resolve_with_dnspython(
    domain: str, record_type: str, timeout: float = DEFAULT_TIMEOUT, server: str | None = None
) -> list[str]:
    """Resolve DNS records using dnspython if available."""
    if not DNS_AVAILABLE:
        return []

    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = timeout
        resolver.lifetime = timeout
        if server:
            resolver.nameservers = [server]

        answers = resolver.resolve(domain, record_type)
        return sorted({str(rdata) for rdata in answers})
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def run_resolve(
    target: str,
    record_types: list[str] | None = None,
    server: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> ResolveResult:
    """Perform forward/reverse DNS resolution for a target.

    Args:
        target: Domain name, IP address, or URL (e.g. example.com, 8.8.8.8, https://example.com).
        record_types: List of DNS record types to query (A, AAAA, CNAME, PTR).
                      If None, uses DEFAULT_RECORD_TYPES (A, AAAA, CNAME) for domains,
                      or ["PTR"] for IP addresses.
        server: Custom DNS resolver IP address (only used with dnspython).
        timeout: Resolution timeout in seconds.

    Returns:
        Structured results with target, normalized target, and records per type.
    """
    normalized = _normalize_target(target)
    is_ip = _is_ip_address(normalized)

    if record_types is None:
        if is_ip:
            types = ["PTR"]
        else:
            types = DEFAULT_RECORD_TYPES
    else:
        # A hostile record_types (a non-iterable, or a list carrying non-string
        # entries) must not crash enumeration; invalid entries are ignored,
        # mirroring ethscan.dns.run_dns.
        types = record_types if isinstance(record_types, (list, tuple)) else []

    results: dict[str, list[str]] = {}
    all_supported = {"A", "AAAA", "CNAME", "PTR"}

    for rtype in types:
        if not isinstance(rtype, str):
            continue
        rtype_upper = rtype.upper()

        if is_ip and rtype_upper != "PTR":
            continue
        if not is_ip and rtype_upper == "PTR":
            continue

        if rtype_upper == "A":
            try:
                results["A"] = (
                    resolve_a_records(normalized, timeout, server)
                    if server
                    else resolve_a_records(normalized, timeout)
                )
            except Exception:  # noqa: BLE001 - resolver can raise any type
                results["A"] = []
        elif rtype_upper == "AAAA":
            try:
                results["AAAA"] = (
                    resolve_aaaa_records(normalized, timeout, server)
                    if server
                    else resolve_aaaa_records(normalized, timeout)
                )
            except Exception:  # noqa: BLE001 - resolver can raise any type
                results["AAAA"] = []
        elif rtype_upper == "CNAME":
            try:
                results["CNAME"] = resolve_cname_records(normalized, timeout, server)
            except Exception:  # noqa: BLE001 - resolver can raise any type
                results["CNAME"] = []
        elif rtype_upper == "PTR":
            try:
                results["PTR"] = resolve_ptr_records(normalized, timeout, server)
            except Exception:  # noqa: BLE001 - resolver can raise any type
                results["PTR"] = []
        elif rtype_upper in all_supported:
            continue  # pragma: no cover - defensive  (all supported types handled above)
        else:
            if DNS_AVAILABLE:
                try:
                    values = resolve_with_dnspython(normalized, rtype_upper, timeout, server)
                    if values:
                        results[rtype_upper] = values
                except Exception:  # noqa: BLE001, S110 - resolver can raise any type
                    pass
            else:
                continue  # ignore unknown types when dnspython unavailable

    return ResolveResult(
        target=target,
        normalized=normalized,
        is_ip=is_ip,
        record_types_queried=types,
        records=results,
        dnspython_available=DNS_AVAILABLE,
        server=server,
    )


def format_resolve_report_json(data: Mapping[str, object]) -> str:
    """Format resolve results as JSON."""
    import json

    return json.dumps(data, indent=2, default=str)


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def format_resolve_report_markdown(data: Mapping[str, object]) -> str:
    """Format resolve results as Markdown."""
    data = _as_dict(data)
    records_obj = data.get("records")
    records = records_obj if isinstance(records_obj, dict) else {}
    lines = ["# ethscan DNS Forward/Reverse Resolution Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Normalized:** {data.get('normalized', '')}")
    lines.append(f"- **Type:** {'IP Address' if data.get('is_ip') else 'Domain Name'}")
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

    def _escape(value: str) -> str:
        return value.replace("|", "\\|")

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


def format_resolve_report_csv(data: Mapping[str, object]) -> str:
    """Format resolve results as CSV."""
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(["target", "normalized", "record_type", "record_value"])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    records_obj = data.get("records") or {}
    records: dict[str, object] = records_obj if isinstance(records_obj, dict) else {}
    for rtype, values in records.items():
        if isinstance(values, (list, tuple, set)):
            for value in values:
                writer.writerow([
                    data.get("target", ""),
                    data.get("normalized", ""),
                    str(rtype),
                    str(value),
                ])
        elif values is not None:
            writer.writerow([
                data.get("target", ""),
                data.get("normalized", ""),
                str(rtype),
                str(values),
            ])
    return output.getvalue().rstrip("\r\n")

def resolve(target: str, record_type: str = "A", **kwargs: Any) -> ResolveResult:
    """Compatibility wrapper around run_resolve for a single record type."""
    return run_resolve(target, record_types=[record_type], **kwargs)
