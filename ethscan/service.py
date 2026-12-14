"""Service/banner detection module for ethscan."""
from __future__ import annotations

from ethscan.fileio import csv_writer
import io
import json
import re
import socket
from concurrent.futures import ThreadPoolExecutor, as_completed
from re import Pattern

from ethscan.target import format_host_header, normalize_host

DEFAULT_PORTS = [
    21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
    993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
]

DEFAULT_TIMEOUT = 3.0
DEFAULT_WORKERS = 50
MAX_WORKERS = 512
BANNER_MAX_LENGTH = 1024


SERVICE_SIGNATURES: dict[str, list[tuple[Pattern[str], str | None]]] = {
    "ftp": [
        (re.compile(r"^220.*FTP", re.IGNORECASE), "FTP"),
        (re.compile(r"^220.*FileZilla", re.IGNORECASE), "FileZilla FTP"),
        (re.compile(r"^220.*ProFTPD", re.IGNORECASE), "ProFTPD"),
        (re.compile(r"^220.*vsftpd", re.IGNORECASE), "vsftpd"),
        (re.compile(r"^220.*Pure-FTPd", re.IGNORECASE), "Pure-FTPd"),
    ],
    "ssh": [
        (re.compile(r"^SSH-2\.0-OpenSSH", re.IGNORECASE), "OpenSSH"),
        (re.compile(r"^SSH-2\.0-.*Dropbear", re.IGNORECASE), "Dropbear SSH"),
        (re.compile(r"^SSH-2\.0-.*libssh", re.IGNORECASE), "libssh"),
    ],
    "telnet": [
        (re.compile(r"^.*login:", re.IGNORECASE), "Telnet"),
        (re.compile(r"^.*Password:", re.IGNORECASE), "Telnet"),
    ],
    "smtp": [
        (re.compile(r"^220.*ESMTP", re.IGNORECASE), "SMTP"),
        (re.compile(r"^220.*Postfix", re.IGNORECASE), "Postfix SMTP"),
        (re.compile(r"^220.*Exim", re.IGNORECASE), "Exim SMTP"),
        (re.compile(r"^220.*Sendmail", re.IGNORECASE), "Sendmail"),
    ],
    "pop3": [
        (re.compile(r"^\+OK.*POP3", re.IGNORECASE), "POP3"),
        (re.compile(r"^\+OK.*Dovecot", re.IGNORECASE), "Dovecot POP3"),
    ],
    "imap": [
        (re.compile(r"^\* OK.*IMAP", re.IGNORECASE), "IMAP"),
        (re.compile(r"^\* OK.*Dovecot", re.IGNORECASE), "Dovecot IMAP"),
    ],
    "http": [
        (re.compile(r"^HTTP/1\.[01] 200", re.IGNORECASE), "HTTP"),
        (re.compile(r"Server:[ \t]*([^\r\n]+)", re.IGNORECASE), None),
    ],
    "https": [
        (re.compile(r"^HTTP/1\.[01] 200", re.IGNORECASE), "HTTPS"),
        (re.compile(r"Server:[ \t]*([^\r\n]+)", re.IGNORECASE), None),
    ],
    "mysql": [
        (re.compile(r"^[0-9a-f]{8}.*mysql", re.IGNORECASE), "MySQL"),
        (re.compile(r"^[0-9a-f]{8}.*MariaDB", re.IGNORECASE), "MariaDB"),
    ],
    "rdp": [
        (re.compile(r"^\x03\x00\x00\x13\x0e\xd0", re.DOTALL), "RDP"),
    ],
    "vnc": [
        (re.compile(r"^RFB 003\.", re.IGNORECASE), "VNC"),
    ],
    "redis": [
        (re.compile(r"^\+PONG", re.IGNORECASE), "Redis"),
        (re.compile(r"^-ERR", re.IGNORECASE), "Redis"),
    ],
    "mongodb": [
        (re.compile(r"^It looks like you are trying to access MongoDB", re.IGNORECASE), "MongoDB"),
    ],
    "postgresql": [
        (re.compile(r"^E.*FATAL", re.IGNORECASE), "PostgreSQL"),
        (re.compile(r"^S.*FATAL", re.IGNORECASE), "PostgreSQL"),
    ],
}


COMMON_SERVICE_PORTS = {
    21: "ftp",
    22: "ssh",
    23: "telnet",
    25: "smtp",
    53: "dns",
    80: "http",
    110: "pop3",
    143: "imap",
    443: "https",
    445: "smb",
    993: "imaps",
    995: "pop3s",
    3306: "mysql",
    3389: "rdp",
    5432: "postgresql",
    5900: "vnc",
    6379: "redis",
    8080: "http",
    8443: "https",
    27017: "mongodb",
}


def _port_key(x: object) -> int:
    try:
        if isinstance(x, dict):
            val = x.get("port")
            return int(val or 0)
    except (TypeError, ValueError):
        pass
    return 0


def _parse_banner_service(banner: str | None, service_name: str | None) -> str | None:
    """Parse service name from banner using known signatures.

    Pure function: no I/O, no side effects, deterministic.

    Args:
        banner: Raw banner string from the service.
        service_name: Expected service name from port mapping (e.g., "ssh", "http").

    Returns:
        Detected service name (e.g., "OpenSSH", "nginx") or None if not identifiable.
    """
    if not banner or not service_name:
        return None

    if service_name not in SERVICE_SIGNATURES:
        return service_name.upper()

    sigs = SERVICE_SIGNATURES.get(service_name) or []
    for pattern, name in sigs:
        match = pattern.search(banner)
        if match:
            return name or (match.group(1) if match.groups() else service_name.upper())

    return service_name.upper()


def _parse_banner_version(banner: str | None, service_name: str | None) -> str | None:
    """Extract version from banner if present.

    Pure function: no I/O, no side effects, deterministic.

    Args:
        banner: Raw banner string from the service.
        service_name: Expected service name from port mapping.

    Returns:
        Version string if extractable, None otherwise.
    """
    if not banner or not service_name:
        return None

    if service_name not in SERVICE_SIGNATURES:
        return None

    sigs = SERVICE_SIGNATURES.get(service_name) or []
    for pattern, _name in sigs:
        match = pattern.search(banner)
        if match and match.groups():
            return match.group(1)

    return None


def grab_banner(host: str, port: int, timeout: float) -> tuple[int, str | None, str | None]:
    """Connect to a port and attempt to grab the banner.

    Args:
        host: Target hostname or IP address.
        port: Port number to connect to.
        timeout: Connection timeout in seconds.

    Returns:
        Tuple of (port, banner, service_name).
    """
    service_name = COMMON_SERVICE_PORTS.get(port)
    banner = None

    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            try:
                data = sock.recv(BANNER_MAX_LENGTH)
                if data:
                    banner = data.decode("utf-8", errors="ignore").strip()
            except Exception:  # noqa: BLE001, S110 - transport can raise any type
                pass

            if not banner and service_name in {"http", "https"}:
                try:
                    request = f"HEAD / HTTP/1.0\r\nHost: {format_host_header(host)}\r\n\r\n"
                    sock.sendall(request.encode())
                    data = sock.recv(BANNER_MAX_LENGTH)
                    if data:
                        banner = data.decode("utf-8", errors="ignore").strip()
                except Exception:  # noqa: BLE001, S110 - transport can raise any type
                    pass

    # A host that is not a valid host name ("....") raises a UnicodeError,
    # which is a ValueError, when the resolver encodes it.
    # Transport seams can raise any type, so catch all of them here.
    except Exception:  # noqa: BLE001, S110 - transport can raise any type
        pass

    detected_service = _parse_banner_service(banner, service_name)

    return port, banner, detected_service


def run_service(
    target: str,
    ports: list[int] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_workers: int = DEFAULT_WORKERS,
) -> dict[str, object]:
    """Run service/banner detection against a target.

    Args:
        target: Target host or IP address.
        ports: List of ports to check. If None, uses DEFAULT_PORTS.
        timeout: Connection timeout in seconds.
        max_workers: Maximum number of concurrent workers.

    Returns:
        Structured results with target, host, and service detection results.
    """
    host = normalize_host(target)

    port_list = (
        [p for p in (ports if isinstance(ports, (list, tuple)) else []) if isinstance(p, int)]
        if ports is not None
        else DEFAULT_PORTS
    )

    results: list[dict[str, object]] = []
    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError, OverflowError):
        max_workers = DEFAULT_WORKERS
    max_workers = max(1, min(MAX_WORKERS, max_workers))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_port = {
            executor.submit(grab_banner, host, port, timeout): port for port in port_list
        }
        for future in as_completed(future_to_port):
            port, banner, service = future.result()
            if banner or service:
                entry: dict[str, object] = {"port": port}
                if banner:
                    entry["banner"] = banner[:500]
                if service:
                    entry["service"] = service
                results.append(entry)

    results.sort(key=_port_key)

    return {
        "target": target,
        "host": host,
        "timeout": timeout,
        "ports_scanned": len(port_list),
        "services_found": len(results),
        "results": results,
    }


def format_service_report_json(data: dict[str, object]) -> str:
    """Format service detection results as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_service_report_markdown(data: dict[str, object]) -> str:
    """Format service detection results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Service Detection Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Ports Scanned:** {data.get('ports_scanned', '')}")
    lines.append(f"- **Services Found:** {data.get('services_found', '')}")
    lines.append("")

    results = data.get("results") or []
    if isinstance(results, (list, tuple)):
        if results:
            lines.append("## Detected Services")
            lines.append("| Port | Service | Banner |")
            lines.append("|------|---------|--------|")
            for result in results:
                if not isinstance(result, dict):
                    continue
                res = result
                port = res.get("port")
                service = res.get("service", "Unknown")
                banner = res.get("banner", "") or ""
                if banner:
                    banner_str = str(banner).replace("|", "\\|")
                    if len(banner_str) > 80:
                        banner_str = banner_str[:77] + "..."
                    banner = banner_str
                lines.append(f"| {port} | {service} | {banner} |")
        else:
            lines.append("*No services detected.*")
    else:
        lines.append("*No services detected.*")

    return "\n".join(lines)


def format_service_report_csv(data: dict[str, object]) -> str:
    """Format service detection results as CSV."""
    if not isinstance(data, dict):
        output = io.StringIO()
        writer = csv_writer(output)
        writer.writerow(["port", "service", "banner"])
        return output.getvalue().rstrip("\r\n")
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(["port", "service", "banner"])
    results = data.get("results") or []
    if isinstance(results, (list, tuple)):
        for result in results:
            if not isinstance(result, dict):
                continue
            res = result
            port = res.get("port", "")
            service = res.get("service", "")
            banner = str(res.get("banner", "") or "").replace("\n", " ").replace("\r", "")
            writer.writerow([port, service, banner])
    return output.getvalue().rstrip("\r\n")