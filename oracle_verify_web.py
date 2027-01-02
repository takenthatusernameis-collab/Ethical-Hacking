#!/usr/bin/env python3
"""Independent oracle verification for ethscan.web pure helpers.

This script verifies the pure helper functions in ethscan.web against
stdlib oracles over a hostile input matrix.

Functions verified:
- _assess_web_server_version
- check_security_headers
- check_information_disclosure
- _parse_url

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import ipaddress
import random
import re
import string
import sys
from typing import NamedTuple, cast
from urllib.parse import unquote, urlparse

from ethscan.target import TargetSpecError
from ethscan.web import (
    _assess_web_server_version,
    _parse_url,
    check_information_disclosure,
    check_security_headers,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": "Mitigates XSS and injection attacks.",
    "X-Content-Type-Options": "Prevents MIME type sniffing.",
    "X-Frame-Options": "Prevents clickjacking.",
    "Strict-Transport-Security": "Enforces HTTPS connections.",
    "Referrer-Policy": "Controls referrer information leakage.",
    "Permissions-Policy": "Restricts browser feature access.",
    "X-XSS-Protection": "Enables browser XSS filter (legacy).",
}

INFO_DISCLOSURE_HEADERS: dict[str, str] = {
    "Server": "Reveals server software version.",
    "X-Powered-By": "Reveals technology stack.",
    "X-ASPNET-Version": "Reveals ASP.NET version.",
    "X-ASPNET-Mvc-Version": "Reveals ASP.NET MVC version.",
}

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


def oracle_assess_web_server_version(server_header: str | None) -> list[str]:
    """Oracle for _assess_web_server_version using stdlib only."""
    findings: list[str] = []
    if not server_header:
        return findings
    match = _WEB_SERVER_VERSION_RE.search(server_header)
    if not match:
        return findings
    server_name, version = match.group(1), match.group(2)
    try:
        major = int(version.split(".")[0])
    except (ValueError, IndexError):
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


def oracle_check_security_headers(headers: dict[str, str]) -> dict[str, object]:
    """Oracle for check_security_headers using stdlib only."""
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


def oracle_check_information_disclosure(headers: dict[str, str]) -> list[dict[str, str]]:
    """Oracle for check_information_disclosure using stdlib only."""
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


def oracle_parse_url(target: str) -> tuple[str, int, bool]:
    """Oracle for _parse_url using stdlib only.

    Implements the documented contract: strip the input, default a missing
    scheme to https, reject an authority or a path/query containing a space or
    control character (also after percent-decoding the authority), reject an
    empty host or an invalid/out-of-range port, and default the port to 443
    for https and 80 otherwise.
    """
    disallowed = re.compile(r"[\x00-\x20\x7f]")
    scheme_re = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")

    def bracket_ipv6(netloc: str) -> str:
        if not netloc or "[" in netloc:
            return netloc
        userinfo = ""
        authority = netloc
        if "@" in authority:
            userinfo, _, authority = authority.rpartition("@")
            userinfo += "@"
        host_part, port_part = authority, None
        if ":" in authority:
            head, _, tail = authority.rpartition(":")
            if tail and tail.isdigit():
                host_part, port_part = head, tail
        for candidate in (host_part, authority):
            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            if isinstance(address, ipaddress.IPv4Address):
                continue
            if candidate == authority:
                return f"{userinfo}[{candidate}]"
            return f"{userinfo}[{candidate}]:{port_part or ''}"
        return netloc

    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    match = scheme_re.match(normalized)
    remainder = normalized[match.end():] if match else normalized
    end = len(remainder)
    for delimiter in ("/", "?", "#"):
        index = remainder.find(delimiter)
        if index != -1 and index < end:
            end = index
    authority = remainder[:end]
    if disallowed.search(authority) or disallowed.search(unquote(authority)):
        raise ValueError("host contains a space or control character")
    after_authority = remainder[end:]
    if disallowed.search(after_authority.split("#", 1)[0]):
        raise ValueError("path/query contains a space or control character")
    parsed = urlparse(normalized)
    netloc = parsed.netloc
    bracketed = bracket_ipv6(netloc)
    if bracketed != netloc:
        parsed = urlparse(f"{parsed.scheme}://{bracketed}{after_authority}")
    host = parsed.hostname
    if not host:
        raise ValueError("empty host")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    if port is None:
        port = 443 if parsed.scheme.lower() == "https" else 80
    return host, port, parsed.scheme.lower() == "https"


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class AssessWebVersionCase(NamedTuple):
    server_header: str | None
    desc: str


class CheckSecurityHeadersCase(NamedTuple):
    headers: dict[str, str]
    desc: str


class CheckInfoDisclosureCase(NamedTuple):
    headers: dict[str, str]
    desc: str


class ParseUrlCase(NamedTuple):
    target: str
    desc: str


def generate_assess_web_server_version_inputs() -> list[AssessWebVersionCase]:
    """Generate a comprehensive matrix of Server header strings."""
    cases: list[AssessWebVersionCase] = []

    # None and empty
    cases.extend([
        AssessWebVersionCase(None, "none"),
        AssessWebVersionCase("", "empty"),
        AssessWebVersionCase("   ", "whitespace"),
    ])

    # Modern versions (should not flag)
    modern_versions = [
        "Apache/2.4.41",
        "Apache/2.4.52",
        "nginx/1.18.0",
        "nginx/1.20.1",
        "lighttpd/1.4.55",
        "lighttpd/1.4.59",
        "Microsoft-IIS/10.0",
        "Microsoft-IIS/10.0.17763",
        "IIS/10.0",
    ]
    for header in modern_versions:
        server = header.split("/")[0]
        version = header.split("/")[1]
        cases.append(AssessWebVersionCase(header, f"modern_{server}_{version}"))

    # Old versions (should flag)
    old_versions = [
        "Apache/1.3.41",
        "Apache/1.0.0",
        "nginx/0.9.0",
        "nginx/0.5.0",
        "lighttpd/0.9.0",
        "Microsoft-IIS/9.0",
        "Microsoft-IIS/8.5",
        "IIS/9.0",
    ]
    for header in old_versions:
        server = header.split("/")[0]
        version = header.split("/")[1]
        cases.append(AssessWebVersionCase(header, f"old_{server}_{version}"))

    # Case insensitive
    cases.extend([
        AssessWebVersionCase("APACHE/2.4.41", "case_upper"),
        AssessWebVersionCase("apache/2.4.41", "case_lower"),
        AssessWebVersionCase("ApAcHe/2.4.41", "case_mixed"),
        AssessWebVersionCase("NGINX/1.18.0", "nginx_upper"),
    ])

    # No version in header
    cases.extend([
        AssessWebVersionCase("Apache", "no_version"),
        AssessWebVersionCase("nginx", "nginx_no_version"),
        AssessWebVersionCase("CustomServer", "custom_server"),
        AssessWebVersionCase("Server", "generic"),
    ])

    # With spaces instead of slash
    cases.extend([
        AssessWebVersionCase("Apache 2.4.41", "space_separator"),
        AssessWebVersionCase("nginx 1.18.0", "nginx_space"),
    ])

    # Unknown server with version (should not flag)
    cases.extend([
        AssessWebVersionCase("UnknownServer/1.0", "unknown_server"),
        AssessWebVersionCase("CustomWeb/2.0", "custom_web"),
    ])

    # Hostile: control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        cases.append(AssessWebVersionCase(f"Apache/2.4.41{c}", f"control_{ord(c)}_suffix"))
        cases.append(AssessWebVersionCase(f"Apach{c}e/2.4.41", f"control_{ord(c)}_middle"))

    # Hostile: very long header
    cases.append(AssessWebVersionCase("Apache/2.4.41 " + "x" * 10000, "very_long"))

    # Random headers
    rng = random.Random(20261205 + 4)
    servers = [s[0] for s in _WEB_SERVER_VERSIONS]
    for _ in range(500):
        server = rng.choice(servers)
        major = rng.randint(0, 15)
        minor = rng.randint(0, 9)
        patch = rng.randint(0, 9)
        sep = rng.choice(["/", " "])
        template = rng.choice([
            f"{server}{sep}{major}.{minor}.{patch}",
            f"{server}{sep}{major}.{minor}",
        ])
        if rng.random() < 0.1:
            pos = rng.randint(0, len(template) - 1)
            c = rng.choice(controls)
            template = template[:pos] + c + template[pos:]
        cases.append(AssessWebVersionCase(template, f"random_{server}_{major}_{minor}_{patch}"))

    return cases


def generate_check_security_headers_inputs() -> list[CheckSecurityHeadersCase]:
    """Generate a comprehensive matrix of headers dicts for security headers check."""
    cases: list[CheckSecurityHeadersCase] = []

    # Empty
    cases.append(CheckSecurityHeadersCase({}, "empty"))

    # All present
    all_present = {k.lower(): v for k, v in SECURITY_HEADERS.items()}
    cases.append(CheckSecurityHeadersCase(all_present, "all_present"))

    # None present
    cases.append(CheckSecurityHeadersCase({"x-custom": "value"}, "none_present"))

    # Some present
    partial = {
        "content-security-policy": "default-src 'self'",
        "x-frame-options": "DENY",
    }
    cases.append(CheckSecurityHeadersCase(partial, "partial_present"))

    # Case variations
    case_variations = {
        "CONTENT-SECURITY-POLICY": "value",
        "X-CONTENT-TYPE-OPTIONS": "nosniff",
        "x-frame-options": "SAMEORIGIN",
        "STRICT-TRANSPORT-SECURITY": "max-age=31536000",
    }
    cases.append(CheckSecurityHeadersCase(case_variations, "mixed_case"))

    # Extra headers not in security list
    extra = {**all_present, "x-custom-header": "value", "server": "nginx"}
    cases.append(CheckSecurityHeadersCase(extra, "extra_headers"))

    # Empty string values
    empty_vals = {k.lower(): "" for k in SECURITY_HEADERS}
    cases.append(CheckSecurityHeadersCase(empty_vals, "empty_values"))

    # Non-string values (should be handled gracefully)
    non_string = {
        "content-security-policy": "value",
        "x-content-type-options": 123,  # int
        "x-frame-options": None,  # None
    }
    cases.append(CheckSecurityHeadersCase(cast(dict[str, str], non_string), "non_string_values"))

    # Hostile: control characters in keys/values
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        hostile = {
            f"content-security-policy{c}": "value",
            "x-content-type-options": f"value{c}",
        }
        cases.append(CheckSecurityHeadersCase(hostile, f"control_{ord(c)}_in_keys"))

    # Very large dict
    large = {**all_present}
    for i in range(100):
        large[f"x-custom-{i}"] = "value"
    cases.append(CheckSecurityHeadersCase(large, "large_dict"))

    # Random headers
    rng = random.Random(20261205 + 5)
    all_headers = list(SECURITY_HEADERS.keys()) + ["x-custom", "server", "x-powered-by", "content-type"]
    for _ in range(200):
        headers = {}
        for header in all_headers:
            if rng.random() < 0.3:
                headers[header.lower()] = "value"
        cases.append(CheckSecurityHeadersCase(headers, "random_subset"))

    return cases


def generate_check_info_disclosure_inputs() -> list[CheckInfoDisclosureCase]:
    """Generate a comprehensive matrix of headers dicts for info disclosure check."""
    cases: list[CheckInfoDisclosureCase] = []

    # Empty
    cases.append(CheckInfoDisclosureCase({}, "empty"))

    # All disclosure headers present
    all_present = {k.lower(): f"value-{k}" for k in INFO_DISCLOSURE_HEADERS}
    cases.append(CheckInfoDisclosureCase(all_present, "all_present"))

    # None present
    cases.append(CheckInfoDisclosureCase({"x-custom": "value"}, "none_present"))

    # Some present
    partial = {
        "server": "nginx/1.18.0",
        "x-powered-by": "PHP/7.4.0",
    }
    cases.append(CheckInfoDisclosureCase(partial, "partial_present"))

    # Case variations
    case_variations = {
        "SERVER": "Apache/2.4.41",
        "X-POWERED-BY": "ASP.NET",
        "x-aspnet-version": "4.0.30319",
    }
    cases.append(CheckInfoDisclosureCase(case_variations, "mixed_case"))

    # Extra headers
    extra = {**all_present, "x-custom-header": "value", "content-type": "text/html"}
    cases.append(CheckInfoDisclosureCase(extra, "extra_headers"))

    # Hostile: control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        hostile = {
            f"server{c}": "value",
            "x-powered-by": f"value{c}",
        }
        cases.append(CheckInfoDisclosureCase(hostile, f"control_{ord(c)}_in_keys"))

    # Very large dict
    large = {**all_present}
    for i in range(100):
        large[f"x-custom-{i}"] = "value"
    cases.append(CheckInfoDisclosureCase(large, "large_dict"))

    # Random headers
    rng = random.Random(20261205 + 6)
    all_headers = list(INFO_DISCLOSURE_HEADERS.keys()) + ["x-custom", "content-type", "date"]
    for _ in range(200):
        headers = {}
        for header in all_headers:
            if rng.random() < 0.3:
                headers[header.lower()] = "value"
        cases.append(CheckInfoDisclosureCase(headers, "random_subset"))

    return cases


def generate_parse_url_inputs() -> list[ParseUrlCase]:
    """Generate a hostile matrix of targets for _parse_url."""
    cases: list[ParseUrlCase] = []
    seen: set[str] = set()

    def add(target: str, desc: str) -> None:
        if target not in seen:
            seen.add(target)
            cases.append(ParseUrlCase(target, desc))

    explicit = (
        ("http://user:pass@2001:db8::1:8080/path", "userinfo+unbracketed IPv6 with port"),
        ("https://user@::1:6379", "userinfo+unbracketed IPv6 with port, https"),
        ("http://user:pass@[2001:db8::1]:8080/path", "userinfo+bracketed IPv6 with port"),
        ("http://user:pass@2001:db8::1", "userinfo+unbracketed IPv6, default port"),
    )
    for target, desc in explicit:
        add(target, desc)

    prefixes = (
        "",
        "http://",
        "https://",
        "HTTP://",
        "ftp://",
        "tcp://",
        "://",
        "://:6379",
    )
    hosts = (
        "",
        " ",
        ".",
        "..",
        "example.com",
        "example.com.",
        "localhost",
        "127.0.0.1",
        "::1",
        "[::1]",
        "[::1]:6379",
        "example.com:6379",
        "example.com:0",
        "example.com:65535",
        "example.com:65536",
        "example.com:-1",
        "example.com:abc",
        "example.com:1.5",
        "user:pass@example.com",
        "user@example.com",
        "@example.com",
        "example.com/path",
        "example.com?a=b",
        "example.com#f",
        "[::1]:abc",
        "[::1]bad",
        "a b",
        "a\tb",
        "exa%m00ple.com",
        "%00.example.com",
        "xn--nxasmq6b.example",
        "2001:db8::1",
        "2001:db8::1:6379",
        "2001:db8::1:0",
        "example.com:080",
        "example.com:+80",
        "example.com: 80",
        "fe80::1%25eth0",
        "[fe80::1%25eth0]:8080",
        "example.com:00000",
    )
    suffixes = (
        "",
        "/",
        "/path?x=y#f",
        "?x",
        "#f",
        " ",
        "\t",
        "\n",
        "\x00",
        "%00",
        "\\",
        '"',
        "<",
        ">",
        "/ p",
        "/a\x01b",
        "?a b",
        "?a\x0fb",
        "#a b",
    )
    for prefix in prefixes:
        for host in hosts:
            for suffix in suffixes:
                add(f"{prefix}{host}{suffix}", "matrix")

    rng = random.Random(20261226 + 7)
    alphabet = string.ascii_letters + string.digits + ":/?#[]@%!$.&+~_- \t\n\x00\x7f"
    for _ in range(20000):
        target = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        add(target, "random")
    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_assess_web_server_version() -> list[tuple[str, str, str]]:
    """Verify _assess_web_server_version against oracle."""
    mismatches = []
    for case in generate_assess_web_server_version_inputs():
        try:
            our_result = _assess_web_server_version(case.server_header)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_assess_web_server_version(case.server_header)

        # Compare as sorted lists for deterministic comparison
        our_sorted = sorted(our_result) if isinstance(our_result, list) else our_result
        oracle_sorted = sorted(oracle_result) if isinstance(oracle_result, list) else oracle_result

        if our_sorted != oracle_sorted:
            mismatches.append((case.desc, str(our_sorted), str(oracle_sorted)))

    return mismatches


def verify_check_security_headers() -> list[tuple[str, str, str]]:
    """Verify check_security_headers against oracle."""
    mismatches = []
    for case in generate_check_security_headers_inputs():
        try:
            our_result = check_security_headers(case.headers)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_check_security_headers(case.headers)

        # Compare dicts with sorted lists for present/missing
        our_canon = _canonicalize_security_headers(our_result)
        oracle_canon = _canonicalize_security_headers(oracle_result)

        if our_canon != oracle_canon:
            mismatches.append((case.desc, str(our_canon), str(oracle_canon)))

    return mismatches


def verify_check_information_disclosure() -> list[tuple[str, str, str]]:
    """Verify check_information_disclosure against oracle."""
    mismatches = []
    for case in generate_check_info_disclosure_inputs():
        try:
            our_result = check_information_disclosure(case.headers)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_check_information_disclosure(case.headers)

        # Compare lists of dicts (order matters, but we canonicalize)
        our_canon = _canonicalize_info_disclosure(our_result)
        oracle_canon = _canonicalize_info_disclosure(oracle_result)

        if our_canon != oracle_canon:
            mismatches.append((case.desc, str(our_canon), str(oracle_canon)))

    return mismatches


def verify_parse_url() -> list[tuple[str, str, str]]:
    """Verify _parse_url against the stdlib oracle."""
    mismatches = []
    for case in generate_parse_url_inputs():
        try:
            our_result: tuple[str, int, bool] | None = _parse_url(case.target)
        except TargetSpecError:
            our_result = None
        except Exception as exc:  # noqa: BLE001
            mismatches.append((case.desc, f"UNEXPECTED {type(exc).__name__}: {exc}", "ORACLE_N/A"))
            continue

        try:
            oracle_result = oracle_parse_url(case.target)
        except Exception:  # noqa: BLE001
            oracle_result = None

        if our_result != oracle_result:
            mismatches.append((case.desc, repr(our_result), repr(oracle_result)))

    return mismatches


def _canonicalize_security_headers(d: dict[str, object]) -> dict[str, object]:
    """Canonicalize security headers result for comparison."""
    if not isinstance(d, dict):
        return {}
    result: dict[str, object] = {}
    for k in sorted(d.keys()):
        v = d[k]
        if k in ("present", "missing") and isinstance(v, list):
            result[k] = sorted(v)
        else:
            result[k] = v
    return result


def _canonicalize_info_disclosure(lst: list[dict[str, str]]) -> list[dict[str, str]]:
    """Canonicalize info disclosure result for comparison."""
    if not isinstance(lst, list):
        return []
    # Sort by header name for deterministic comparison
    return sorted(
        [{"header": item.get("header", ""), "value": item.get("value", ""), "description": item.get("description", "")}
         for item in lst if isinstance(item, dict)],
        key=lambda x: x["header"]
    )


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_assess_web_server_version", verify_assess_web_server_version()),
        ("check_security_headers", verify_check_security_headers()),
        ("check_information_disclosure", verify_check_information_disclosure()),
        ("_parse_url", verify_parse_url()),
    ]

    for func_name, mismatches in checks:
        if mismatches:
            all_mismatches.extend([(func_name,) + m for m in mismatches])
            print(f"  FAIL: {func_name}: {len(mismatches)} mismatches", file=sys.stderr)
        else:
            print(f"  OK: {func_name}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours}, oracle={oracle}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())