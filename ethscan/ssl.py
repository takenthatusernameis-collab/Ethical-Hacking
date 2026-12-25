"""SSL/TLS certificate inspection module for ethscan."""
from __future__ import annotations

import contextlib
from ethscan.fileio import csv_writer
import io
import json
import socket
import ssl
from typing import Any

from ethscan.target import normalize_host

DEFAULT_PORT = 443
DEFAULT_TIMEOUT = 5.0


def _normalize_host(target: str) -> str:
    """Extract a bare hostname from a target that may be a URL or host.

    Args:
        target: Bare host (e.g. example.com) or URL (e.g. https://example.com/path).

    Returns:
        Lowercased hostname without scheme, path, or port.
    """
    return normalize_host(target)


def _rdn_to_str(rdn: dict[str, str]) -> str:
    """Render an RDN dict as a comma-separated string."""
    parts = []
    for key, value in rdn.items():
        parts.append(f"{key}={value}")
    return ", ".join(parts)


def _estimate_key_size(public_key_info: dict[str, Any] | None) -> int | None:
    """Best-effort estimate of the public key size in bits."""
    try:
        if isinstance(public_key_info, dict):
            bits = public_key_info.get("bits")
            if bits:
                return int(bits)
            size = public_key_info.get("size")
            if size:
                return int(size) * 8
    except (TypeError, ValueError):
        return None
    else:
        return None


def _parse_cert(cert: object) -> dict[str, Any]:
    """Parse a dict-form certificate into a structured dictionary.

    Args:
        cert: Certificate dict as returned by ``SSLSocket.getpeercert()``.

    Returns:
        Structured certificate data: subject, issuer, SANs, validity dates,
        signature algorithm, and key size.
    """
    if not isinstance(cert, dict):
        cert = {}

    subject_dict = {}
    subject_items = cert.get("subject")
    if not isinstance(subject_items, (tuple, list)):
        subject_items = ()
    for item in subject_items:
        if isinstance(item, tuple) and len(item) >= 1 and isinstance(item[0], tuple):
            with contextlib.suppress(Exception):  # pragma: no cover - defensive
                subject_dict[item[0][0]] = item[0][1]
        elif isinstance(item, tuple) and len(item) == 2:
            with contextlib.suppress(Exception):  # pragma: no cover - defensive
                subject_dict[item[0]] = item[1]

    issuer_dict = {}
    issuer_items = cert.get("issuer")
    if not isinstance(issuer_items, (tuple, list)):
        issuer_items = ()
    for item in issuer_items:
        if isinstance(item, tuple) and len(item) >= 1 and isinstance(item[0], tuple):
            with contextlib.suppress(Exception):  # pragma: no cover - defensive
                issuer_dict[item[0][0]] = item[0][1]
        elif isinstance(item, tuple) and len(item) == 2:
            with contextlib.suppress(Exception):  # pragma: no cover - defensive
                issuer_dict[item[0]] = item[1]

    subject = subject_dict.get("commonName") or _rdn_to_str(subject_dict) or None
    issuer = issuer_dict.get("commonName") or _rdn_to_str(issuer_dict) or None

    san_list = []
    san_items = cert.get("subjectAltName")
    if not isinstance(san_items, (tuple, list)):
        san_items = ()
    for ext in san_items:
        if isinstance(ext, tuple) and len(ext) == 2 and ext[0] == "DNS":
            san_list.append(ext[1])

    not_before = cert.get("notBefore")
    not_after = cert.get("notAfter")

    signature_algorithm = cert.get("signatureAlgorithm")
    if signature_algorithm and isinstance(signature_algorithm, tuple):
        signature_algorithm = signature_algorithm[0] if signature_algorithm else None

    key_size = _estimate_key_size(cert.get("publicKeyInfo"))

    return {
        "subject": subject,
        "subject_dict": subject_dict,
        "issuer": issuer,
        "issuer_dict": issuer_dict,
        "sans": sorted(set(san_list)),
        "not_before": not_before,
        "not_after": not_after,
        "signature_algorithm": signature_algorithm,
        "key_size": key_size,
    }


def _wrap_socket(context: ssl.SSLContext, host: str, port: int, timeout: float) -> tuple[socket.socket, dict[str, Any] | None, int]:
    """Wrap a TCP connection with the given SSL context and return the socket.

    Args:
        context: SSL context to use.
        host: Target hostname.
        port: Target port.
        timeout: Connection timeout in seconds.

    Returns:
        Tuple of (wrapped_socket, cert_dict_or_None).
    """
    with socket.create_connection((host, port), timeout=timeout) as sock, context.wrap_socket(sock, server_hostname=host) as ssock:
        cert = _decode_cert(ssock)
        chain = _get_chain(ssock)
        return ssock, cert, len(chain) if chain else 0


def _decode_cert(ssock: ssl.SSLSocket) -> dict[str, Any]:
    """Decode the peer certificate from an SSL socket into a dict.

    Falls back to ``getpeercert()`` when DER decoding is unavailable.
    """
    cert_bin = ssock.getpeercert(True)
    if cert_bin:
        pem = ssl.DER_cert_to_PEM_cert(cert_bin)
        import os
        import tempfile

        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".pem") as handle:
            handle.write(pem)
            cert_path = handle.name
        try:
            # Try internal API if available (not guaranteed across Python versions)
            ssl_mod = getattr(ssl, "_ssl", None)
            if ssl_mod is not None and hasattr(ssl_mod, "_test_decode_cert"):
                return ssl_mod._test_decode_cert(cert_path)  # type: ignore[no-any-return]
            # Fallback to parsing via standard library if possible
            try:
                return ssl._ssl._test_decode_cert(cert_path)  # type: ignore[attr-defined,no-any-return]
            except Exception:  # noqa: BLE001 -- defensive fallback for a private C API
                return ssock.getpeercert() or {}
        except (ValueError, OSError, ssl.SSLError):
            return ssock.getpeercert() or {}
        finally:
            os.unlink(cert_path)
    return ssock.getpeercert() or {}


def _get_chain(ssock: ssl.SSLSocket) -> list[Any]:
    """Return the verified certificate chain if available, else an empty list."""
    for method_name in ("get_verified_chain", "get_unverified_chain"):
        method = getattr(ssock, method_name, None)
        if method is not None:
            with contextlib.suppress(Exception):  # pragma: no cover - defensive
                chain = method()
                if chain:
                    return chain  # type: ignore[no-any-return]
    return []


def _build_context(verify: bool) -> ssl.SSLContext:
    """Build an SSL context, optionally skipping certificate verification."""
    if verify:
        return ssl.create_default_context()
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def inspect_certificate(
    host: str,
    port: int = DEFAULT_PORT,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Connect to ``host``:``port`` over TLS and inspect the certificate.

    Args:
        host: Target hostname or IP address.
        port: TLS port (default: 443).
        timeout: Connection timeout in seconds.

    Returns:
        Structured results with target, port, parsed certificate fields,
        chain length, validity status, and any error encountered. ``valid``
        is False when chain verification failed, even if the certificate
        dates are in the future.
    """
    result: dict[str, Any] = {
        "target": host,
        "port": port,
        "timeout": timeout,
        "error": None,
        "chain_length": 0,
        "cert": None,
        "valid": False,
        "days_remaining": None,
    }

    verified = False
    try:
        # First attempt: verify the certificate chain.
        context = _build_context(verify=True)
        try:
            _, cert, chain_length = _wrap_socket(context, host, port, timeout)
            result["chain_length"] = chain_length
            verified = True
        except ssl.SSLError as exc:
            # Verification failed; retry without verification to still inspect the cert.
            result["error"] = str(exc)
            context = _build_context(verify=False)
            try:
                _, cert, _ = _wrap_socket(context, host, port, timeout)
            except ssl.SSLError as exc:
                result["error"] = str(exc)
                return result
            except (OSError, ValueError, RuntimeError) as exc:
                result["error"] = str(exc)
                return result
            except Exception as exc:  # noqa: BLE001 - transport can raise any type
                result["error"] = str(exc)
                return result

        if cert:
            result["cert"] = _parse_cert(cert)
            not_before = cert.get("notBefore")
            not_after = cert.get("notAfter")
            if not_after:
                from datetime import datetime, timezone

                try:
                    expiry = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z")
                    now_utc = datetime.now(timezone.utc)
                    expiry_tz = expiry.replace(tzinfo=timezone.utc)
                    result["days_remaining"] = (expiry_tz - now_utc).days
                    result["valid"] = expiry_tz > now_utc
                except (ValueError, TypeError):
                    result["valid"] = False
            if result["valid"] and not_before:
                from datetime import datetime, timezone

                try:
                    valid_from = datetime.strptime(
                        not_before, "%b %d %H:%M:%S %Y %Z"
                    )
                    now_utc = datetime.now(timezone.utc)
                    valid_from_tz = valid_from.replace(tzinfo=timezone.utc)
                    result["valid"] = valid_from_tz <= now_utc
                except (ValueError, TypeError):
                    result["valid"] = False
            if not verified:
                # The chain was not verified; report the certificate metadata
                # but never claim the certificate is valid.
                result["valid"] = False
    except (ssl.SSLError, OSError, ValueError, RuntimeError) as exc:
        result["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001 - transport can raise any type
        result["error"] = str(exc)
    return result


def run_ssl(
    target: str,
    port: int = DEFAULT_PORT,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Inspect the SSL/TLS certificate for ``target``.

    Args:
        target: Hostname or URL (e.g. example.com or https://example.com).
        port: TLS port (default: 443).
        timeout: Connection timeout in seconds.

    Returns:
        Structured results with target, host, port, and certificate data.
    """
    host = _normalize_host(target)
    data = inspect_certificate(host, port=port, timeout=timeout)
    data["host"] = host
    data["target"] = target
    return data


def format_ssl_report_json(data: object) -> str:
    """Format SSL results as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_ssl_report_markdown(data: object) -> str:
    """Format SSL results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan SSL/TLS Certificate Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Port:** {data.get('port', '')}")
    lines.append("")

    if data.get("error"):
        lines.append(f"- **Error:** {data.get('error')}")
        lines.append("")

    cert = data.get("cert") or {}
    if not isinstance(cert, dict):
        cert = {}
    if cert:
        lines.append("## Certificate")
        lines.append(f"- **Valid:** {'Yes' if data.get('valid') else 'No'}")
        if cert.get("subject"):
            lines.append(f"- **Subject:** {cert['subject']}")
        if cert.get("issuer"):
            lines.append(f"- **Issuer:** {cert['issuer']}")
        if cert.get("not_before"):
            lines.append(f"- **Not Before:** {cert['not_before']}")
        if cert.get("not_after"):
            lines.append(f"- **Not After:** {cert['not_after']}")
        if cert.get("signature_algorithm"):
            lines.append(f"- **Signature Algorithm:** {cert['signature_algorithm']}")
        if cert.get("key_size"):
            lines.append(f"- **Key Size:** {cert['key_size']} bits")
        sans = cert.get("sans")
        if isinstance(sans, list) and sans:
            lines.append("- **Subject Alternative Names:**")
            for san in sans:
                lines.append(f"  - {san}")
        lines.append(f"- **Chain Length:** {data.get('chain_length', 0)}")
        lines.append("")
    elif not data.get("error"):
        lines.append("## Certificate")
        lines.append("*No certificate retrieved.*")
        lines.append("")

    return "\n".join(lines)


def format_ssl_report_csv(data: object) -> str:
    """Format SSL results as CSV."""
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    cert = data.get("cert") or {}
    if not isinstance(cert, dict):
        cert = {}
    writer.writerow(["field", "value"])
    writer.writerow(["target", data.get("target", "")])
    writer.writerow(["host", data.get("host", "")])
    writer.writerow(["port", data.get("port", "")])
    writer.writerow(["timeout", data.get("timeout", "")])
    writer.writerow(["error", data.get("error") or ""])
    writer.writerow(["chain_length", data.get("chain_length", 0)])
    writer.writerow(["valid", "true" if data.get("valid") else "false"])
    writer.writerow(["days_remaining", data.get("days_remaining") or ""])
    writer.writerow(["subject", cert.get("subject") or ""])
    writer.writerow(["issuer", cert.get("issuer") or ""])
    writer.writerow(["not_before", cert.get("not_before") or ""])
    writer.writerow(["not_after", cert.get("not_after") or ""])
    writer.writerow(["signature_algorithm", cert.get("signature_algorithm") or ""])
    writer.writerow(["key_size", cert.get("key_size") or ""])
    sans = cert.get("sans")
    if not isinstance(sans, list):
        sans = []
    writer.writerow(["sans", ";".join(str(x) for x in sans)])
    return output.getvalue().rstrip("\r\n")