"""DNS record enumeration module for ethscan."""
from __future__ import annotations

from ethscan.fileio import csv_writer
import io
import socket
from concurrent.futures import ThreadPoolExecutor

from ethscan.target import normalize_host

try:
    try:
        import dns.enum
        import dns.message
    except Exception:  # noqa: BLE001, S110
        pass
    import dns.exception
    import dns.resolver
    DNS_AVAILABLE = True
except Exception:  # noqa: BLE001
    DNS_AVAILABLE = False


DEFAULT_DNS_TYPES = ["A", "AAAA"]
DEFAULT_TIMEOUT = 2.0
MAX_WORKERS = 512


def _normalize_domain(target: str) -> str:
    """Extract a bare domain from a target that may be a URL or host.

    Args:
        target: Bare domain (e.g. example.com) or URL (e.g. https://example.com/path).

    Returns:
        Lowercased domain without scheme or path.
    """
    # A DNS name must not carry a scheme, path or port: ``example.com:8080``
    # is not a name any resolver accepts, so a URL target would otherwise make
    # every query fail. ``normalize_host`` also strips IPv6 brackets, keeping
    # IPv6 literals bare so they are recognized as IP addresses.
    return normalize_host(target)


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

    Args:
        domain: Domain name to resolve.
        timeout: Resolution timeout in seconds.
        server: Optional custom DNS resolver IP address.

    Returns:
        List of IPv4 addresses.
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
            ips = [str(r[4][0]) for r in results]
            return sorted(set(ips))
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

    Args:
        domain: Domain name to resolve.
        timeout: Resolution timeout in seconds.
        server: Optional custom DNS resolver IP address.

    Returns:
        List of IPv6 addresses.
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
            ips = [str(r[4][0]) for r in results]
            return sorted(set(ips))
        finally:
            socket.setdefaulttimeout(previous)
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def resolve_with_dnspython(
    domain: str, record_type: str, timeout: float = DEFAULT_TIMEOUT
) -> list[str]:
    """Resolve DNS records using dnspython if available.

    Args:
        domain: Domain name to resolve.
        record_type: DNS record type (e.g., MX, NS, TXT, CNAME, SOA).
        timeout: Resolution timeout in seconds.

    Returns:
        List of record values as strings.
    """
    if not DNS_AVAILABLE:
        return []

    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = timeout
        resolver.lifetime = timeout

        answers = resolver.resolve(domain, record_type)
        return sorted({str(rdata) for rdata in answers})
    except Exception:  # noqa: BLE001 - resolver can raise any type
        return []


def run_dns(
    target: str,
    record_types: list[str] | None = None,
    server: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    workers: int = 1,
) -> dict[str, object]:
    """Enumerate DNS records for a target domain.

    Args:
        target: Bare domain or URL (e.g. example.com or https://example.com).
        record_types: List of DNS record types to query (A, AAAA, MX, NS, TXT, CNAME, SOA).
                      If None, uses DEFAULT_DNS_TYPES (A, AAAA).
        server: Custom DNS resolver IP address (only used with dnspython).
        timeout: Resolution timeout in seconds.
        workers: Number of concurrent workers (default: 1).

    Returns:
        Structured results with target, domain, and records per type.
    """
    domain = _normalize_domain(target)
    types = record_types if record_types is not None else DEFAULT_DNS_TYPES

    all_supported = {"A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"}

    # Filter to only supported types, preserving input order. Non-string entries
    # are ignored so a hostile record_types argument cannot crash enumeration
    # (invalid string types such as "INVALID" are already ignored here). A
    # non-iterable record_types (e.g. an int) yields no valid types.
    valid_types = [
        rtype.upper()
        for rtype in (types if isinstance(types, (list, tuple)) else [])
        if isinstance(rtype, str) and rtype.upper() in all_supported
    ]

    def resolve_type(rtype: str) -> tuple[str, list[str]]:
        """Resolve a single record type, returning (rtype, results_list)."""
        try:
            if rtype == "A":
                return rtype, (
                    resolve_a_records(domain, timeout, server)
                    if server
                    else resolve_a_records(domain, timeout)
                )
            elif rtype == "AAAA":
                return rtype, (
                    resolve_aaaa_records(domain, timeout, server)
                    if server
                    else resolve_aaaa_records(domain, timeout)
                )
            if server:
                if DNS_AVAILABLE:
                    try:
                        resolver = dns.resolver.Resolver()
                        resolver.timeout = timeout
                        resolver.lifetime = timeout
                        resolver.nameservers = [server]
                        answers = resolver.resolve(domain, rtype)
                        return rtype, sorted({str(rdata) for rdata in answers})
                    except Exception:  # noqa: BLE001 - resolver can raise any type
                        return rtype, []
                return rtype, []
            return rtype, resolve_with_dnspython(domain, rtype, timeout)
        except Exception:  # noqa: BLE001 - resolver can raise any type
            return rtype, []

    results: dict[str, list[str]] = {}

    try:
        workers = int(workers)
    except (TypeError, ValueError, OverflowError):
        workers = 1
    workers = max(1, min(MAX_WORKERS, workers))
    if workers <= 1:
        for rtype in valid_types:
            rtype_key, values = resolve_type(rtype)
            results[rtype_key] = values
    else:
        try:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                # Submit all jobs and keep futures in the same order as valid_types
                futures = [executor.submit(resolve_type, rtype) for rtype in valid_types]
                # Collect results in the order of valid_types to preserve insertion order
                for i, rtype in enumerate(valid_types):
                    try:
                        rtype_key, values = futures[i].result()
                        results[rtype_key] = values
                    except Exception:  # noqa: BLE001 - resolver can raise any type
                        results[rtype.upper()] = []
        except Exception:  # noqa: BLE001 - resolver can raise any type
            for rtype in valid_types:
                results[rtype.upper()] = []

    return {
        "target": target,
        "domain": domain,
        "record_types_queried": types,
        "records": results,
        "dnspython_available": DNS_AVAILABLE,
    }


def format_dns_report_json(data: dict[str, object]) -> str:
    """Format DNS results as JSON."""
    import json

    return json.dumps(data, indent=2, default=str)


def format_dns_report_markdown(data: dict[str, object]) -> str:
    """Format DNS results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    records = data.get("records")
    if not isinstance(records, dict):
        records = {}
    lines = ["# ethscan DNS Record Enumeration Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Domain:** {data.get('domain', '')}")
    record_types_queried = data.get("record_types_queried", [])
    if isinstance(record_types_queried, (list, tuple, set)):
        lines.append(f"- **Record Types Queried:** {', '.join(str(r) for r in record_types_queried)}")
    else:
        lines.append(f"- **Record Types Queried:** {record_types_queried}")
    dnspython_available = data.get("dnspython_available", False)
    lines.append(f"- **dnspython Available:** {'Yes' if dnspython_available else 'No (stdlib only)'}")
    lines.append("")

    for rtype, values in records.items():
        lines.append(f"## {rtype} Records")
        # Normalize values to an iterable list; non-list/tuple values become a single-element list
        if not isinstance(values, (list, tuple, set)):
            if values is not None:
                values = [values]
            else:
                values = []
        if values:
            for value in values:
                lines.append(f"- {value}")
        else:
            lines.append("*No records found*")
        lines.append("")

    return "\n".join(lines)


def format_dns_report_csv(data: dict[str, object]) -> str:
    """Format DNS results as CSV.

    Emits a header row (``target,domain,record_type,record_value``) followed
    by one row per resolved record value, using stdlib ``csv.writer`` for
    proper quoting/escaping of values containing commas or double-quotes.
    """
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(["target", "domain", "record_type", "record_value"])

    records_obj = data.get("records", {}) or {}
    records: dict[str, object] = records_obj if isinstance(records_obj, dict) else {}
    for rtype, values in records.items():
        record_type = str(rtype)
        if isinstance(values, (list, tuple, set)):
            for value in values:
                writer.writerow([data.get("target", ""), data.get("domain", ""), record_type, str(value)])
        elif values is not None:
            writer.writerow([data.get("target", ""), data.get("domain", ""), record_type, str(values)])

    return output.getvalue().rstrip("\r\n")