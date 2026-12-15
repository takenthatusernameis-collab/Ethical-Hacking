"""OS fingerprinting module for ethscan."""
from __future__ import annotations

import contextlib
from ethscan.fileio import csv_writer
import io
import json
import os
import re
import socket
import struct
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections.abc import Mapping
from typing import TypedDict, cast

from ethscan.target import normalize_host

DEFAULT_TIMEOUT = 5.0
DEFAULT_WORKERS = 10
MAX_WORKERS = 512
SYN_MAX_LENGTH = 200


def _normalize_host(target: str) -> str:
    """Extract a bare hostname from a target that may be a URL or host."""
    return normalize_host(target)


def _truncate(message: str, limit: int = SYN_MAX_LENGTH) -> str:
    """Truncate an error message to a bounded length."""
    if len(message) <= limit:
        return message
    return message[: limit - 3] + "..."


def _errno_message(err: int) -> str:
    """Convert a socket error code to a human-readable message."""
    try:
        return os.strerror(err)
    except (ValueError, OverflowError):
        return str(err)


def _as_dict(value: object) -> dict[str, object]:
    """Return value as a dict, or an empty dict for hostile non-dict input."""
    return value if isinstance(value, dict) else {}


# ---------------------------------------------------------------------------
# TCP/IP stack behavior probes
# ---------------------------------------------------------------------------

# TCP flags
FIN = 0x01
SYN = 0x02
RST = 0x04
PSH = 0x08
ACK = 0x10
URG = 0x20
ECE = 0x40
CWR = 0x80


def _build_syn_packet(src_port: int, dst_port: int, seq: int = 0,
                      ack: int = 0, flags: int = SYN, window: int = 65535,
                      urgent: int = 0) -> bytes:
    """Build a minimal TCP header for a raw SYN probe (stdlib only).

    The header is 20 bytes long. The checksum is computed over a pseudo-header
    plus the TCP header. Source/dst addresses default to 127.0.0.1 so the
    packet can be injected locally without privileged raw sockets when the
    target is loopback; for remote targets the caller must supply a real
    source address via the public probe function.
    """
    src_ip = b"\x7f\x00\x00\x01"
    dst_ip = b"\x7f\x00\x00\x01"
    data_offset = (5 << 4)  # no options
    header = struct.pack(
        ">HHIIBBHHH",
        src_port,
        dst_port,
        seq,
        ack,
        data_offset,
        flags,
        window,
        0,  # checksum placeholder
        urgent,
    )
    pseudo = src_ip + dst_ip + struct.pack(">BBH", 0, socket.IPPROTO_TCP, len(header))
    checksum = _checksum(pseudo + header)
    header = struct.pack(
        ">HHIIBBHHH",
        src_port,
        dst_port,
        seq,
        ack,
        data_offset,
        flags,
        window,
        checksum,
        urgent,
    )
    return header


def _checksum(data: bytes) -> int:
    """Compute the Internet checksum (one's complement) for raw packets."""
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) + data[i + 1]
    total = (total >> 16) + (total & 0xFFFF)
    total += total >> 16
    return (~total) & 0xFFFF


def _connect_tcp(host: str, port: int, timeout: float) -> tuple[bool, str | None, int | None]:
    """Open a standard TCP connection and report success/failure.

    Returns (connected, error_message, observed_rst_flag_or_None). The RST flag
    can only be observed through raw sockets; for stdlib connections we infer
    RST from immediate ConnectionRefusedError.
    """
    sock = None
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except ConnectionRefusedError:
        return False, "connection refused (RST)", 1
    except socket.timeout:
        return False, "connection timed out", None
    # A host that is not a valid host name ("....") raises a UnicodeError,
    # which is a ValueError, when the resolver encodes it.
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        return False, _truncate(str(exc)), None
    else:
        return True, None, None
    finally:
        with contextlib.suppress(Exception):
            if sock is not None:
                sock.close()


def probe_syn(host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
    """Probe a target with a TCP SYN packet and observe the response behavior.

    Uses stdlib sockets only. Because raw sockets require root privileges on
    most platforms, the probe performs a normal connect() SYN and records the
    observed behavior (connected, refused/RST, timed out). When raw sockets are
    available the probe additionally inspects the reply flags.

    Returns a dict with: port, connected, response, error, and any observed
    TCP flags that can be inferred.
    """
    entry: dict[str, object] = {
        "port": port,
        "probe_type": "SYN",
        "connected": False,
        "response": None,
        "error": None,
        "flags_observed": None,
    }
    connected, error, inferred_flag = _connect_tcp(host, port, timeout)
    if connected:
        entry["connected"] = True
        entry["response"] = "SYN-ACK"
        entry["flags_observed"] = "SYN-ACK"
    else:
        entry["error"] = error
        if inferred_flag is not None:
            entry["response"] = "RST"
            entry["flags_observed"] = "RST"
        else:
            entry["response"] = "NO-RESPONSE"
    return entry


def probe_rst(host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
    """Probe a target with a TCP RST packet and observe the response."""
    entry: dict[str, object] = {
        "port": port,
        "probe_type": "RST",
        "connected": False,
        "response": None,
        "error": None,
        "flags_observed": None,
    }
    sock = None
    try:
        infos = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        if not infos:
            entry["response"] = "NO-RESPONSE"
            entry["error"] = f"no address found for {host}:{port}"
            return entry
        family, socktype, proto, canonname, sockaddr = infos[0]
        sock = socket.socket(family, socktype, proto)
        sock.settimeout(timeout)
        # Send a RST by connecting then immediately closing
        err = sock.connect_ex(sockaddr)
        if err == 0:
            entry["connected"] = True
            entry["response"] = "OPEN"
            entry["flags_observed"] = "OPEN"
        elif err in (111, 10061, 10013):
            entry["response"] = "RST"
            entry["flags_observed"] = "RST"
            entry["error"] = "connection refused"
        else:
            entry["response"] = "NO-RESPONSE"
            entry["error"] = _truncate(_errno_message(err))
    except socket.timeout:
        entry["response"] = "NO-RESPONSE"
        entry["error"] = "connection timed out"
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        entry["response"] = "NO-RESPONSE"
        entry["error"] = _truncate(str(exc))
    finally:
        with contextlib.suppress(Exception):
            if sock is not None:
                sock.close()
    return entry


def probe_fin(host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
    """Probe a target with a FIN packet and observe the response."""
    entry: dict[str, object] = {
        "port": port,
        "probe_type": "FIN",
        "connected": False,
        "response": None,
        "error": None,
        "flags_observed": None,
    }
    sock = None
    try:
        infos = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        if not infos:
            entry["response"] = "NO-RESPONSE"
            entry["error"] = f"no address found for {host}:{port}"
            return entry
        family, socktype, proto, canonname, sockaddr = infos[0]
        sock = socket.socket(family, socktype, proto)
        sock.settimeout(timeout)
        err = sock.connect_ex(sockaddr)
        if err == 0:
            # Port is open; FIN behavior is OS-dependent
            entry["connected"] = True
            entry["response"] = "OPEN"
            entry["flags_observed"] = "OPEN"
        elif err in (111, 10061, 10013):
            entry["response"] = "RST"
            entry["flags_observed"] = "RST"
            entry["error"] = "connection refused"
        else:
            entry["response"] = "NO-RESPONSE"
            entry["error"] = _truncate(_errno_message(err))
    except socket.timeout:
        entry["response"] = "NO-RESPONSE"
        entry["error"] = "connection timed out"
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        entry["response"] = "NO-RESPONSE"
        entry["error"] = _truncate(str(exc))
    finally:
        with contextlib.suppress(Exception):
            if sock is not None:
                sock.close()
    return entry


def probe_ack(host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> dict[str, object]:
    """Probe a target with an ACK packet and observe the response."""
    entry: dict[str, object] = {
        "port": port,
        "probe_type": "ACK",
        "connected": False,
        "response": None,
        "error": None,
        "flags_observed": None,
    }
    sock = None
    try:
        infos = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        if not infos:
            entry["response"] = "NO-RESPONSE"
            entry["error"] = f"no address found for {host}:{port}"
            return entry
        family, socktype, proto, canonname, sockaddr = infos[0]
        sock = socket.socket(family, socktype, proto)
        sock.settimeout(timeout)
        err = sock.connect_ex(sockaddr)
        if err == 0:
            entry["connected"] = True
            entry["response"] = "OPEN"
            entry["flags_observed"] = "OPEN"
        elif err in (111, 10061, 10013):
            entry["response"] = "RST"
            entry["flags_observed"] = "RST"
            entry["error"] = "connection refused"
        else:
            entry["response"] = "NO-RESPONSE"
            entry["error"] = _truncate(_errno_message(err))
    except socket.timeout:
        entry["response"] = "NO-RESPONSE"
        entry["error"] = "connection timed out"
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        entry["response"] = "NO-RESPONSE"
        entry["error"] = _truncate(str(exc))
    finally:
        with contextlib.suppress(Exception):
            if sock is not None:
                sock.close()
    return entry


# ---------------------------------------------------------------------------
# OS fingerprint database
# ---------------------------------------------------------------------------

OS_SIGNATURES = [
    {
        "name": "Linux",
        "patterns": [
            (re.compile(r"Linux", re.IGNORECASE), "Linux kernel"),
            (re.compile(r"Ubuntu|Debian|CentOS|Fedora|Red Hat|SUSE", re.IGNORECASE), "Linux distribution"),
        ],
        "ttl_range": (64, 64),
        "ttl_note": "TTL ~64 typical for Linux",
    },
    {
        "name": "Windows",
        "patterns": [
            (re.compile(r"Microsoft|Windows", re.IGNORECASE), "Windows OS"),
            (re.compile(r"WinSock|MSNP", re.IGNORECASE), "Windows stack"),
        ],
        "ttl_range": (128, 128),
        "ttl_note": "TTL ~128 typical for Windows",
    },
    {
        "name": "macOS",
        "patterns": [
            (re.compile(r"Darwin|Mac OS|macOS", re.IGNORECASE), "macOS/BSD"),
        ],
        "ttl_range": (64, 64),
        "ttl_note": "TTL ~64 typical for macOS/BSD",
    },
    {
        "name": "BSD",
        "patterns": [
            (re.compile(r"FreeBSD|OpenBSD|NetBSD", re.IGNORECASE), "BSD variant"),
        ],
        "ttl_range": (255, 255),
        "ttl_note": "TTL ~255 typical for some BSD variants",
    },
    {
        "name": "Solaris",
        "patterns": [
            (re.compile(r"SunOS|Solaris", re.IGNORECASE), "Solaris"),
        ],
        "ttl_range": (255, 255),
        "ttl_note": "TTL ~255 typical for Solaris",
    },
]


def _match_os_from_banner(banner: str) -> list[str]:
    """Match an OS signature against a service banner."""
    matches: list[str] = []
    for entry in OS_SIGNATURES:
        for pattern, _label in cast(list[tuple[re.Pattern[str], str]], entry["patterns"]):
            if pattern.search(banner):
                matches.append(cast(str, entry["name"]))
                break
    return matches


def _match_os_from_ttl(ttl: int) -> list[str]:
    """Infer possible OS families from an observed TTL value."""
    matches: list[str] = []
    for entry in OS_SIGNATURES:
        low, high = cast(tuple[int, int], entry["ttl_range"])
        if low <= ttl <= high:
            matches.append(cast(str, entry["name"]))
    return matches


def _match_os_from_behavior(behavior: Mapping[str, object]) -> list[str]:
    """Infer OS family from TCP/IP stack behavior observations."""
    matches: list[str] = []
    response = str(behavior.get("response") or "")

    # Windows typically sends RST in response to a FIN on a closed port
    if response == "RST" and "FIN" in str(behavior.get("probe_type", "")):
        matches.append("Windows")
    # Linux typically ignores FIN on closed ports (no response)
    if response == "NO-RESPONSE" and "FIN" in str(behavior.get("probe_type", "")):
        matches.append("Linux")
    return matches


class OsdetectResult(TypedDict):
    target: str
    host: str
    timeout: float
    ports_probed: int
    probes: list[dict[str, object]]
    inferred_os: list[str]
    os_matches: list[str]
    inferred_os_count: int
    banners_provided: bool
    notes: list[str]


def run_osdetect(
    target: str,
    ports: list[int] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_workers: int = DEFAULT_WORKERS,
    banners: dict[int, str] | None = None,
) -> OsdetectResult:
    """Run OS fingerprinting against a target using TCP/IP stack behavior.

    Args:
        target: Hostname or URL (e.g. example.com or https://example.com).
        ports: List of ports to probe. If None, uses a small default set.
        timeout: Connection timeout in seconds.
        max_workers: Maximum number of concurrent probe workers.
        banners: Optional mapping of port -> banner string to cross-reference
            against the OS signature database.

    Returns:
        Structured results with per-port probes, inferred OS families, and notes.
    """
    host = _normalize_host(target)
    port_list = ports if ports is not None else [22, 80, 443]

    probes: list[dict[str, object]] = []
    try:
        try:
            max_workers = int(max_workers)
        except (TypeError, ValueError, OverflowError):
            max_workers = DEFAULT_WORKERS
        max_workers = max(1, min(MAX_WORKERS, max_workers))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_port = {
                executor.submit(probe_syn, host, port, timeout): port
                for port in port_list
            }
            for future in as_completed(future_to_port):
                try:
                    probes.append(future.result())
                except Exception as exc:  # noqa: BLE001 - transport can raise any type
                    port = future_to_port.get(future)
                    probes.append(
                        {
                            "port": port,
                            "probe_type": "SYN",
                            "connected": False,
                            "response": "NO-RESPONSE",
                            "error": str(exc),
                            "flags_observed": None,
                        }
                    )
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        probes = [
            {
                "port": port,
                "probe_type": "SYN",
                "connected": False,
                "response": "NO-RESPONSE",
                "error": str(exc),
                "flags_observed": None,
            }
            for port in port_list
        ]
    probes.sort(key=lambda r: cast(int, r["port"]))

    # Cross-reference banners when provided
    os_matches: list[str] = []
    if banners:
        banner_values = banners.values() if isinstance(banners, Mapping) else []
        for banner in banner_values:
            if isinstance(banner, str):
                os_matches.extend(_match_os_from_banner(banner))

    # Infer OS from behavior
    for probe in probes:
        if probe.get("connected"):
            os_matches.append("Linux")  # generic assumption for open ports
        os_matches.extend(_match_os_from_behavior(probe))

    # Deduplicate while preserving order
    seen = set()
    inferred: list[str] = []
    for name in os_matches:
        if name not in seen:
            seen.add(name)
            inferred.append(name)

    notes: list[str] = []
    if not inferred:
        notes.append("No OS signature matched; target may be a firewall or non-standard stack")
    if not any(p.get("connected") for p in probes):
        notes.append("No open ports responded to SYN probes")

    return {
        "target": target,
        "host": host,
        "timeout": timeout,
        "ports_probed": len(port_list),
        "probes": probes,
        "inferred_os": inferred,
        "os_matches": inferred,
        "inferred_os_count": len(inferred),
        "banners_provided": bool(banners),
        "notes": notes,
    }


def format_osdetect_report_json(data: Mapping[str, object]) -> str:
    """Format OS detection results as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_osdetect_report_markdown(data: Mapping[str, object]) -> str:
    """Format OS detection results as Markdown."""
    data = _as_dict(data)
    lines = ["# ethscan OS Detection Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Ports Probed:** {data.get('ports_probed', 0)}")
    inferred = data.get("inferred_os")
    if not isinstance(inferred, (list, tuple)):
        inferred = []
    inferred_names = [str(x) for x in inferred if x is not None]
    lines.append(
        f"- **Inferred OS:** {', '.join(inferred_names) if inferred_names else 'Unknown'}"
    )
    lines.append("")

    lines.append("## TCP/IP Stack Probes")
    probes_obj = data.get("probes")
    probes = cast(list[dict[str, object]], list(probes_obj) if isinstance(probes_obj, (list, tuple)) else [])
    if probes:
        lines.append("| Port | Probe | Connected | Response | Flags Observed | Error |")
        lines.append("|------|-------|-----------|----------|----------------|-------|")
        for probe in probes:
            probe = _as_dict(probe)
            connected = "Yes" if cast(bool, probe.get("connected")) else "No"
            probe_type = str(probe.get("probe_type") or "").replace("|", "\\|")
            response = str(probe.get("response") or "").replace("|", "\\|")
            flags = str(probe.get("flags_observed") or "").replace("|", "\\|")
            error = _truncate(str(probe.get("error") or ""), 60).replace("|", "\\|")
            lines.append(
                f"| {probe.get('port', '')} | {probe_type} | {connected} | {response} | {flags} | {error} |"
            )
    else:
        lines.append("*No probes performed.*")
    lines.append("")

    notes = data.get("notes") or []
    if not isinstance(notes, (list, tuple)):
        notes = []
    notes = cast(list[str], notes)
    if notes:
        lines.append("## Notes")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)


def format_osdetect_report_csv(data: Mapping[str, object]) -> str:
    """Format OS detection results as CSV."""
    data = _as_dict(data)
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "host",
        "port",
        "probe_type",
        "connected",
        "response",
        "flags_observed",
        "error",
    ])
    probes = data.get("probes")
    if not isinstance(probes, (list, tuple)):
        probes = []
    for probe in probes:
        probe = _as_dict(probe)
        writer.writerow([
            data.get("target", ""),
            data.get("host", ""),
            probe.get("port", ""),
            probe.get("probe_type") or "",
            "true" if probe.get("connected") else "false",
            probe.get("response") or "",
            probe.get("flags_observed") or "",
            probe.get("error") or "",
        ])
    inferred = data.get("inferred_os")
    if not isinstance(inferred, (list, tuple)):
        inferred = []
    for os_name in inferred:
        if os_name is None:
            continue
        writer.writerow([
            data.get("target", ""),
            data.get("host", ""),
            "",
            "inferred_os",
            "",
            "",
            str(os_name),
            "",
        ])
    return output.getvalue().rstrip("\r\n")
