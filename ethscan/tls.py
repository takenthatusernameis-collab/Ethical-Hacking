"""TLS protocol/cipher enumeration module for ethscan."""
from __future__ import annotations

from ethscan.fileio import csv_writer
import io
import json
import socket
import ssl
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Sequence, TypeVar, Union

T = TypeVar("T")

from ethscan.target import normalize_host

DEFAULT_PORT = 443
DEFAULT_TIMEOUT = 5.0
DEFAULT_WORKERS = 10
MAX_WORKERS = 512
ERROR_MAX_LENGTH = 200

TLS_VERSIONS = [
    ssl.TLSVersion.TLSv1,
    ssl.TLSVersion.TLSv1_1,
    ssl.TLSVersion.TLSv1_2,
    ssl.TLSVersion.TLSv1_3,
]

VERSION_ALIASES = {
    "ssl3": ssl.TLSVersion.SSLv3,
    "tls1": ssl.TLSVersion.TLSv1,
    "tls1.0": ssl.TLSVersion.TLSv1,
    "tlsv1": ssl.TLSVersion.TLSv1,
    "tls1_1": ssl.TLSVersion.TLSv1_1,
    "tls1.1": ssl.TLSVersion.TLSv1_1,
    "tlsv1_1": ssl.TLSVersion.TLSv1_1,
    "tlsv1.1": ssl.TLSVersion.TLSv1_1,
    "tls1_2": ssl.TLSVersion.TLSv1_2,
    "tls1.2": ssl.TLSVersion.TLSv1_2,
    "tlsv1_2": ssl.TLSVersion.TLSv1_2,
    "tlsv1.2": ssl.TLSVersion.TLSv1_2,
    "tls1_3": ssl.TLSVersion.TLSv1_3,
    "tls1.3": ssl.TLSVersion.TLSv1_3,
    "tlsv1_3": ssl.TLSVersion.TLSv1_3,
    "tlsv1.3": ssl.TLSVersion.TLSv1_3,
}

OBSOLETE_VERSIONS = {"SSLv3", "TLSv1", "TLSv1_1"}

COMMON_CIPHERS = [
    "AES128-SHA",
    "AES256-SHA",
    "AES128-SHA256",
    "AES256-SHA256",
    "AES128-GCM-SHA256",
    "AES256-GCM-SHA384",
    "ECDHE-RSA-AES128-SHA",
    "ECDHE-RSA-AES256-SHA",
    "ECDHE-RSA-AES128-SHA256",
    "ECDHE-RSA-AES256-SHA384",
    "ECDHE-RSA-AES128-GCM-SHA256",
    "ECDHE-RSA-AES256-GCM-SHA384",
    "ECDHE-ECDSA-AES128-GCM-SHA256",
    "ECDHE-ECDSA-AES256-GCM-SHA384",
    "DHE-RSA-AES128-GCM-SHA256",
    "DHE-RSA-AES256-GCM-SHA384",
]

VersionSpec = Union[str, ssl.TLSVersion]


def _normalize_host(target: str) -> str:
    """Extract a bare hostname from a target that may be a URL or host.

    Args:
        target: Bare host (e.g. example.com) or URL (e.g. https://example.com/path).

    Returns:
        Lowercased hostname without scheme, path, or port.
    """
    return normalize_host(target)


def _version_name(version: VersionSpec) -> str:
    """Return the canonical name of a TLS version spec."""
    if isinstance(version, ssl.TLSVersion):
        return version.name
    return str(version)


def _resolve_version(spec: VersionSpec) -> ssl.TLSVersion:
    """Resolve a TLS version spec to an ``ssl.TLSVersion`` member.

    Args:
        spec: An ``ssl.TLSVersion`` member or a string alias
            (e.g. "TLSv1_2", "tls1.2", "TLSv1").

    Returns:
        The corresponding ``ssl.TLSVersion`` member.

    Raises:
        ValueError: If the spec does not name a known TLS version.
    """
    if isinstance(spec, ssl.TLSVersion):
        return spec
    key = str(spec).strip().lower()
    if key in VERSION_ALIASES:
        return VERSION_ALIASES[key]
    raise ValueError(f"unknown TLS version: {spec!r}")


def _resolve_versions(specs: Sequence[VersionSpec]) -> list[ssl.TLSVersion]:
    """Resolve a list of TLS version specs, raising for unknown names.

    Raises:
        ValueError: If any spec does not name a known TLS version.
    """
    resolved: list[ssl.TLSVersion] = []
    unknown: list[str] = []
    for spec in specs:
        try:
            resolved.append(_resolve_version(spec))
        except ValueError:
            unknown.append(str(spec))
    if unknown:
        valid = ", ".join(version.name for version in TLS_VERSIONS)
        raise ValueError(
            f"Unknown TLS versions: {', '.join(unknown)}. Valid versions: {valid}"
        )
    return resolved


def _validate_ciphers(ciphers: list[str]) -> list[str]:
    """Validate cipher suite names, raising for unknown names.

    Raises:
        ValueError: If any cipher does not name a known cipher suite.
    """
    if not ciphers:
        return list(ciphers)
    valid_ciphers = set(COMMON_CIPHERS)
    unknown: list[str] = []
    normalized: list[str] = []
    for cipher in ciphers:
        cipher_stripped = str(cipher).strip()
        if not cipher_stripped:
            continue
        if cipher_stripped not in valid_ciphers:
            unknown.append(cipher_stripped)
        normalized.append(cipher_stripped)
    if unknown:
        valid = ", ".join(COMMON_CIPHERS)
        raise ValueError(
            f"Unknown ciphers: {', '.join(sorted(set(unknown)))}. Valid ciphers: {valid}"
        )
    return normalized


def _build_context(
    version: ssl.TLSVersion | None = None,
    cipher: str | None = None,
) -> ssl.SSLContext:
    """Build an SSL context pinned to an optional version and/or cipher.

    Args:
        version: TLS version to pin (min and max), or None for any.
        cipher: OpenSSL cipher string to restrict to, or None for defaults.

    Returns:
        An SSL context with certificate verification disabled.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    if version is not None:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                category=DeprecationWarning,
                message="ssl.TLSVersion.TLSv1 is deprecated",
            )
            warnings.filterwarnings(
                "ignore",
                category=DeprecationWarning,
                message="ssl.TLSVersion.TLSv1_1 is deprecated",
            )
            context.minimum_version = version
            context.maximum_version = version
    if cipher is not None:
        context.set_ciphers(cipher)
    return context


def _probe(host: str, port: int, context: ssl.SSLContext, timeout: float) -> tuple[str | None, str | None]:
    """Perform a TLS handshake with the given context.

    Args:
        host: Target hostname or IP address.
        port: Target port.
        context: SSL context to use for the handshake.
        timeout: Connection and handshake timeout in seconds.

    Returns:
        Tuple of (negotiated_cipher_name, negotiated_protocol), either of
        which may be None when the server does not report them.

    Raises:
        ssl.SSLError: When the handshake fails.
        OSError: When the connection cannot be established.
    """
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        with context.wrap_socket(sock, server_hostname=host) as ssock:
            cipher = ssock.cipher()
            if cipher:
                return cipher[0], cipher[1]
            return None, None


def _truncate(message: str, limit: int = ERROR_MAX_LENGTH) -> str:
    """Truncate an error message to a bounded length."""
    if len(message) <= limit:
        return message
    return message[: limit - 3] + "..."


def probe_version(
    host: str,
    port: int,
    version: VersionSpec,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, object]:
    """Test whether a single TLS protocol version is supported.

    Args:
        host: Target hostname or IP address.
        port: Target port.
        version: TLS version to test (string alias or ``ssl.TLSVersion``).
        timeout: Connection timeout in seconds.

    Returns:
        Result dict with version name, supported flag, negotiated
        cipher/protocol, and any error encountered.
    """
    entry: dict[str, object] = {
        "version": _version_name(version),
        "supported": False,
        "error": None,
        "negotiated_cipher": None,
        "negotiated_protocol": None,
    }
    try:
        resolved = _resolve_version(version)
        context = _build_context(version=resolved)
        cipher_name, protocol = _probe(host, port, context, timeout)
        entry["supported"] = True
        entry["negotiated_cipher"] = cipher_name
        entry["negotiated_protocol"] = protocol
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        entry["error"] = _truncate(str(exc))
    return entry


def probe_cipher(
    host: str,
    port: int,
    cipher: str,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, object]:
    """Test whether a single cipher suite is supported.

    Args:
        host: Target hostname or IP address.
        port: Target port.
        cipher: OpenSSL cipher suite name (e.g. "AES128-GCM-SHA256").
        timeout: Connection timeout in seconds.

    Returns:
        Result dict with cipher name, supported flag, negotiated
        protocol version, and any error encountered.
    """
    entry: dict[str, object] = {
        "cipher": cipher,
        "supported": False,
        "error": None,
        "negotiated_version": None,
    }
    try:
        context = _build_context(cipher=cipher)
        _, protocol = _probe(host, port, context, timeout)
        entry["supported"] = True
        entry["negotiated_version"] = protocol
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        entry["error"] = _truncate(str(exc))
    return entry


def _version_sort_key(name: str) -> int:
    """Sort key preserving the canonical TLS version order."""
    names = [version.name for version in TLS_VERSIONS]
    return names.index(name) if name in names else len(names)


def _cipher_sort_key(name: str) -> int:
    """Sort key preserving the default cipher list order."""
    return COMMON_CIPHERS.index(name) if name in COMMON_CIPHERS else len(COMMON_CIPHERS)


def enumerate_tls(
    host: str,
    port: int = DEFAULT_PORT,
    timeout: float = DEFAULT_TIMEOUT,
    versions: list[VersionSpec] | None = None,
    ciphers: list[str] | None = None,
    max_workers: int = DEFAULT_WORKERS,
) -> dict[str, object]:
    """Enumerate supported TLS protocol versions and cipher suites.

    Args:
        host: Target hostname or IP address.
        port: TLS port (default: 443).
        timeout: Connection timeout in seconds.
        versions: TLS versions to test. If None, uses TLS_VERSIONS.
        ciphers: Cipher suites to test. If None, uses COMMON_CIPHERS.
        max_workers: Maximum number of concurrent probes.

    Returns:
        Structured results with per-version and per-cipher probe results,
        supported version/cipher summaries, and security notes.
    """
    # A hostile versions/ciphers argument (non-iterable, or a list carrying
    # non-string entries) must not crash enumeration; invalid entries are
    # ignored, mirroring ethscan.dns.run_dns and ethscan.resolve.run_resolve.
    # Deduplicate while preserving order of first appearance (on canonical names).
    def _dedupe_preserve_order(items: list[T]) -> list[T]:
        seen: set[T] = set()
        out: list[T] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    resolved_versions: list[ssl.TLSVersion]
    if versions is None:
        resolved_versions = list(TLS_VERSIONS)
    else:
        # A hostile versions argument (a non-iterable, or a list carrying
        # non-string/non-TLSVersion entries or unknown string names) must not
        # crash enumeration; such entries are ignored and dropped. Invalid
        # entries are filtered out instead of reported, mirroring
        # ethscan.dns.run_dns and ethscan.resolve.run_resolve.
        version_specs: list[VersionSpec] = [
            v
            for v in (versions if isinstance(versions, (list, tuple)) else [])
            if isinstance(v, (str, ssl.TLSVersion))
            and (not isinstance(v, str) or v.strip())
        ]
        collected: list[ssl.TLSVersion] = []
        for spec in version_specs:
            try:
                collected.append(_resolve_version(spec))
            except ValueError:
                continue
        resolved_versions = _dedupe_preserve_order(collected)
    cipher_list: list[str]
    if ciphers is None:
        cipher_list = list(COMMON_CIPHERS)
    else:
        # Hostile non-string entries and unknown cipher strings are ignored;
        # invalid entries are dropped instead of reported.
        cipher_specs = [
            c
            for c in (ciphers if isinstance(ciphers, (list, tuple)) else [])
            if isinstance(c, str)
        ]
        valid_ciphers = set(COMMON_CIPHERS)
        collected_ciphers: list[str] = []
        for cipher in cipher_specs:
            cipher_stripped = cipher.strip()
            if not cipher_stripped or cipher_stripped not in valid_ciphers:
                continue
            collected_ciphers.append(cipher_stripped)
        cipher_list = _dedupe_preserve_order(collected_ciphers)

    version_results: list[dict[str, object]] = []
    cipher_results: list[dict[str, object]] = []

    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError, OverflowError):
        max_workers = DEFAULT_WORKERS
    max_workers = max(1, min(MAX_WORKERS, max_workers))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        version_futures = {
            executor.submit(probe_version, host, port, version, timeout): version
            for version in resolved_versions
        }
        for future in as_completed(version_futures):
            version_results.append(future.result())
        version_results.sort(key=lambda r: _version_sort_key(str(r["version"])))

        cipher_futures = {
            executor.submit(probe_cipher, host, port, cipher, timeout): cipher
            for cipher in cipher_list
        }
        for future in as_completed(cipher_futures):
            cipher_results.append(future.result())
        cipher_results.sort(key=lambda r: _cipher_sort_key(str(r["cipher"])))

    supported_versions = [
        str(result["version"]) for result in version_results if result["supported"]
    ]
    supported_ciphers = [
        str(result["cipher"]) for result in cipher_results if result["supported"]
    ]

    notes: list[str] = []
    for name in supported_versions:
        if name in OBSOLETE_VERSIONS:
            notes.append(f"Obsolete protocol version supported: {name}")
    if supported_versions and not supported_ciphers:
        notes.append("Protocol versions supported but no tested cipher succeeded")

    return {
        "target": host,
        "host": host,
        "port": port,
        "timeout": timeout,
        "versions_tested": len(version_results),
        "ciphers_tested": len(cipher_results),
        "versions": version_results,
        "ciphers": cipher_results,
        "supported_versions": supported_versions,
        "supported_ciphers": supported_ciphers,
        "supported_version_count": len(supported_versions),
        "supported_cipher_count": len(supported_ciphers),
        "notes": notes,
    }


def run_tls(
    target: str,
    port: int = DEFAULT_PORT,
    timeout: float = DEFAULT_TIMEOUT,
    versions: list[VersionSpec] | None = None,
    ciphers: list[str] | None = None,
    max_workers: int = DEFAULT_WORKERS,
) -> dict[str, object]:
    """Enumerate supported TLS protocol versions and cipher suites for ``target``.

    Args:
        target: Hostname or URL (e.g. example.com or https://example.com).
        port: TLS port (default: 443).
        timeout: Connection timeout in seconds.
        versions: TLS versions to test. If None, uses TLS_VERSIONS.
        ciphers: Cipher suites to test. If None, uses COMMON_CIPHERS.
        max_workers: Maximum number of concurrent probes.

    Returns:
        Structured results with target, host, port, and enumeration data.

    Raises:
        ValueError: If an unknown TLS version name or cipher suite is provided.
    """
    host = _normalize_host(target)
    # Validate strictly before enumerating: an unknown version or cipher is an
    # unusable option value, so run_tls raises (the CLI turns this into a usage
    # error). enumerate_tls itself stays lenient and drops invalid entries for
    # direct/library callers.
    if versions is not None:
        _resolve_versions(versions)
    if ciphers is not None:
        _validate_ciphers(ciphers)
    data = enumerate_tls(
        host,
        port=port,
        timeout=timeout,
        versions=versions,
        ciphers=ciphers,
        max_workers=max_workers,
    )
    data["host"] = host
    data["target"] = target
    return data


def format_tls_report_json(data: dict[str, object]) -> str:
    """Format TLS enumeration results as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_tls_report_markdown(data: dict[str, object]) -> str:
    """Format TLS enumeration results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan TLS Enumeration Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Port:** {data.get('port', '')}")
    lines.append(f"- **Versions Tested:** {data.get('versions_tested', 0)}")
    lines.append(f"- **Ciphers Tested:** {data.get('ciphers_tested', 0)}")
    supported_versions = data.get("supported_versions") or []
    if not isinstance(supported_versions, list):
        supported_versions = []
    lines.append(
        f"- **Supported Versions:** "
        f"{', '.join(str(v) for v in supported_versions) if supported_versions else 'None'}"
    )
    lines.append(f"- **Supported Ciphers:** {data.get('supported_cipher_count', 0)}")
    lines.append("")

    notes = data.get("notes") or []
    if not isinstance(notes, list):
        notes = []
    if notes:
        lines.append("## Findings")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    lines.append("## Protocol Versions")
    versions = data.get("versions") or []
    if not isinstance(versions, list):
        versions = []
    if versions:
        lines.append("| Version | Supported | Negotiated Cipher | Negotiated Protocol | Error |")
        lines.append("|---------|-----------|-------------------|---------------------|-------|")
        for result in versions:
            if not isinstance(result, dict):
                continue
            supported = "Yes" if result.get("supported") else "No"
            cipher_name = result.get("negotiated_cipher") or ""
            protocol = result.get("negotiated_protocol") or ""
            error = str(result.get("error") or "").replace("|", "\\|")
            error = _truncate(error, 60)
            lines.append(
                f"| {result.get('version')} | {supported} | {cipher_name} | {protocol} | {error} |"
            )
    else:
        lines.append("*No protocol versions tested.*")
    lines.append("")

    lines.append("## Cipher Suites")
    ciphers = data.get("ciphers") or []
    if not isinstance(ciphers, list):
        ciphers = []
    if ciphers:
        lines.append("| Cipher | Supported | Negotiated Version | Error |")
        lines.append("|--------|-----------|--------------------|-------|")
        for result in ciphers:
            if not isinstance(result, dict):
                continue
            supported = "Yes" if result.get("supported") else "No"
            protocol = result.get("negotiated_version") or ""
            error = str(result.get("error") or "").replace("|", "\\|")
            error = _truncate(error, 60)
            lines.append(f"| {result.get('cipher')} | {supported} | {protocol} | {error} |")
    else:
        lines.append("*No cipher suites tested.*")
    lines.append("")

    return "\n".join(lines)


def format_tls_report_csv(data: dict[str, object]) -> str:
    """Format TLS results as CSV."""
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([
        "target",
        "host",
        "port",
        "probe_type",
        "probe",
        "supported",
        "negotiated",
        "error",
    ])
    target = data.get("target", "")
    host = data.get("host", "")
    port = data.get("port", "")
    versions_list = data.get("versions") or []
    if not isinstance(versions_list, list):
        versions_list = []
    for result in versions_list:
        if not isinstance(result, dict):
            continue
        writer.writerow([
            target,
            host,
            port,
            "version",
            result.get("version", ""),
            "true" if result.get("supported") else "false",
            result.get("negotiated_cipher") or result.get("negotiated_protocol") or "",
            result.get("error") or "",
        ])
    ciphers_list = data.get("ciphers") or []
    if not isinstance(ciphers_list, list):
        ciphers_list = []
    for result in ciphers_list:
        if not isinstance(result, dict):
            continue
        writer.writerow([
            target,
            host,
            port,
            "cipher",
            result.get("cipher", ""),
            "true" if result.get("supported") else "false",
            result.get("negotiated_version") or "",
            result.get("error") or "",
        ])

    notes = data.get("notes")
    if isinstance(notes, list) and notes:
        writer.writerow([])
        writer.writerow(["finding"])
        for note in notes:
            writer.writerow([note])

    return output.getvalue().rstrip("\r\n")
