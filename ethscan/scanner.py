from __future__ import annotations

from ethscan.fileio import csv_writer
import io
import json
import socket
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from ethscan.target import format_host_header


MAX_WORKERS = 512

def scan_port(host: str, port: int, timeout: float = 1.0) -> tuple[int, bool]:
    """Scan a single TCP port on the target host.

    Args:
        host: Target hostname or IP address.
        port: Port number to scan.
        timeout: Connection timeout in seconds.

    Returns:
        Tuple of (port, is_open).
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return port, True
    # A host that is not a valid host name ("....") raises a UnicodeError,
    # which is a ValueError, when the resolver encodes it. A transport
    # failure of an unnamed type must not escape the scanner.
    except Exception:  # noqa: BLE001 - transport can raise any type
        return port, False


def scan_udp_port(host: str, port: int, timeout: float = 1.0) -> tuple[int, bool]:
    """Scan a single UDP port on the target host.

    UDP scanning is inherently less reliable than TCP: a lack of response
    typically means "open|filtered" (the port may be open but the service
    doesn't respond to empty probes), while an ICMP Port Unreachable
    response indicates the port is closed. This function returns True when
    a response is received (open or open|filtered), and False when an
    ICMP error indicates the port is closed.

    The endpoint is resolved with :func:`socket.getaddrinfo` so that both
    IPv4 and IPv6 targets are probed with a socket of the matching address
    family; the first returned address is used.

    Args:
        host: Target hostname or IP address.
        port: Port number to scan.
        timeout: Response timeout in seconds.

    Returns:
        Tuple of (port, is_open_or_filtered).
    """
    try:
        infos = socket.getaddrinfo(
            host,
            port,
            type=socket.SOCK_DGRAM,
            proto=socket.IPPROTO_UDP,
        )
        family, socktype, proto, _canonname, sockaddr = infos[0]
        with socket.socket(family, socktype, proto) as sock:
            sock.settimeout(timeout)
            sock.sendto(b"", sockaddr)
            try:
                sock.recvfrom(1024)
                return port, True
            except socket.timeout:
                return port, True
    except Exception:  # noqa: BLE001 - transport can raise any type
        return port, False


def scan_ports(
    host: str,
    ports: list[int],
    timeout: float = 1.0,
    max_workers: int = 100,
) -> list[tuple[int, bool]]:
    """Scan multiple TCP ports on the target host concurrently.

    Args:
        host: Target hostname or IP address.
        ports: List of port numbers to scan.
        timeout: Connection timeout in seconds.
        max_workers: Maximum number of concurrent threads.

    Returns:
        List of (port, is_open) tuples.
    """
    results = []
    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError, OverflowError):
        max_workers = 100
    max_workers = max(1, min(MAX_WORKERS, max_workers))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_port = {
            executor.submit(scan_port, host, port, timeout): port for port in ports
        }
        for future in as_completed(future_to_port):
            results.append(future.result())
    return sorted(results, key=lambda x: x[0])


def scan_udp_ports(
    host: str,
    ports: list[int],
    timeout: float = 1.0,
    max_workers: int = 100,
) -> list[tuple[int, bool]]:
    """Scan multiple UDP ports on the target host concurrently.

    Args:
        host: Target hostname or IP address.
        ports: List of port numbers to scan.
        timeout: Response timeout in seconds.
        max_workers: Maximum number of concurrent threads.

    Returns:
        List of (port, is_open_or_filtered) tuples.
    """
    results = []
    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError, OverflowError):
        max_workers = 100
    max_workers = max(1, min(MAX_WORKERS, max_workers))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_port = {
            executor.submit(scan_udp_port, host, port, timeout): port for port in ports
        }
        for future in as_completed(future_to_port):
            results.append(future.result())
    return sorted(results, key=lambda x: x[0])


def grab_banner(host: str, port: int, timeout: float) -> str | None:
    """Attempt to grab a banner from an open port.

    Args:
        host: Target hostname or IP address.
        port: Port number to connect to.
        timeout: Connection timeout in seconds.

    Returns:
        Banner string if successful, None otherwise.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            try:
                data = sock.recv(1024)
                if data:
                    return data.decode("utf-8", errors="ignore").strip()
            except Exception:  # noqa: BLE001, S110 - transport can raise any type
                pass

            # For HTTP/HTTPS ports, send a HEAD request to elicit a response
            if port in (80, 443, 8080, 8443, 8888):
                try:
                    request = f"HEAD / HTTP/1.0\r\nHost: {format_host_header(host)}\r\n\r\n"
                    sock.sendall(request.encode())
                    data = sock.recv(1024)
                    if data:
                        return data.decode("utf-8", errors="ignore").strip()
                except Exception:  # noqa: BLE001, S110 - transport can raise any type
                    pass
    except Exception:  # noqa: BLE001, S110 - transport can raise any type
        pass
    return None


def scan_ports_with_service(
    host: str,
    ports: list[int],
    timeout: float = 1.0,
    max_workers: int = 100,
    service_detect: bool = False,
) -> list[tuple[int, bool, str | None]]:
    """Scan multiple ports on the target host concurrently, optionally with service detection.

    Args:
        host: Target hostname or IP address.
        ports: List of port numbers to scan.
        timeout: Connection timeout in seconds.
        max_workers: Maximum number of concurrent threads.
        service_detect: If True, attempt to grab banners for open ports.

    Returns:
        List of (port, is_open, banner) tuples. banner is None if service_detect is False
        or if banner grabbing failed.
    """
    results = []
    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError, OverflowError):
        max_workers = 100
    max_workers = max(1, min(MAX_WORKERS, max_workers))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_port = {
            executor.submit(scan_port, host, port, timeout): port for port in ports
        }
        for future in as_completed(future_to_port):
            port, is_open = future.result()
            banner = None
            if service_detect and is_open:
                banner = grab_banner(host, port, timeout)
            results.append((port, is_open, banner))
    return sorted(results, key=lambda x: x[0])


MAX_PORT = 65535


class PortSpecError(ValueError):
    """Raised when a port specification cannot be parsed.

    Subclasses :class:`ValueError` so that existing ``except ValueError``
    handlers keep working, while letting the CLI layer distinguish an
    invalid port specification from unrelated value errors and turn it into
    a usage error.
    """


def parse_port_range(port_spec: str) -> list[int]:
    """Parse a port specification string into a list of ports.

    Supports formats like:
    - "80" -> [80]
    - "80,443,8080" -> [80, 443, 8080]
    - "1-100" -> [1, 2, ..., 100]
    - "80,100-200,443" -> [80, 100, 101, ..., 200, 443]

    Args:
        port_spec: Port specification string.

    Returns:
        Sorted list of unique port numbers.

    Raises:
        PortSpecError: If a port is out of range (0-{max}), a range is inverted
            (start > end), or a token is non-numeric.
    """
    ports_set: set[int] = set()
    for part in port_spec.split(","):
        part = part.strip()
        if not part:
            raise PortSpecError(f"Empty port token in specification: {port_spec!r}")
        if "-" in part:
            start_str, end_str = part.split("-", 1)
            start_str = start_str.strip()
            end_str = end_str.strip()
            if not start_str or not end_str:
                raise PortSpecError(
                    f"Invalid range {part!r}: missing start or end"
                )
            try:
                start = int(start_str)
                end = int(end_str)
            except ValueError as err:
                raise PortSpecError(
                    f"Invalid port number in range {part!r}"
                ) from err
            if start > end:
                raise PortSpecError(
                    f"Invalid range {part!r}: start ({start}) > end ({end})"
                )
            if not (0 <= start <= MAX_PORT and 0 <= end <= MAX_PORT):
                raise PortSpecError(
                    f"Port out of range (0-{MAX_PORT}) in range {part!r}"
                )
            ports_set.update(range(start, end + 1))
        else:
            try:
                port = int(part)
            except ValueError as err:
                raise PortSpecError(f"Invalid port number {part!r}") from err
            if not (0 <= port <= MAX_PORT):
                raise PortSpecError(f"Port {port} out of range (0-{MAX_PORT})")
            ports_set.add(port)
    return sorted(ports_set)


def resolve_port_list(ports: str, profile: str | None = None) -> list[int]:
    """Resolve a port specification into a list of ports.

    Supports the ``common`` and ``all`` keywords (case-insensitive) as well as
    comma-separated lists and ranges via :func:`parse_port_range`. When a
    profile is supplied, ``common`` resolves to that profile's port set and
    ``all`` resolves to every port 1-65535; without a profile, ``common``
    resolves to the common ports and ``all`` to every port.

    Args:
        ports: Port specification ('common', 'all', or comma-separated list/ranges).
        profile: Optional scan profile ('fast', 'normal', 'full').

    Returns:
        Sorted list of unique port numbers.

    Raises:
        PortSpecError: If the specification is invalid.
    """
    ports_spec = ports.lower()
    if profile:
        if ports_spec == "common":
            return get_profile_ports(profile)
        if ports_spec == "all":
            return get_all_ports()
    if ports_spec == "common":
        return get_common_ports()
    if ports_spec == "all":
        return get_all_ports()
    return parse_port_range(ports)


COMMON_PORTS = [
    20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
    993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
]


FAST_PORTS = [
    21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995,
    3306, 3389, 5432, 8080, 8443,
]


FULL_PORTS = sorted(set(list(range(1, 1025)) + COMMON_PORTS))


PROFILE_DEFAULTS: dict[str, dict[str, Any]] = {
    "fast": {"ports": FAST_PORTS, "timeout": 0.5, "workers": 200},
    "normal": {"ports": COMMON_PORTS, "timeout": 1.0, "workers": 100},
    "full": {"ports": FULL_PORTS, "timeout": 2.0, "workers": 50},
}


def get_common_ports() -> list[int]:
    """Return list of common ports to scan."""
    return list(COMMON_PORTS)


def get_all_ports() -> list[int]:
    """Return the full list of TCP ports (1-65535) to scan."""
    return list(range(1, 65536))


def get_profile_ports(profile: str) -> list[int]:
    """Return list of ports for the given profile.

    Args:
        profile: Profile name ('fast', 'normal', 'full').

    Returns:
        Sorted list of unique port numbers for the profile.

    Raises:
        ValueError: If profile is not recognized.
    """
    profile_key = profile.lower()
    if profile_key not in PROFILE_DEFAULTS:
        raise ValueError(f"Unknown profile: {profile}. Valid profiles: {', '.join(sorted(PROFILE_DEFAULTS.keys()))}")
    ports_val = PROFILE_DEFAULTS[profile_key]["ports"]
    if isinstance(ports_val, list):
        return list(ports_val)
    return list(ports_val)


def get_profile_defaults(profile: str) -> dict[str, Any]:
    """Return default timeout and workers for the given profile.

    Args:
        profile: Profile name ('fast', 'normal', 'full').

    Returns:
        Dictionary with 'timeout' and 'workers' keys.

    Raises:
        ValueError: If profile is not recognized.
    """
    profile_key = profile.lower()
    if profile_key not in PROFILE_DEFAULTS:
        raise ValueError(f"Unknown profile: {profile}. Valid profiles: {', '.join(sorted(PROFILE_DEFAULTS.keys()))}")
    return {
        "timeout": PROFILE_DEFAULTS[profile_key]["timeout"],
        "workers": PROFILE_DEFAULTS[profile_key]["workers"],
    }


def format_scan_report_json(data: dict[str, object]) -> str:
    """Format scan results as JSON."""
    if not isinstance(data, dict):
        data = {}
    return json.dumps(data, indent=2, default=str)


def format_scan_report_markdown(data: dict[str, object]) -> str:
    """Format scan results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Port Scan Report", ""]
    lines.append(f"- **Target:** {data.get('target')}")
    lines.append(f"- **Host:** {data.get('host')}")
    lines.append(f"- **Ports Scanned:** {data.get('ports_scanned', 0)}")
    open_ports = data.get('open_ports') or []
    if not isinstance(open_ports, list):
        open_ports = []
    lines.append(f"- **Open Ports:** {', '.join(map(str, open_ports)) if open_ports else 'None'}")
    protocol = str(data.get('protocol', 'tcp'))
    if protocol != 'tcp':
        lines.append(f"- **Protocol:** {protocol.upper()}")
    service_detect = data.get('service_detect', False)
    if service_detect:
        lines.append("- **Service Detection:** Enabled")
    lines.append("")

    details = data.get("details") or []
    if not isinstance(details, list):
        details = []
    if details:
        lines.append("## Port Details")
        if service_detect:
            lines.append("| Port | Protocol | Status | Service / Banner |")
            lines.append("|------|----------|--------|------------------|")
        else:
            lines.append("| Port | Protocol | Status |")
            lines.append("|------|----------|--------|")
        for detail in details:
            if not isinstance(detail, dict):
                continue
            status = "Open" if detail.get("open") else "Closed"
            proto = str(detail.get("protocol", "tcp")).upper()
            if service_detect and detail.get("banner"):
                banner = str(detail.get("banner")).replace("|", "\\|")
                if len(banner) > 80:
                    banner = banner[:77] + "..."
                lines.append(f"| {detail.get('port')} | {proto} | {status} | {banner} |")
            else:
                lines.append(f"| {detail.get('port')} | {proto} | {status} |")
    else:
        lines.append("*No ports scanned.*")

    return "\n".join(lines)


def format_scan_report_csv(data: dict[str, object]) -> str:
    """Format scan results as CSV."""
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    service_detect = data.get('service_detect', False)
    if service_detect:
        writer.writerow(["port", "protocol", "open", "banner"])
    else:
        writer.writerow(["port", "protocol", "open"])
    details = data.get("details") or []
    if not isinstance(details, list):
        details = []
    for detail in details:
        if not isinstance(detail, dict):
            continue
        proto = detail.get("protocol", "tcp")
        if service_detect:
            banner = detail.get("banner", "") or ""
            writer.writerow([detail.get("port"), proto, "true" if detail.get("open") else "false", banner])
        else:
            writer.writerow([detail.get("port"), proto, "true" if detail.get("open") else "false"])
    return output.getvalue().rstrip("\r\n")