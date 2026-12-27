"""MySQL reconnaissance module for ethscan.

Offline-first MySQL reconnaissance using only the Python standard library
(``socket``). The module performs a safe, bounded probe over the MySQL
client/server protocol (TCP 3306):

* **handshake** -- read the server's initial handshake packet and parse
  server version, protocol version, capabilities, charset, and status.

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
from typing import Any

from ethscan.target import TargetSpecError, check_port, parse_url, url_port

DEFAULT_PORT = 3306
DEFAULT_TIMEOUT = 3.0
DEFAULT_PROBES = ("handshake",)


def _as_dict(value: object) -> dict[str, Any]:
    """Coerce a nested response container into a dict.

    A well-formed value is a dict; any other shape (a scalar, a list, or
    ``None``) is normalized to an empty dict so the formatters never raise
    when a hostile or malformed answer is rendered.
    """
    return value if isinstance(value, dict) else {}


def _normalize_target(target: str) -> tuple[str, int]:
    """Parse a target into a bare host and integer port.

    Accepts bare hosts, ``host:port``, and ``mysql://host:port`` URLs.
    Defaults to port ``DEFAULT_PORT`` when none is supplied. IPv6
    literals may be bracketed.
    """
    normalized = (target or "").strip()
    host: str | None = None
    port: int | None = None

    if "://" in normalized:
        parsed = parse_url(normalized)
        host = (parsed.hostname or "").strip()
        port = url_port(parsed)
    else:
        host = normalized
        if host and host.startswith("["):
            close = host.find("]")
            if close > 0:
                maybe_port = host[close + 1:]
                if maybe_port.startswith(":"):
                    port = port or check_port(maybe_port[1:])
                host = host[1:close]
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

    if not host:
        raise TargetSpecError(f"Could not parse host from target {target!r}")

    return host, int(port) if port else DEFAULT_PORT


def _send_recv(
    host: str,
    port: int,
    request: bytes,
    timeout: float,
    connector: Callable[[str, int, bytes, float], tuple[bytes | None, str | None]] | None = None,
) -> tuple[bytes | None, str | None]:
    """Send bytes over TCP and return received bytes.

    Tests may provide a ``connector`` callable to inject a fake transport.
    """
    if connector is not None:
        try:
            return connector(host, port, request, timeout)
        except Exception as exc:  # noqa: BLE001 - connector is a test seam; doubles raise any type
            return None, f"connector error: {exc}"

    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            if request:
                sock.sendall(request)
            return sock.recv(4096), None
    except socket.timeout:
        return None, "Timeout"
    except ConnectionRefusedError:
        return None, "Connection refused"
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        return None, str(exc)


def _parse_handshake(data: bytes) -> dict[str, Any]:
    """Parse MySQL initial handshake packet (Protocol::HandshakeV10).

    Returns a dict with version/protocol/capabilities/charset/status if
    parsable, otherwise empty dict. This is a best-effort parser that
    handles common fields.
    """
    if not data or len(data) < 5:
        return {}

    # Packet header: 3 bytes length + 1 byte sequence number
    # We don't need to validate header strictly for parsing the payload
    payload = data[4:] if len(data) > 4 else b""

    if not payload:
        return {}  # pragma: no cover - defensive

    pos = 0
    if pos >= len(payload):
        return {}  # pragma: no cover - defensive

    protocol_version = payload[pos]
    pos += 1

    # Null-terminated server version string
    server_version_bytes: list[int] = []
    while pos < len(payload):
        b = payload[pos]
        pos += 1
        if b == 0:
            break
        server_version_bytes.append(b)
    server_version = bytes(server_version_bytes).decode("utf-8", errors="replace") if server_version_bytes else ""

    if pos + 4 > len(payload):
        # Not enough for thread id; still try to extract what we have
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
        }

    # Thread ID (4 bytes, little-endian in practice; we just note presence)
    thread_id = int.from_bytes(payload[pos:pos + 4], byteorder="little", signed=False)
    pos += 4

    # Auth plugin data part 1 (8 bytes + 1 null)
    if pos >= len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
        }

    salt1_start = pos
    # Auth plugin data part 1 is a FIXED 8-byte field followed by a single
    # filler (0x00) byte. The salt bytes are random and may legitimately
    # contain 0x00, so the terminator must NOT be searched for: doing so
    # truncates the salt and misaligns every subsequent field
    # (capabilities/charset/status) whenever a salt byte is zero. Read the
    # fixed window (clamped to the available bytes for a truncated packet)
    # and then consume the single filler byte when one is present.
    salt1_end = min(salt1_start + 8, len(payload))
    salt1 = payload[salt1_start:salt1_end].decode("utf-8", errors="replace")
    pos = salt1_end
    if pos < len(payload):
        pos += 1  # consume the filler byte

    if pos + 2 > len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
            "salt1": salt1,
        }

    # Capabilities (lower 2 bytes)
    capabilities_lower = int.from_bytes(payload[pos:pos + 2], byteorder="little", signed=False)
    pos += 2

    if pos >= len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
            "salt1": salt1,
            "capabilities": capabilities_lower,
        }

    charset = payload[pos]
    pos += 1

    if pos + 2 > len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
            "salt1": salt1,
            "capabilities": capabilities_lower,
            "charset": charset,
        }

    status = int.from_bytes(payload[pos:pos + 2], byteorder="little", signed=False)
    pos += 2

    if pos + 2 > len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
            "salt1": salt1,
            "capabilities": capabilities_lower,
            "charset": charset,
            "status": status,
        }

    capabilities_upper = int.from_bytes(payload[pos:pos + 2], byteorder="little", signed=False)
    pos += 2
    capabilities = (capabilities_upper << 16) | capabilities_lower

    # Auth plugin data length
    if pos >= len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
            "salt1": salt1,
            "capabilities": capabilities,
            "charset": charset,
            "status": status,
        }

    auth_plug_len = payload[pos]
    pos += 1

    # Skip reserved 10 bytes
    pos += 10
    if pos >= len(payload):
        return {
            "protocol_version": protocol_version,
            "server_version": server_version,
            "thread_id": thread_id,
            "salt1": salt1,
            "capabilities": capabilities,
            "charset": charset,
            "status": status,
            "auth_plugin_data_length": auth_plug_len,
        }

    # Auth plugin data part 2 is a fixed-length field: MAX(13,
    # auth_plugin_data_length - 8) bytes (Protocol::HandshakeV10). The
    # scramble may legitimately contain 0x00 internally, so the field length
    # -- not the first NUL -- determines where the auth-plugin-name starts.
    # Strip a single trailing NUL (the terminator when the field is 13 bytes)
    # for the reported salt2.
    salt2_len = max(13, auth_plug_len - 8) if auth_plug_len > 0 else 0
    salt2_field = payload[pos:pos + salt2_len]
    if salt2_field.endswith(b"\x00"):
        salt2 = salt2_field[:-1].decode("utf-8", errors="replace")
    else:
        salt2 = salt2_field.decode("utf-8", errors="replace")
    salt_full = (salt1 + salt2) if salt1 or salt2 else ""

    # Auth plugin name (null-terminated), immediately after the fixed-length
    # part-2 field.
    auth_plugin_name = ""
    plugin_start = pos + salt2_len
    remaining = payload[plugin_start:] if plugin_start < len(payload) else b""
    if salt2_len > 0 and remaining:
        end_ap = remaining.find(b"\x00")
        auth_plugin_name = (
            remaining[:end_ap].decode("utf-8", errors="replace")
            if end_ap != -1
            else remaining.decode("utf-8", errors="replace")
        )

    return {
        "protocol_version": protocol_version,
        "server_version": server_version,
        "thread_id": thread_id,
        "salt1": salt1,
        "salt2": salt2,
        "salt": salt_full,
        "capabilities": capabilities,
        "charset": charset,
        "status": status,
        "auth_plugin_data_length": auth_plug_len,
        "auth_plugin_name": auth_plugin_name,
    }


def _assess_handshake(handshake: dict[str, Any]) -> list[str]:
    """Assess handshake data and return findings."""
    findings: list[str] = []
    version = handshake.get("server_version", "")
    if version:
        findings.append(f"MySQL/MariaDB server version: {version}")
        # Check for very old versions as a simple heuristic. Coerce to str so a
        # hostile non-string server_version (e.g. an int) is rendered rather
        # than raising AttributeError, matching the defensive coercion used by
        # the sibling assessors.
        version = str(version)
        v_lower = version.lower()
        if "mariadb" in v_lower:
            findings.append("MariaDB server detected")
        # Parse the leading major/minor numerically. Substring matching
        # anywhere in the banner would false-positive on modern servers
        # whose version merely contains those digit pairs: MariaDB's
        # standard "5.5.5-" MySQL-compat prefix (e.g.
        # "5.5.5-10.4.6-MariaDB") must be judged by its leading 5.5, not
        # by the "4." inside the real MariaDB version suffix.
        try:
            # Strip common suffixes
            ver_clean = version.split("-", 1)[0]
            parts = ver_clean.split(".")
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            if major < 5 or (major == 5 and minor <= 1):
                findings.append("Old MySQL version detected (potentially unsupported)")
        except (ValueError, TypeError):
            if any(x in v_lower for x in ("5.0.", "5.1.", "4.")):
                findings.append("Old MySQL version detected (potentially unsupported)")

    capabilities = handshake.get("capabilities")
    if capabilities is not None:
        with contextlib.suppress(Exception):  # pragma: no cover - defensive
            # Common capability flags (simplified)
            if capabilities & (1 << 11):  # CLIENT_SECURE_CONNECTION
                findings.append("Secure connection capability advertised")
            if capabilities & (1 << 9):  # CLIENT_SSL
                findings.append("SSL/TLS capability advertised")

    return findings


def run_mysql(
    target: str,
    port: int | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    probes: list[str] | None = None,
    connector: Callable[[str, int, bytes, float], tuple[bytes | None, str | None]] | None = None,
) -> dict[str, Any]:
    """Run MySQL reconnaissance probes against a target.

    Args:
        target: Hostname, ``host:port``, or ``mysql://host:port``.
        port: Optional override for the TCP port.
        timeout: Connection timeout in seconds.
        probes: List of probe names (case-insensitive). Defaults to
            ``("handshake",)``.
        connector: Optional transport injector for testing.

    Returns:
        A structured dict with target/host/port, accessibility,
        handshake data, findings, and any error.
    """
    try:
        host, parsed_port = _normalize_target(target)
    except ValueError as exc:
        if isinstance(exc, TargetSpecError):
            raise
        return {
            "target": target,
            "host": None,
            "port": port or DEFAULT_PORT,
            "accessible": False,
            "handshake": {},
            "version": None,
            "findings": [],
            "error": str(exc),
        }

    final_port = int(port) if port is not None else parsed_port

    # A hostile probes argument (a non-iterable, or a list carrying non-string
    # entries) must not crash enumeration; invalid entries are ignored,
    # mirroring ethscan.dns.run_dns and ethscan.resolve.run_resolve.
    probe_source = probes if probes is not None else DEFAULT_PROBES
    valid_probes = {
        p.strip().lower()
        for p in (probe_source if isinstance(probe_source, (list, tuple)) else [])
        if isinstance(p, str) and p.strip()
    }

    if not valid_probes:
        return {
            "target": target,
            "host": host,
            "port": final_port,
            "accessible": False,
            "handshake": {},
            "version": None,
            "findings": [],
            "error": None,
        }

    handshake_data: dict[str, Any] = {}
    accessible = False
    error: str | None = None
    version: str | None = None

    # For MySQL, the server sends handshake on connect; we don't need to send anything
    # So for handshake probe, just receive
    try:
        resp, err = _send_recv(host, final_port, b"", timeout, connector)
        if err:
            error = err
        else:
            if resp:
                accessible = True
                handshake_data = _parse_handshake(resp)
                if handshake_data.get("server_version"):
                    version = str(handshake_data["server_version"])
            else:
                accessible = False
                error = error or "No response from server"
    except Exception as exc:  # noqa: BLE001 - connector doubles may raise any type in tests
        accessible = False
        error = str(exc)

    findings = _assess_handshake(handshake_data)

    return {
        "target": target,
        "host": host,
        "port": final_port,
        "accessible": bool(accessible),
        "handshake": handshake_data,
        "version": version,
        "findings": findings,
        "error": error,
    }


def format_mysql_report_json(data: dict[str, Any]) -> str:
    """Format MySQL reconnaissance results as JSON."""
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def format_mysql_report_markdown(data: dict[str, Any]) -> str:
    """Format MySQL reconnaissance results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines: list[str] = []
    lines.append("# MySQL Reconnaissance Report")
    lines.append("")
    lines.append(f"**Target:** {data.get('target', '')}")
    lines.append(f"**Host:** {data.get('host') or 'N/A'}")
    lines.append(f"**Port:** {data.get('port', DEFAULT_PORT)}")
    lines.append(f"**Accessible:** {'Yes' if data.get('accessible') else 'No'}")
    lines.append("")

    if data.get("version"):
        lines.append(f"**Server Version:** {data['version']}")
        lines.append("")

    handshake = _as_dict(data.get("handshake"))
    if handshake:
        lines.append("## Handshake")
        lines.append("")
        for key in ["protocol_version", "thread_id", "capabilities", "charset", "status", "auth_plugin_name"]:
            if key in handshake and handshake[key] is not None:
                lines.append(f"- **{key}:** {handshake[key]}")
        if handshake.get("salt"):
            # Don't expose full salt in verbose form? Just indicate presence
            lines.append("- **auth_salt_present:** true")
        lines.append("")

    findings = data.get("findings")
    if not isinstance(findings, (list, tuple)):
        findings = []
    if findings:
        lines.append("## Findings")
        lines.append("")
        for f in findings:
            lines.append(f"- {f}")
        lines.append("")
    else:
        lines.append("## Findings")
        lines.append("")
        lines.append("- No notable findings")
        lines.append("")

    if data.get("error"):
        lines.append("## Error")
        lines.append("")
        lines.append(f"**Error:** {data['error']}")
        lines.append("")

    return "\n".join(lines).rstrip("\n")


def format_mysql_report_csv(data: dict[str, Any]) -> str:
    """Format MySQL reconnaissance results as CSV."""
    if not isinstance(data, dict):
            data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "host",
        "port",
        "accessible",
        "version",
        "protocol_version",
        "thread_id",
        "capabilities",
        "charset",
        "status",
        "auth_plugin_name",
        "findings",
        "error",
    ])

    handshake = _as_dict(data.get("handshake"))
    findings = data.get("findings")
    if not isinstance(findings, (list, tuple)):
        findings = []
    writer.writerow([
        data.get("target", ""),
        data.get("host", ""),
        data.get("port", DEFAULT_PORT),
        "true" if data.get("accessible") else "false",
        data.get("version") or "",
        handshake.get("protocol_version") or "",
        handshake.get("thread_id") or "",
        handshake.get("capabilities") or "",
        handshake.get("charset") or "",
        handshake.get("status") or "",
        handshake.get("auth_plugin_name") or "",
        "; ".join(str(f) for f in findings).replace("\n", " ").replace("\r", " "),
        data.get("error") or "",
    ])
    return output.getvalue().rstrip("\r\n")


__all__ = [
    "DEFAULT_PORT",
    "DEFAULT_PROBES",
    "DEFAULT_TIMEOUT",
    "_as_dict",
    "_assess_handshake",
    "_normalize_target",
    "_parse_handshake",
    "_send_recv",
    "format_mysql_report_csv",
    "format_mysql_report_json",
    "format_mysql_report_markdown",
    "run_mysql",
]
