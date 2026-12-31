"""JWT (JSON Web Token) inspection for ethscan.

Decodes and analyzes JWT tokens without verifying the signature.
Stdlib only; fully offline.
"""
from __future__ import annotations

import base64
from ethscan.fileio import csv_writer, _sanitize_nonfinite
import io
import json
import math
import time
from collections.abc import Mapping
from typing import TypeGuard, cast

KNOWN_ALGORITHMS = {
    "none": "none",
    "HS256": "symmetric",
    "HS384": "symmetric",
    "HS512": "symmetric",
    "RS256": "asymmetric",
    "RS384": "asymmetric",
    "RS512": "asymmetric",
    "ES256": "asymmetric",
    "ES384": "asymmetric",
    "ES512": "asymmetric",
    "PS256": "asymmetric",
    "PS384": "asymmetric",
    "PS512": "asymmetric",
    "EdDSA": "asymmetric",
}

STANDARD_CLAIMS = ("iss", "sub", "aud", "exp", "iat", "nbf", "jti")

LONG_LIVED_THRESHOLD_SECONDS = 365 * 24 * 3600  # 1 year

MAX_SEGMENT_DEPTH = 500


def _b64url_decode(segment: str) -> bytes | None:
    """Decode a base64url-encoded JWT segment."""
    if not segment:
        return None
    padded = segment + "=" * (-len(segment) % 4)
    try:
        return base64.b64decode(padded, altchars=b"-_", validate=True)
    except (ValueError, TypeError):
        return None


def _exceeds_max_segment_depth(value: object) -> bool:
    """Return whether a decoded segment nests deeper than ``MAX_SEGMENT_DEPTH``.

    The JSON parser accepts nesting far deeper than the report formatters
    can render: they recurse per nesting level (via
    ``ethscan.fileio._sanitize_nonfinite`` and ``json.dumps``) and raise
    ``RecursionError`` once the total approaches the interpreter recursion
    limit, which the CLI would surface as a traceback. Checking the depth
    iteratively here keeps such a segment simply unreadable, like invalid
    JSON. The top-level object counts as depth 1. The limit is kept well
    below the default recursion limit so accepted segments always render.
    """
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > MAX_SEGMENT_DEPTH:
            return True
        if isinstance(item, dict):
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)
    return False


def _decode_json_segment(segment: str) -> dict[str, object] | None:
    """Decode a base64url-encoded JSON object segment."""
    raw = _b64url_decode(segment)
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or _exceeds_max_segment_depth(data):
        return None
    return data


def parse_jwt(token: str) -> dict[str, object]:
    """Parse a JWT into its segments without verifying the signature.

    Returns a dict with ``valid_structure``, ``parts``, ``header``,
    ``payload`` and ``has_signature`` keys.
    """
    token = token.strip()
    parts = token.split(".")
    if len(parts) not in (2, 3):
        return {
            "valid_structure": False,
            "parts": len(parts),
            "header": None,
            "payload": None,
            "has_signature": False,
        }
    return {
        "valid_structure": True,
        "parts": len(parts),
        "header": _decode_json_segment(parts[0]),
        "payload": _decode_json_segment(parts[1]),
        "has_signature": bool(parts[2]) if len(parts) == 3 else False,
    }


def _is_numeric_claim(value: object) -> TypeGuard[int | float]:
    """Return whether ``value`` is a JSON number usable as a NumericDate.

    ``bool`` is a subclass of ``int`` in Python, so a crafted claim such as
    ``"exp": true`` would otherwise be treated as the timestamp ``1`` and a
    token could be reported as expired (or not-yet-valid) on the basis of a
    boolean. RFC 7519 defines ``exp``/``nbf``/``iat`` as NumericDate (a JSON
    number); booleans are not numbers and must not be interpreted as one.

    Non-finite floats (``NaN``, ``+Infinity``, ``-Infinity``) are also
    rejected: Python's ``json`` module accepts these non-standard tokens, but
    they are not valid NumericDate values. A ``NaN`` timestamp compares False
    against every bound, so accepting it would silently report a malformed
    ``exp``/``nbf``/``iat`` as ``valid`` with no finding. Such a claim is
    treated the same way as a non-numeric value and flagged by ``run_jwt``.
    """
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _format_timestamp(timestamp: float) -> str:
    """Format a Unix timestamp as an ISO-8601 UTC string.

    Crafted tokens can carry ``exp``/``iat``/``nbf`` values that are not
    representable as a calendar time on this platform (for example ``NaN``,
    infinities, or integers beyond ``time_t`` range). Rather than letting the
    Markdown formatter crash, fall back to an explicit placeholder that still
    shows the raw value.
    """
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))
    except (OverflowError, OSError, ValueError):
        return f"<out-of-range ({timestamp})>"


def _escape(value: str) -> str:
    """Escape pipe characters for Markdown tables."""
    return value.replace("|", "\\|")


def _format_value(value: object) -> str:
    """Render a claim value as a compact string."""
    if isinstance(value, (dict, list)):
        return json.dumps(_sanitize_nonfinite(value), default=str)
    return str(value)


def run_jwt(token: str, now: float | None = None) -> dict[str, object]:
    """Inspect a JWT (JSON Web Token) without verifying the signature.

    Args:
        token: The JWT string (two or three dot-separated segments).
        now: Current time override for deterministic testing.

    Returns:
        Structured results with header, claims, and security findings.
    """
    current_time = time.time() if now is None else now
    token = token.strip()
    parsed = parse_jwt(token)

    result: dict[str, object] = {
        "valid_structure": parsed["valid_structure"],
        "segment_count": parsed["parts"],
        "has_signature": parsed["has_signature"],
        "token_length": len(token),
        "algorithm": None,
        "algorithm_type": None,
        "token_type": None,
        "header": parsed["header"],
        "claims": parsed["payload"],
        "standard_claims": {},
        "other_claims": {},
        "exp_status": None,
        "nbf_status": None,
        "iat_status": None,
        "findings": [],
        "finding_count": 0,
        "notes": [],
    }

    findings: list[str] = []

    if not parsed["valid_structure"]:
        findings.append(
            "Invalid JWT structure: expected 2 or 3 dot-separated base64url segments"
        )
        result["error"] = "Invalid JWT structure"
        result["findings"] = findings
        result["finding_count"] = len(findings)
        return result

    header_raw = parsed["header"]
    payload_raw = parsed["payload"]
    header = header_raw if isinstance(header_raw, dict) else None
    payload = payload_raw if isinstance(payload_raw, dict) else None

    if header is None:
        findings.append("Could not decode header segment (invalid base64url or non-JSON)")
    if payload is None:
        findings.append("Could not decode payload segment (invalid base64url or non-JSON)")
    if not parsed["has_signature"]:
        findings.append("Token has no signature segment (unsigned token)")

    if header is not None:
        alg = header.get("alg")
        result["algorithm"] = alg
        result["token_type"] = header.get("typ")
        if alg == "none":
            result["algorithm_type"] = "none"
            findings.append("Unsigned token (alg=none): signature verification is impossible")
        elif isinstance(alg, str) and alg in KNOWN_ALGORITHMS:
            result["algorithm_type"] = KNOWN_ALGORITHMS[alg]
        elif alg is None:
            findings.append("Header has no alg claim")
        else:
            result["algorithm_type"] = "unknown"
            findings.append(f"Unknown algorithm: {alg}")

    if payload is not None:
        standard_claims_result = cast(dict[str, object], result["standard_claims"])
        other_claims_result = cast(dict[str, object], result["other_claims"])
        for key in STANDARD_CLAIMS:
            if key in payload:
                standard_claims_result[key] = payload[key]
        for key, value in payload.items():
            if key not in STANDARD_CLAIMS:
                other_claims_result[key] = value

        exp = payload.get("exp")
        if _is_numeric_claim(exp):
            result["exp_status"] = "expired" if exp < current_time else "valid"
            if exp < current_time:
                findings.append("Token is expired")
        elif "exp" in payload:
            findings.append("Expiration (exp) claim is not a number")
        else:
            findings.append("Token has no expiration (exp) claim")

        nbf = payload.get("nbf")
        if _is_numeric_claim(nbf):
            result["nbf_status"] = "not-yet-valid" if nbf > current_time else "valid"
            if nbf > current_time:
                findings.append("Token is not yet valid (nbf is in the future)")
        elif "nbf" in payload:
            findings.append("Not-before (nbf) claim is not a number")

        iat = payload.get("iat")
        if _is_numeric_claim(iat):
            result["iat_status"] = "not-yet-valid" if iat > current_time else "valid"
            if iat > current_time:
                findings.append("Issued-at (iat) is in the future")
            if _is_numeric_claim(exp) and exp - iat > LONG_LIVED_THRESHOLD_SECONDS:
                findings.append("Long-lived token (lifetime exceeds 1 year)")
        elif "iat" in payload:
            findings.append("Issued-at (iat) claim is not a number")

    result["findings"] = findings
    result["finding_count"] = len(findings)
    return result


def format_jwt_report_json(data: Mapping[str, object]) -> str:
    """Format JWT inspection results as JSON."""
    return json.dumps(_sanitize_nonfinite(data), indent=2, default=str)


def format_jwt_report_markdown(data: Mapping[str, object]) -> str:
    """Format JWT inspection results as Markdown."""
    if not isinstance(data, dict):
        data = {}
    lines = ["# ethscan JWT Inspection Report", ""]
    lines.append(f"- **Valid Structure:** {'Yes' if data.get('valid_structure') else 'No'}")
    lines.append(f"- **Segments:** {data.get('segment_count')}")
    lines.append(f"- **Has Signature:** {'Yes' if data.get('has_signature') else 'No'}")
    lines.append(f"- **Token Length:** {data.get('token_length')}")
    lines.append("")

    if not data.get("valid_structure"):
        lines.append(f"*Error: {data.get('error', 'unknown error')}*")
        lines.append("")
        lines.append("## Findings")
        findings_err = data.get("findings") or []
        if isinstance(findings_err, (list, tuple)):
            for finding in findings_err:
                if isinstance(finding, (str, int, float, bool)):
                    lines.append(f"- {finding}")
        lines.append("")
        return "\n".join(lines)

    header_raw = data.get("header") or {}
    header = header_raw if isinstance(header_raw, dict) else {}
    lines.append("## Header")
    lines.append(f"- **Algorithm:** {header.get('alg', '-')}")
    lines.append(f"- **Algorithm Type:** {data.get('algorithm_type') or '-'}")
    if header.get("typ"):
        lines.append(f"- **Type:** {header['typ']}")
    if header.get("kid"):
        lines.append(f"- **Key ID:** {header['kid']}")
    header_others = {k: v for k, v in header.items() if k not in ("alg", "typ", "kid")}
    if header_others:
        lines.append("")
        lines.append("| Header Field | Value |")
        lines.append("|--------------|-------|")
        for key, value in sorted(header_others.items(), key=lambda kv: str(kv[0])):
            lines.append(f"| {_escape(str(key))} | {_escape(_format_value(value))} |")
    lines.append("")

    claims_raw = data.get("claims") or {}
    claims = claims_raw if isinstance(claims_raw, dict) else {}
    lines.append("## Claims")
    if "iss" in claims:
        lines.append(f"- **Issuer (iss):** {_escape(_format_value(claims['iss']))}")
    if "sub" in claims:
        lines.append(f"- **Subject (sub):** {_escape(_format_value(claims['sub']))}")
    if "aud" in claims:
        lines.append(f"- **Audience (aud):** {_escape(_format_value(claims['aud']))}")
    if "jti" in claims:
        lines.append(f"- **JWT ID (jti):** {_escape(_format_value(claims['jti']))}")
    exp = claims.get("exp")
    if _is_numeric_claim(exp):
        status = data.get("exp_status") or "valid"
        lines.append(f"- **Expiration (exp):** {_format_timestamp(exp)} ({status})")
    iat = claims.get("iat")
    if _is_numeric_claim(iat):
        status = data.get("iat_status") or "valid"
        lines.append(f"- **Issued At (iat):** {_format_timestamp(iat)} ({status})")
    nbf = claims.get("nbf")
    if _is_numeric_claim(nbf):
        status = data.get("nbf_status") or "valid"
        lines.append(f"- **Not Before (nbf):** {_format_timestamp(nbf)} ({status})")
    lines.append("")

    other_claims_raw = data.get("other_claims") or {}
    other_claims = other_claims_raw if isinstance(other_claims_raw, dict) else {}
    if other_claims:
        lines.append("## Other Claims")
        lines.append("| Claim | Value |")
        lines.append("|-------|-------|")
        for key, value in sorted(other_claims.items(), key=lambda kv: str(kv[0])):
            lines.append(f"| {_escape(str(key))} | {_escape(_format_value(value))} |")
        lines.append("")

    lines.append("## Findings")
    findings = data.get("findings") or []
    if isinstance(findings, (list, tuple)) and findings:
        for finding in findings:
            if isinstance(finding, (str, int, float, bool)):
                lines.append(f"- {finding}")
    else:
        lines.append("- No issues detected")
    lines.append("")

    return "\n".join(lines)


def format_jwt_report_csv(data: Mapping[str, object]) -> str:
    """Format JWT inspection results as CSV."""
    output = io.StringIO()
    writer = csv_writer(output)

    writer.writerow(["field", "value"])
    if not isinstance(data, dict):
        return output.getvalue().rstrip("\r\n")
    writer.writerow(["valid_structure", "true" if data.get("valid_structure") else "false"])
    writer.writerow(["segment_count", data.get("segment_count", 0)])
    writer.writerow(["has_signature", "true" if data.get("has_signature") else "false"])
    writer.writerow(["token_length", data.get("token_length", 0)])
    writer.writerow(["algorithm", data.get("algorithm") or ""])
    writer.writerow(["algorithm_type", data.get("algorithm_type") or ""])
    writer.writerow(["token_type", data.get("token_type") or ""])

    if data.get("error"):
        writer.writerow(["error", data.get("error")])

    standard_claims_raw = data.get("standard_claims") or {}
    standard_claims = standard_claims_raw if isinstance(standard_claims_raw, dict) else {}
    if standard_claims:
        writer.writerow([])
        writer.writerow(["standard_claim", "value"])
        for key, value in sorted(standard_claims.items(), key=lambda kv: str(kv[0])):
            writer.writerow([key, value])

    other_claims_raw = data.get("other_claims") or {}
    other_claims = other_claims_raw if isinstance(other_claims_raw, dict) else {}
    if other_claims:
        writer.writerow([])
        writer.writerow(["other_claim", "value"])
        for key, value in sorted(other_claims.items(), key=lambda kv: str(kv[0])):
            writer.writerow([key, value])

    findings = data.get("findings") or []
    if isinstance(findings, (list, tuple)) and findings:
        writer.writerow([])
        writer.writerow(["finding"])
        for finding in findings:
            if isinstance(finding, (str, int, float, bool)):
                writer.writerow([finding])

    return output.getvalue().rstrip("\r\n")
