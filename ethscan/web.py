"""Web application security checks for ethscan."""
from __future__ import annotations

import contextlib
from ethscan.fileio import csv_writer
import http.client
import io
import json
import re
import socket
import ssl
import urllib.error
import urllib.request
from typing import Any, cast
from urllib.parse import SplitResult

from ethscan.target import (
    TargetSpecError,
    check_target_host,
    check_target_path,
    ensure_http_url,
    parse_url,
    strip_userinfo,
    url_port,
)

# Recommended security headers and their importance.
SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": "Mitigates XSS and injection attacks.",
    "X-Content-Type-Options": "Prevents MIME type sniffing.",
    "X-Frame-Options": "Prevents clickjacking.",
    "Strict-Transport-Security": "Enforces HTTPS connections.",
    "Referrer-Policy": "Controls referrer information leakage.",
    "Permissions-Policy": "Restricts browser feature access.",
    "X-XSS-Protection": "Enables browser XSS filter (legacy).",
}

# Headers whose presence may indicate information disclosure.
INFO_DISCLOSURE_HEADERS: dict[str, str] = {
    "Server": "Reveals server software version.",
    "X-Powered-By": "Reveals technology stack.",
    "X-ASPNET-Version": "Reveals ASP.NET version.",
    "X-ASPNET-Mvc-Version": "Reveals ASP.NET MVC version.",
}


# Known web server identifiers and the minimum major version still in
# support. Versions whose major component is below the server's minimum
# supported major version are treated as out of support.
_WEB_SERVER_VERSIONS: list[tuple[str, int]] = [
    ("Apache", 2),
    ("nginx", 1),
    ("lighttpd", 1),
    ("IIS", 10),
    ("Microsoft-IIS", 10),
]

_WEB_SERVER_VERSION_RE = re.compile(
    r"\b(" + "|".join(name for name, _ in _WEB_SERVER_VERSIONS) + r")"
    r"(?:/|\s+)(\d+(?:\.\d+){0,2})",
    re.IGNORECASE,
)


def _assess_web_server_version(server_header: str | None) -> list[str]:
    """Assess the Server header and return version-related findings."""
    findings: list[str] = []
    if not isinstance(server_header, str):
        return findings
    if not server_header:
        return findings
    match = _WEB_SERVER_VERSION_RE.search(server_header)
    if not match:
        return findings
    server_name, version = match.group(1), match.group(2)
    try:
        major = int(version.split(".")[0])
    except (ValueError, IndexError):  # pragma: no cover - defensive
        return findings
    findings.append(f"Web server version: {version}")
    name_lower = server_name.lower().replace("-", "")
    if name_lower == "microsoftiis":
        name_lower = "iis"
    if name_lower == "apache" and major < 2:
        findings.append(
            f"Old web server version detected (version {version}; "
            "out of support, may lack security updates)"
        )
        return findings
    if name_lower == "nginx" and major < 1:
        findings.append(
            f"Old web server version detected (version {version}; "
            "out of support, may lack security updates)"
        )
        return findings
    if name_lower == "lighttpd" and major < 1:
        findings.append(
            f"Old web server version detected (version {version}; "
            "out of support, may lack security updates)"
        )
        return findings
    if name_lower == "iis" and major < 10:
        findings.append(
            f"Old web server version detected (version {version}; "
            "out of support, may lack security updates)"
        )
        return findings
    return findings


class FetchedHeaders(dict[str, str]):
    """The headers of a target, and the reason the fetch failed.

    The headers stay a plain mapping of lowercase names to values, so every
    caller that treats them as a dict keeps working. ``error`` holds the
    reason the fetch failed and is ``None`` when the fetch worked.
    ``status`` holds the HTTP status code of the response (``response.status``
    on success, ``exc.code`` on an ``HTTPError``) and is ``None`` when no
    response was received (transport failures, malformed status lines).
    """

    error: str | None
    status: int | None

    def __init__(
        self, *args: Any, error: str | None = None, status: int | None = None, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self.error = error
        self.status = status


def _parse_url(target: str) -> tuple[str, int, bool]:
    """Parse a target URL into host, port, and secure flag.

    Args:
        target: URL like ``https://example.com`` or ``http://example.com:8080``.

    Returns:
        Tuple of (host, port, is_secure).

        Raises:
            TargetSpecError: If the target carries an unusable host or port,
                or if ``target`` is not a string.
    """
    if not isinstance(target, str):
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    check_target_host(normalized)
    check_target_path(normalized)
    parsed = parse_url(normalized)
    host = parsed.hostname or ""
    if not host:
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    scheme = parsed.scheme.lower()
    if scheme == "https":
        is_secure = True
        port = url_port(cast("SplitResult", parsed))
        if port is None:
            port = 443
    else:
        is_secure = False
        port = url_port(cast("SplitResult", parsed))
        if port is None:
            port = 80
    return host, port, is_secure


def fetch_headers(target: str, timeout: float = 5.0) -> FetchedHeaders:
    """Fetch HTTP response headers from ``target``.

    The userinfo of the target is dropped before the request is made:
    ``urllib.request`` would keep it in the host it connects to, and
    ``http.client`` would read the text after the last colon of that host
    as the port. The request is built from the parsed URL so that an
    unbracketed IPv6 literal is bracketed before it reaches
    ``urllib``/``http.client``.

    Args:
        target: URL to request.
        timeout: Connection timeout in seconds.

    Returns:
        Dictionary of lowercase header names to values. A target that cannot
        be reached has no headers; the reason is in ``error``. ``status`` is
        the HTTP status code of the response (on success and on ``HTTPError``)
        and is ``None`` when no response was received.

    Raises:
        TargetSpecError: If ``target`` is not an ``http`` or ``https`` URL.
            Other schemes (for example ``file:``) are rejected so a web
            target cannot be turned into a local file read.
    """
    parsed = ensure_http_url(target)
    try:
        request = urllib.request.Request(
            strip_userinfo(parsed.geturl()), method="HEAD"
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return FetchedHeaders(
                {key.lower(): value for key, value in response.headers.items()},
                status=response.status,
            )
    except urllib.error.HTTPError as exc:
        # HTTPError still carries headers. Record the status code so callers
        # can distinguish a 4xx/5xx response (headers were received) from a
        # transport failure (no response); the error stays ``None`` because a
        # response was obtained, matching how fuzz_path records exc.code.
        try:
            return FetchedHeaders(
                {key.lower(): value for key, value in exc.headers.items()},
                status=exc.code,
            )
        except Exception:  # noqa: BLE001 - HTTPError.headers may raise arbitrarily
            return FetchedHeaders(status=exc.code)
    except http.client.HTTPException as exc:
        # ``http.client.BadStatusLine`` (a server that answers with a
        # malformed status line) derives from ``HTTPException`` and not from
        # ``OSError`` or ``ValueError``, so it escapes the ``except`` below.
        # A server that cannot answer is a failed probe, not a crash.
        return FetchedHeaders(error=f"header fetch failed: {exc}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return FetchedHeaders(error=f"header fetch failed: {exc}")
    except Exception as exc:  # noqa: BLE001 - urlopen can raise any failure
        # A transport failure of a type the guard does not name (a custom
        # opener that raises its own error, for instance) must not take the
        # command down either: it is a failed probe, not a crash.
        return FetchedHeaders(error=f"header fetch failed: {exc}")


def check_security_headers(headers: dict[str, str]) -> dict[str, object]:
    """Check which recommended security headers are present or missing.

    Args:
        headers: Response headers (lowercase keys).

    Returns:
        Dict with ``present``, ``missing``, and ``total`` counts.
    """
    present: list[str] = []
    missing: list[str] = []
    for header in SECURITY_HEADERS:
        if header.lower() in headers:
            present.append(header)
        else:
            missing.append(header)
    return {
        "present": present,
        "missing": missing,
        "total": len(SECURITY_HEADERS),
        "present_count": len(present),
        "missing_count": len(missing),
    }


def check_information_disclosure(headers: dict[str, str]) -> list[dict[str, str]]:
    """Detect headers that may leak server technology information.

    Args:
        headers: Response headers (lowercase keys).

    Returns:
        List of findings, each with ``header``, ``value``, and ``description``.
    """
    findings: list[dict[str, str]] = []
    for header, description in INFO_DISCLOSURE_HEADERS.items():
        if header.lower() in headers:
            findings.append(
                {
                    "header": header,
                    "value": headers[header.lower()],
                    "description": description,
                }
            )
    return findings


def check_ssl_configuration(host: str, port: int = 443, timeout: float = 5.0) -> dict[str, object]:
    """Check SSL/TLS certificate validity for ``host``.

    Args:
        host: Target hostname.
        port: TLS port (default 443).
        timeout: Connection timeout in seconds.

    Returns:
        Dict with ``valid``, ``subject``, ``issuer``, ``not_after``,
        ``days_remaining``, ``error`` (if any), and ``chain_length``.
    """
    result: dict[str, object] = {
        "valid": False,
        "subject": None,
        "issuer": None,
        "not_after": None,
        "days_remaining": None,
        "error": None,
        "chain_length": 0,
    }
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout) as sock, context.wrap_socket(sock, server_hostname=host) as ssock:
                cert = None
                # Try to get cert in a mock-friendly way
                try:
                    cert_bin = ssock.getpeercert(True)
                    if isinstance(cert_bin, dict):
                        cert = cert_bin
                    elif isinstance(cert_bin, bytes):
                        try:
                            pem = ssl.DER_cert_to_PEM_cert(cert_bin)
                            import os
                            import tempfile
                            with tempfile.NamedTemporaryFile("w", delete=False, suffix=".pem") as handle:
                                handle.write(pem)
                                cert_path = handle.name
                            try:
                                cert = cast(Any, ssl)._ssl._test_decode_cert(cert_path)
                            finally:
                                with contextlib.suppress(Exception):
                                    os.unlink(cert_path)
                        except Exception:  # noqa: BLE001 - DER/PEM decode helpers may raise arbitrarily
                            cert = ssock.getpeercert()
                    else:
                        cert = ssock.getpeercert()
                except Exception:  # noqa: BLE001 - getpeercert may raise arbitrarily
                    try:
                        cert = ssock.getpeercert()
                    except Exception:  # noqa: BLE001 - getpeercert may raise arbitrarily
                        cert = None
                _chain = cast(Any, ssock).get_verified_chain() if hasattr(ssock, "get_verified_chain") else None
                result["chain_length"] = len(_chain) if _chain else 0
                if cert:
                    subject = dict(
                        item[0] for item in cert.get("subject", ()) if isinstance(item, tuple) and len(item) >= 2
                    )
                    issuer = dict(
                        item[0] for item in cert.get("issuer", ()) if isinstance(item, tuple) and len(item) >= 2
                    )
                    result["subject"] = subject.get("commonName") or subject or None
                    result["issuer"] = issuer.get("commonName") or issuer or None
                    not_before = cert.get("notBefore")
                    not_after = cert.get("notAfter")
                    result["not_after"] = not_after
                    if not_after:
                        from datetime import datetime, timezone
                        try:
                            expiry = datetime.strptime(cast(str, not_after), "%b %d %H:%M:%S %Y %Z")
                            now_utc = datetime.now(timezone.utc)
                            expiry_tz = expiry.replace(tzinfo=timezone.utc)
                            days_remaining = (expiry_tz - now_utc).days
                            result["days_remaining"] = days_remaining
                            result["valid"] = expiry_tz > now_utc
                        except (ValueError, TypeError):
                            result["valid"] = False
                    if result["valid"] and not_before:
                        from datetime import datetime, timezone
                        try:
                            valid_from = datetime.strptime(
                                cast(str, not_before), "%b %d %H:%M:%S %Y %Z"
                            )
                            now_utc = datetime.now(timezone.utc)
                            valid_from_tz = valid_from.replace(tzinfo=timezone.utc)
                            result["valid"] = valid_from_tz <= now_utc
                        except (ValueError, TypeError):
                            result["valid"] = False
    except Exception as exc:  # noqa: BLE001 - TLS/connection failures are heterogeneous
        result["error"] = str(exc)
    return result


def run_web_checks(target: str, checks: list[str], timeout: float = 5.0) -> dict[str, object]:
    """Run the requested web application security checks.

    Args:
        target: URL to check (e.g. ``https://example.com``).
        checks: List of check names: ``headers``, ``ssl``, ``info_disclosure``.
        timeout: Per-request timeout in seconds.

    Returns:
        Structured results keyed by check name.
    """
    host, port, is_secure = _parse_url(target)
    checks_list = [c for c in (checks if isinstance(checks, (list, tuple)) else []) if isinstance(c, str)]
    results: dict[str, object] = {
        "target": target,
        "host": host,
        "port": port,
        "secure": is_secure,
        "error": None,
    }
    headers: dict[str, str] = {}

    needs_headers = any(c in checks_list for c in ["headers", "info_disclosure", "security_headers"])
    if needs_headers:
        stripped = target.strip()
        url = stripped if "://" in stripped else ("https://" + stripped if is_secure else "http://" + stripped)
        fetched = fetch_headers(url, timeout=timeout)
        headers = dict(fetched)
        results["headers"] = headers
        # A caller that replaces ``fetch_headers`` may hand back a plain dict,
        # which carries no reason of its own.
        fetch_error = getattr(fetched, "error", None)
        if fetch_error:
            results["error"] = fetch_error
        fetch_status = getattr(fetched, "status", None)
        if fetch_status is not None:
            results["status"] = fetch_status

    if "headers" in checks_list or "security_headers" in checks_list:
        results["security_headers"] = check_security_headers(headers)

    if "info_disclosure" in checks_list:
        results["information_disclosure"] = check_information_disclosure(headers)

    if "ssl" in checks_list:
        if is_secure:
            results["ssl"] = check_ssl_configuration(host, port=port, timeout=timeout)
        else:
            results["ssl"] = {"error": "Target is not HTTPS", "valid": False}

    # Assess web server version from Server header
    findings_web = _assess_web_server_version(headers.get("server"))
    if findings_web:
        existing_findings = results.get("findings")
        if isinstance(existing_findings, list):  # pragma: no cover - defensive
            existing_findings.extend(findings_web)
        else:
            results["findings"] = list(findings_web)

    return results


def format_web_report_json(data: dict[str, object]) -> str:
    """Format web check results as JSON."""
    return json.dumps(data, indent=2, default=str)


def format_web_report_markdown(data: dict[str, object]) -> str:
    """Format web check results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan Web Security Report", ""]
    lines.append(f"- **Target:** {data.get('target', '')}")
    lines.append(f"- **Host:** {data.get('host', '')}")
    lines.append(f"- **Port:** {data.get('port', '')}")
    lines.append(f"- **HTTPS:** {'Yes' if data.get('secure') else 'No'}")
    if data.get("error"):
        lines.append(f"- **Error:** {data.get('error')}")
    status = data.get("status")
    if status is not None:
        lines.append(f"- **Status:** {status}")
    lines.append("")

    sh = data.get("security_headers")
    if isinstance(sh, dict):
        lines.append("## Security Headers")
        lines.append(f"- Present: {sh.get('present_count', 0)}/{sh.get('total', 0)}")
        present_list = sh.get("present")
        if isinstance(present_list, (list, tuple)) and present_list:
            lines.append("- Present headers:")
            for header in present_list:
                lines.append(f"  - `{header}`")
        missing_list = sh.get("missing")
        if isinstance(missing_list, (list, tuple)) and missing_list:
            lines.append("- Missing headers:")
            for header in missing_list:
                lines.append(f"  - `{header}`")
        lines.append("")

    findings = data.get("information_disclosure")
    if isinstance(findings, (list, tuple)):
        lines.append("## Information Disclosure")
        if findings:
            lines.append("| Header | Value | Description |")
            lines.append("|--------|-------|-------------|")
            for finding in findings:
                if isinstance(finding, dict):
                    lines.append(
                        f"| {finding.get('header', '')} | {finding.get('value', '')} | {finding.get('description', '')} |"
                    )
        else:
            lines.append("No information disclosure headers detected.")
        lines.append("")

    extra_findings = data.get("findings") or []
    if isinstance(extra_findings, list) and extra_findings:
        lines.append("## Findings")
        for f in extra_findings:
            lines.append(f"- {f}")
        lines.append("")

    ssl_data = data.get("ssl")
    if isinstance(ssl_data, dict):
        lines.append("## SSL/TLS")
        if ssl_data.get("error"):
            lines.append(f"- **Error:** {ssl_data['error']}")
        else:
            lines.append(f"- **Valid:** {'Yes' if ssl_data.get('valid') else 'No'}")
            if ssl_data.get("subject"):
                lines.append(f"- **Subject:** {ssl_data['subject']}")
            if ssl_data.get("issuer"):
                lines.append(f"- **Issuer:** {ssl_data['issuer']}")
            if ssl_data.get("not_after"):
                lines.append(f"- **Expires:** {ssl_data['not_after']}")
            if ssl_data.get("days_remaining") is not None:
                lines.append(f"- **Days Remaining:** {ssl_data['days_remaining']}")
        lines.append("")

    if "notes" in data:
        lines.append("## Notes")
        lines.append(str(data["notes"]))
        lines.append("")

    return "\n".join(lines)


def format_web_report_csv(data: dict[str, object]) -> str:
    """Format web check results as CSV."""
    if not isinstance(data, dict):
        data = {}
    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(["field", "value"])
    writer.writerow(["target", data.get("target", "")])
    writer.writerow(["host", data.get("host", "")])
    writer.writerow(["port", data.get("port", "")])
    writer.writerow(["https", "true" if data.get("secure") else "false"])
    writer.writerow(["error", data.get("error") or ""])
    status = data.get("status")
    if status is not None:
        writer.writerow(["status", status])

    sh = data.get("security_headers")
    if isinstance(sh, dict):
        writer.writerow([])
        writer.writerow(["security_header", "status"])
        present = sh.get("present")
        if isinstance(present, (list, tuple)):
            for header in present:
                writer.writerow([header, "present"])
        missing = sh.get("missing")
        if isinstance(missing, (list, tuple)):
            for header in missing:
                writer.writerow([header, "missing"])

    findings = data.get("information_disclosure")
    if isinstance(findings, list):
        writer.writerow([])
        writer.writerow(["disclosure_header", "value", "description"])
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            writer.writerow([finding.get("header", ""), finding.get("value", ""), finding.get("description", "")])

    extra_findings = data.get("findings")
    if isinstance(extra_findings, list) and extra_findings:
        writer.writerow([])
        writer.writerow(["finding"])
        for finding in extra_findings:
            writer.writerow([finding])

    ssl_info = data.get("ssl")
    if isinstance(ssl_info, dict):
        writer.writerow([])
        writer.writerow(["ssl_field", "value"])
        writer.writerow(["valid", "true" if ssl_info.get("valid") else "false"])
        writer.writerow(["error", ssl_info.get("error") or ""])
        writer.writerow(["subject", ssl_info.get("subject") or ""])
        writer.writerow(["issuer", ssl_info.get("issuer") or ""])
        writer.writerow(["not_after", ssl_info.get("not_after") or ""])
        writer.writerow(["days_remaining", ssl_info.get("days_remaining") or ""])
        writer.writerow(["chain_length", ssl_info.get("chain_length", 0)])

    return output.getvalue().rstrip("\r\n")