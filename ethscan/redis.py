"""Redis reconnaissance module for ethscan.

Offline-first Redis reconnaissance using only the Python standard library
(``socket``). The module performs:

* Basic connectivity test via ``PING`` command (RESP protocol).
* Server information gathering via ``INFO server`` (or full ``INFO`` if
  server-specific data is not isolated).
* Configuration inspection via ``CONFIG GET *`` to identify dangerous
  configurations (e.g., bind to 0.0.0.0, no requirepass/authentication
  enabled, writable ``dir``/``dbfilename`` paths that may indicate
  misconfiguration).

All network access is confined to a single helper, ``_send_recv``, which
defaults to a raw TCP socket so tests can substitute a local fake server.
"""
from __future__ import annotations

import contextlib
from ethscan.fileio import csv_writer
import io
import json
import socket
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import SplitResult

from ethscan.target import TargetSpecError, check_port, parse_url, url_port

DEFAULT_PORT = 6379
DEFAULT_TIMEOUT = 3.0
DEFAULT_PROBES = ("ping", "info", "config")


def _normalize_target(target: str) -> tuple[str, int]:
    """Parse a target into a bare host and port.

    Accepts ``host``, ``host:port``, and ``redis://host:port`` forms.
    Defaults to port ``DEFAULT_PORT`` when none is supplied.
    """
    normalized = (target or "").strip()
    if "://" in normalized:
        parsed = parse_url(normalized)
        host = parsed.hostname or ""
        port = url_port(cast("SplitResult", parsed))
    else:
        host = normalized
        port = None
        # Handle [IPv6]:port format
        if host and host.startswith("[") and "]:" in host:
            bracket_end = host.find("]:")
            if bracket_end > 0:
                port_part = host[bracket_end + 2:]
                host = host[1:bracket_end]
                port = port or check_port(port_part)
            elif host.endswith("]"):  # pragma: no cover - defensive
                host = host[1:-1]
        # A bare host:port pair has exactly one colon. Two or more colons
        # mean an unbracketed IPv6 literal such as ``::1``: the text after
        # the last colon belongs to the address, not to a port, so the whole
        # value is the host. An IPv6 literal with a port must be bracketed.
        # The port is checked unconditionally, so a non-numeric suffix is
        # reported here (``Invalid port 'x'``) just as a non-numeric port
        # is in the scheme-qualified form, instead of being probed as part
        # of the host name.
        elif host and host.count(":") == 1 and "]" not in host:
            base, _, rest = host.rpartition(":")
            host = base
            port = port or check_port(rest)
        elif host and host.startswith("[") and host.endswith("]"):
            host = host[1:-1]

    if not host:
        raise TargetSpecError(f"Could not parse host from target {target!r}")

    return host, int(port) if port else DEFAULT_PORT

def _build_resp_array(*args: str) -> bytes:
    """Build a RESP array command.

    RESP: *<num>\r\n followed by bulk strings $<len>\r\n<data>\r\n for each arg.
    """
    parts: list[bytes] = []
    parts.append(("*" + str(len(args)) + "\r\n").encode("ascii"))
    for arg in args:
        b = arg.encode("utf-8") if isinstance(arg, str) else bytes(arg)
        parts.append(("$" + str(len(b)) + "\r\n").encode("ascii"))
        parts.append(b)
        parts.append(b"\r\n")
    return b"".join(parts)


def _parse_resp_simple_string(line: bytes) -> str:
    if line.startswith(b"+") and line.endswith(b"\r\n"):
        return line[1:-2].decode("utf-8", errors="replace")
    return line.decode("utf-8", errors="replace")


def _parse_resp_bulk_string(data: bytes) -> tuple[str | None, int]:
    """Parse a bulk string starting at data[0:].

    Returns (value, consumed_bytes). For null bulk string ($-1\r\n), returns (None, 5).
    """
    if not data.startswith(b"$"):
        return None, 0
    try:
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        length_str = data[1:idx].decode("ascii")
        length = int(length_str)
        if length == -1:
            return None, idx + 2  # $-1\r\n
        start = idx + 2
        end = start + length
        if len(data) < end + 2:  # need trailing \r\n
            return None, 0  # incomplete
        value = data[start:end].decode("utf-8", errors="replace")
        return value, end + 2
    except (UnicodeDecodeError, ValueError):
        return None, 0


def _parse_resp(data: bytes) -> tuple[Any | None, int]:
    """Parse a RESP response starting from data.

    Returns (parsed_value, consumed_bytes). Handles simple strings (+), integers (:),
    bulk strings ($), and arrays (*). Errors return (None, 0).
    """
    if len(data) == 0:
        return None, 0
    if data[0:1] == b"+":
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        return _parse_resp_simple_string(data[0 : idx + 2]), idx + 2
    if data[0:1] == b"-":
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        return data[1:idx].decode("utf-8", errors="replace"), idx + 2
    if data[0:1] == b":":
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        try:
            return int(data[1:idx]), idx + 2
        except ValueError:
            return data[1:idx].decode("utf-8", errors="replace"), idx + 2
    if data[0:1] == b"$":
        val, cons = _parse_resp_bulk_string(data)
        return val, cons
    if data[0:1] == b"*":
        try:
            idx = data.find(b"\r\n")
            if idx == -1:
                return None, 0
            count = int(data[1:idx])
            pos = idx + 2
            items: list[Any] = []
            for _ in range(count):
                if pos >= len(data):
                    return None, 0
                item, c = _parse_resp(data[pos:])
                if c == 0:
                    # Defensive handling for a truncated null bulk string
                    # ("$-1" with no trailing CRLF); a well-formed "$-1\r\n"
                    # is already consumed by _parse_resp_bulk_string (c == 5).
                    if data[pos:pos+3] == b"$-1":
                        items.append(None)
                        pos += 5
                        continue
                    return None, 0
                items.append(item)
                pos += c
        except ValueError:
            return None, 0
        else:
            return items, pos
    return None, 0


def _send_recv(
    host: str,
    port: int,
    request: bytes,
    timeout: float,
    connector: Callable[[str, int, bytes, float], tuple[bytes | None, str | None]] | None = None,
) -> tuple[bytes | None, str | None]:
    """Send a TCP request and receive the response (injectable for tests).

    Uses ``socket.getaddrinfo`` to resolve the endpoint so that both IPv4 and
    IPv6 targets work. The first returned address family is used.
    """
    if connector is not None:
        return connector(host, port, request, timeout)

    try:
        infos = socket.getaddrinfo(
            host,
            port,
            type=socket.SOCK_STREAM,
            proto=socket.IPPROTO_TCP,
        )
    except OSError as exc:
        return None, f"address resolution failed: {exc}"

    if not infos:
        return None, f"no address found for {host}:{port}"

    family, socktype, proto, canonname, sockaddr = infos[0]
    sock = socket.socket(family, socktype, proto)
    sock.settimeout(timeout)
    try:
        sock.connect(sockaddr)
        sock.sendall(request)
        data = sock.recv(65536)
    except socket.timeout:
        return None, "timeout"
    except OSError as exc:
        return None, str(exc)
    else:
        return data, None
    finally:
        with contextlib.suppress(Exception):
            sock.close()


def _as_dict(value: object) -> dict[str, Any]:
    """Coerce a nested response container into a dict.

    A well-formed value is a dict; any other shape (a scalar, a list, or
    ``None``) is normalized to an empty dict so the formatters never raise
    when a hostile or malformed answer is rendered.
    """
    return value if isinstance(value, dict) else {}


def _parse_info(data: bytes) -> dict[str, str]:
    """Parse Redis INFO response into a dict.

    INFO returns a bulk string with lines like "key:value\r\n".
    """
    info: dict[str, str] = {}
    with contextlib.suppress(Exception):
        resp, _ = _parse_resp(data)
        if isinstance(resp, str):
            text = resp
        else:
            text = str(resp) if resp is not None else ""
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" in line:
                k, v = line.split(":", 1)
                info[k.strip()] = v.strip()
    return info


def _parse_config(data: bytes) -> dict[str, str]:
    """Parse CONFIG GET * response.

    Returns a dict of key->value from the array of bulk strings.
    """
    config: dict[str, str] = {}
    with contextlib.suppress(Exception):
        resp, _ = _parse_resp(data)
        if isinstance(resp, list) and len(resp) % 2 == 0:
            for i in range(0, len(resp), 2):
                k = resp[i]
                v = resp[i + 1]
                if k is not None:
                    config[str(k)] = "" if v is None else str(v)
    return config


def _assess_dangerous(config: dict[str, str]) -> list[str]:
    """Identify dangerous Redis configurations."""
    findings: list[str] = []
    bind = config.get("bind", "")
    if bind and isinstance(bind, str) and "0.0.0.0" in bind:
        findings.append("bind is set to 0.0.0.0 (exposed to network)")
    requirepass = config.get("requirepass", "")
    if not requirepass:
        findings.append("no authentication (requirepass not set)")
    dir_val = config.get("dir", "")
    if dir_val:
        findings.append(f"writable dir configured: {dir_val}")
    dbfilename = config.get("dbfilename", "")
    if dbfilename:
        findings.append(f"dbfilename configured: {dbfilename}")
    return findings


def _assess_redis(info: dict[str, str]) -> list[str]:
    """Assess Redis INFO data and return findings."""
    findings: list[str] = []
    version = info.get("redis_version")
    if version:
        findings.append(f"Redis server version: {version}")
        # Redis 7.x is the current stable release. Releases with major < 7
        # (Redis 6.x and earlier) are out of support and may lack security
        # features, so they are flagged accordingly.
        try:
            major = int(str(version).split(".")[0])
            if major < 7:
                findings.append(
                    f"Old Redis server version detected (major {major}; "
                    "out of support, may lack security features)"
                )
        except (ValueError, AttributeError):
            pass
    return findings


def run_redis(
    target: str,
    port: int | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    probes: list[str] | None = None,
    connector: Callable[[str, int, bytes, float], tuple[bytes | None, str | None]] | None = None,
) -> dict[str, Any]:
    """Run Redis reconnaissance against *target*.

    Args:
        target: Hostname, ``host:port``, or URL.
        port: Explicit Redis port; when ``None`` the port is parsed from the
            target (or defaults to 6379).
        timeout: Per-request timeout in seconds.
        probes: List of probes to run ("ping", "info", "config"). Defaults to
            all three.
        connector: Callable for sending/receiving TCP data (for testing).

    Returns:
        Structured result dict consumed by the formatters below.
    """
    host, parsed_port = _normalize_target(target)
    server_port = port if port is not None else parsed_port

    probe_list = (
        [p for p in (probes if isinstance(probes, (list, tuple)) else []) if isinstance(p, str)]
        if probes
        else list(DEFAULT_PROBES)
    )

    results: dict[str, Any] = {
        "target": target,
        "host": host,
        "port": server_port,
        "ping": None,
        "info": {},
        "config": {},
        "dangerous_findings": [],
        "accessible": False,
        "error": None,
    }

    try:
        # Run PING first
        if "ping" in probe_list:
            ping_req = _build_resp_array("PING")
            ping_data, ping_err = _send_recv(host, server_port, ping_req, timeout, connector=connector)
            if ping_err:
                results["error"] = f"ping request failed: {ping_err}"
                return results
            ping_resp, _ = _parse_resp(cast("bytes", ping_data))
            if isinstance(ping_resp, bytes):
                results["ping"] = ping_resp.decode("utf-8", errors="replace")
            elif isinstance(ping_resp, str):
                results["ping"] = ping_resp
            else:
                results["ping"] = str(ping_resp) if ping_resp is not None else None
            if results["ping"] and "PONG" not in str(results["ping"]).upper():
                # Still consider accessible if we got a response; but PONG is normal
                pass
            results["accessible"] = True

        # Run INFO server
        if "info" in probe_list:
            info_req = _build_resp_array("INFO", "server")
            info_data, info_err = _send_recv(host, server_port, info_req, timeout, connector=connector)
            if info_err:
                results["error"] = f"info request failed: {info_err}"
                return results
            parsed_info = _parse_info(cast("bytes", info_data))
            if not parsed_info:
                # try full INFO
                info_req2 = _build_resp_array("INFO")
                info_data2, info_err2 = _send_recv(host, server_port, info_req2, timeout, connector=connector)
                if not info_err2:
                    parsed_info = _parse_info(cast("bytes", info_data2))
            results["info"] = parsed_info
            results["accessible"] = True
            results["dangerous_findings"].extend(_assess_redis(parsed_info))

        # Run CONFIG GET *
        if "config" in probe_list:
            config_req = _build_resp_array("CONFIG", "GET", "*")
            config_data, config_err = _send_recv(host, server_port, config_req, timeout, connector=connector)
            if config_err:
                results["error"] = f"config request failed: {config_err}"
                return results
            parsed_config = _parse_config(cast("bytes", config_data))
            results["config"] = parsed_config
            findings = _assess_dangerous(parsed_config)
            results["dangerous_findings"].extend(findings)
            results["accessible"] = True

    # A hostile server must never crash the command: whatever it sends is
    # reported through the module's own failure field.
    except Exception as exc:  # noqa: BLE001 - a remote answer must not raise
        results["error"] = f"redis probe failed: {exc}"

    return results


def format_redis_report_json(data: dict[str, Any]) -> str:
    """Format Redis reconnaissance results as JSON."""
    return json.dumps(data, indent=2, default=str)


def _markdown_escape(text: object) -> str:
    """Escape pipe characters and newlines for Markdown table cells."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def format_redis_report_markdown(data: dict[str, Any]) -> str:
    """Format Redis reconnaissance results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Redis Reconnaissance Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Port:** {data.get('port', DEFAULT_PORT)}")
    lines.append(f"- **Accessible:** {'Yes' if data.get('accessible') else 'No'}")
    if data.get("error"):
        lines.append(f"- **Error:** {data.get('error')}")
    lines.append("")

    if data.get("ping"):
        lines.append("## PING")
        lines.append(f"- **Response:** {data.get('ping')}")
        lines.append("")

    info = _as_dict(data.get("info"))
    if info:
        lines.append("## Server Info")
        # Extract common fields
        for key in ["redis_version", "os", "arch_bits", "arch", "process_id", "run_id",
                    "tcp_port", "uptime_in_seconds", "role", "connected_clients",
                    "used_memory_human", "used_memory_rss", "maxmemory_human",
                    "gcc_version", "server_mode"]:
            if key in info:
                label = key.replace("_", " ").title()
                lines.append(f"- **{label}:** {info[key]}")
        lines.append("")

    config = _as_dict(data.get("config"))
    if config:
        lines.append("## Configuration (selected)")
        # show key dangerous indicators
        for key in ["bind", "requirepass", "protected-mode", "dir", "dbfilename", "port",
                    "daemonize", "timeout"]:
            if key in config:
                lines.append(f"- **{key}:** {config[key]}")
        lines.append("")

    findings = data.get("dangerous_findings")
    if not isinstance(findings, (list, tuple)):
        findings = []
    if findings:
        lines.append("## Dangerous Findings")
        for finding in findings:
            lines.append(f"- {finding}")
        lines.append("")
    else:
        lines.append("## Dangerous Findings\n- None detected\n")

    return "\n".join(lines)


def format_redis_report_csv(data: dict[str, Any]) -> str:
    """Format Redis reconnaissance results as CSV."""
    if not isinstance(data, dict):
            data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "host",
        "port",
        "accessible",
        "ping",
        "redis_version",
        "os",
        "role",
        "connected_clients",
        "bind",
        "requirepass_set",
        "dangerous_findings",
        "error",
    ])

    info = _as_dict(data.get("info"))
    config = _as_dict(data.get("config"))
    findings = data.get("dangerous_findings")
    if not isinstance(findings, (list, tuple)):
        findings = []
    requirepass = config.get("requirepass", "")
    requirepass_set = "true" if requirepass else "false"

    writer.writerow([
        data.get("target", ""),
        data.get("host", ""),
        data.get("port", DEFAULT_PORT),
        "true" if data.get("accessible") else "false",
        data.get("ping") or "",
        info.get("redis_version", ""),
        info.get("os", ""),
        info.get("role", ""),
        info.get("connected_clients", ""),
        config.get("bind", ""),
        requirepass_set,
        "; ".join(str(f) for f in findings).replace("\n", " ").replace("\r", " "),
        data.get("error") or "",
    ])
    return output.getvalue().rstrip("\r\n")
