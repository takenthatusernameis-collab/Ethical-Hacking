#!/usr/bin/env python3
"""Independent oracle verification for ethscan.cli pure option validators.

This script verifies the pure helpers in ethscan.cli against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- _validate_s3_region
- _validate_dns_resolver
- _validate_api_url
- _validate_whois_server

The oracle re-implements each validator using only stdlib (ipaddress,
urllib.parse), independently of the implementation.
The script runs silently on success, prints mismatches on failure, and exits
with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import ipaddress
import random
import sys
from typing import Any
from urllib.parse import urlparse

import click

from ethscan.cli import (
    _validate_api_url,
    _validate_dns_resolver,
    _validate_s3_region,
    _validate_whois_server,
)
from ethscan.s3 import S3_REGIONS

_VALID_REGIONS = {r.lower() for r in S3_REGIONS}

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

class _UsageError(Exception):
    """Stand-in for click.UsageError carrying the same message."""
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def oracle_validate_s3_region(value: Any) -> str | None:
    """Oracle for _validate_s3_region."""
    if value is None:
        return None
    original = value
    try:
        value = value.strip().lower()  # type: ignore[union-attr]
    except AttributeError:
        raise _UsageError(
            f"Invalid value for '--region': {original!r} is not a known AWS region. "
            f"Valid regions: {', '.join(sorted(S3_REGIONS))}, or 'all'."
        ) from None
    if not value:
        return None
    if value == "all":
        return value
    if value not in _VALID_REGIONS:
        raise _UsageError(
            f"Invalid value for '--region': {original!r} is not a known AWS region. "
            f"Valid regions: {', '.join(sorted(S3_REGIONS))}, or 'all'."
        )
    return value


def oracle_validate_dns_resolver(value: Any, option_name: str = "--resolver") -> str | None:
    """Oracle for _validate_dns_resolver."""
    if value is None:
        return None
    try:
        value = value.strip()  # type: ignore[union-attr]
    except AttributeError:
        raise _UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid IP address or https:// resolver URL."
        ) from None
    if not value:
        return None
    if value.lower().startswith("https://"):
        return value
    try:
        ipaddress.ip_address(value)
    except ValueError:
        raise _UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid IP address or https:// resolver URL."
        ) from None
    return value


def oracle_validate_api_url(value: Any, option_name: str = "--api-url") -> str | None:
    """Oracle for _validate_api_url."""
    if value is None:
        return None
    try:
        value = value.strip()  # type: ignore[union-attr]
    except AttributeError:
        raise _UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid URL."
        ) from None
    if not value:
        return None
    try:
        parsed = urlparse(value)
    except ValueError:
        raise _UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid URL."
        ) from None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise _UsageError(
            f"Invalid value for '{option_name}': {value!r} is not a valid http/https URL."
        )
    return value


def oracle_validate_whois_server(value: Any, option_name: str = "--server") -> str:
    """Oracle for _validate_whois_server."""
    original = value
    value = value.strip()  # type: ignore[union-attr]
    if not value:
        raise _UsageError(
            f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
        )
    if "://" in value or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        raise _UsageError(
            f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
        )
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        return value
    labels = value.rstrip(".").split(".")
    if not labels or any(not label for label in labels):
        raise _UsageError(
            f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
        )
    for label in labels:
        if not all(c.isalnum() or c == "-" for c in label) or label.startswith("-") or label.endswith("-"):
            raise _UsageError(
                f"Invalid value for '{option_name}': {original!r} is not a valid WHOIS server hostname or IP address."
            )
    return value.rstrip(".").lower()


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

_VALID_REGION_LIST = sorted(_VALID_REGIONS)


def generate_s3_region_inputs() -> list[tuple[Any, str]]:
    """Generate inputs for _validate_s3_region."""
    cases: list[tuple[Any, str]] = []

    # None / blank
    cases.append((None, "none"))
    cases.append(("", "empty"))
    cases.append(("   ", "whitespace"))
    cases.append(("\t", "tab"))
    cases.append(("\n", "newline"))

    # "all" variants
    cases.append(("all", "all_lower"))
    cases.append(("ALL", "all_upper"))
    cases.append(("All", "all_mixed"))
    cases.append((" aLl ", "all_padded"))

    # Valid regions (case variants)
    for region in _VALID_REGION_LIST:
        cases.append((region, f"region_{region}"))
        cases.append((region.upper(), f"region_{region}_upper"))
        cases.append((f" {region} ", f"region_{region}_padded"))

    # Invalid regions
    cases.append(("invalid", "invalid_name"))
    cases.append(("mars-1", "invalid_planet"))
    cases.append(("us-east-99", "invalid_region_num"))
    cases.append(("us-east-1 ", "valid_region_trailing_space"))
    cases.append((" us-east-1", "valid_region_leading_space"))
    cases.append(("us-east-1\n", "valid_region_newline"))
    cases.append(("us-east-1\t", "valid_region_tab"))
    cases.append(("123", "numeric"))
    cases.append(("0", "zero"))
    cases.append(("-1", "negative"))
    cases.append(("😀", "emoji"))
    cases.append(("us–east–1", "en_dash"))
    cases.append(("us_east_1", "underscore"))

    # Very long
    cases.append(("a" * 10000, "very_long"))

    rng = random.Random(20261218)
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789-."
    for i in range(50):
        s = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 40)))
        cases.append((s, f"random_{i}"))

    return cases


def generate_dns_resolver_inputs() -> list[tuple[Any, str, str]]:
    """Generate inputs for _validate_dns_resolver: (value, option_name, desc)."""
    cases: list[tuple[Any, str, str]] = []

    # None / blank
    cases.append((None, "--resolver", "none"))
    cases.append(("", "--resolver", "empty"))
    cases.append(("   ", "--resolver", "whitespace"))

    # Valid IPv4
    cases.append(("127.0.0.1", "--resolver", "ipv4_loopback"))
    cases.append(("0.0.0.0", "--resolver", "ipv4_unspecified"))
    cases.append(("255.255.255.255", "--resolver", "ipv4_broadcast"))
    cases.append(("8.8.8.8", "--resolver", "ipv4_google"))
    cases.append(("192.168.1.1", "--resolver", "ipv4_private"))

    # Valid IPv6
    cases.append(("::1", "--resolver", "ipv6_loopback"))
    cases.append(("2001:db8::1", "--resolver", "ipv6_doc"))
    cases.append(("fe80::1", "--resolver", "ipv6_linklocal"))
    cases.append(("::", "--resolver", "ipv6_unspecified"))

    # https URLs
    cases.append(("https://dns.example/dns-query", "--resolver", "https_url"))
    cases.append(("HTTPS://EXAMPLE.COM", "--resolver", "https_upper"))
    cases.append(("https://1.2.3.4", "--resolver", "https_ip"))
    cases.append((" https://dns.example/ ", "--resolver", "https_padded"))

    # Invalid IPs
    cases.append(("999.999.999.999", "--resolver", "ipv4_octet_overflow"))
    cases.append(("1.2.3", "--resolver", "ipv4_short"))
    cases.append(("1.2.3.4.5", "--resolver", "ipv4_long"))
    cases.append(("not-an-ip", "--resolver", "not_ip"))
    cases.append(("1.2.3.4.", "--resolver", "ipv4_trailing_dot"))

    # Non-https URLs
    cases.append(("http://example.com", "--resolver", "http_url"))
    cases.append(("ftp://example.com", "--resolver", "ftp_url"))
    cases.append(("doh://example.com", "--resolver", "doh_url"))

    # Hostnames (not IPs, not https -> error)
    cases.append(("example.com", "--resolver", "hostname"))
    cases.append(("dns.google", "--resolver", "hostname_dot"))

    # Various option names
    cases.append(("127.0.0.1", "--server", "option_server"))
    cases.append(("8.8.8.8", "--dns-server", "option_dns_server"))

    rng = random.Random(20261218)
    for i in range(50):
        s = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789.:/") for _ in range(rng.randint(1, 40)))
        cases.append((s, "--resolver", f"random_{i}"))

    return cases


def generate_api_url_inputs() -> list[tuple[Any, str, str]]:
    """Generate inputs for _validate_api_url: (value, option_name, desc)."""
    cases: list[tuple[Any, str, str]] = []

    # None / blank
    cases.append((None, "--api-url", "none"))
    cases.append(("", "--api-url", "empty"))
    cases.append(("   ", "--api-url", "whitespace"))

    # Valid URLs
    cases.append(("http://example.com", "--api-url", "http_plain"))
    cases.append(("https://example.com", "--api-url", "https_plain"))
    cases.append(("http://localhost:8080/path", "--api-url", "http_port_path"))
    cases.append(("https://1.2.3.4:443/api", "--api-url", "https_ip_port_path"))
    cases.append(("http://user:pass@example.com", "--api-url", "http_auth"))
    cases.append(("https://example.com/path?q=1#frag", "--api-url", "https_query_fragment"))
    cases.append((" HTTP://Example.COM/Path ", "--api-url", "upper_padded"))
    cases.append(("https://example.com.", "--api-url", "trailing_dot"))

    # Invalid schemes
    cases.append(("ftp://example.com", "--api-url", "ftp_scheme"))
    cases.append(("doh://example.com", "--api-url", "doh_scheme"))
    cases.append(("example.com", "--api-url", "no_scheme"))
    cases.append(("//example.com", "--api-url", "protocol_relative"))

    # Missing netloc
    cases.append(("http://", "--api-url", "http_no_netloc"))
    cases.append(("https://", "--api-url", "https_no_netloc"))
    cases.append(("http:///path", "--api-url", "http_slash_path"))

    # Various option names
    cases.append(("http://example.com", "--geo-api-url", "option_geo"))

    rng = random.Random(20261218)
    for i in range(50):
        s = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789.:/?#@") for _ in range(rng.randint(1, 60)))
        cases.append((s, "--api-url", f"random_{i}"))

    return cases


def generate_whois_server_inputs() -> list[tuple[Any, str, str]]:
    """Generate inputs for _validate_whois_server: (value, option_name, desc)."""
    cases: list[tuple[Any, str, str]] = []

    # Blank / None (value is str-typed but hostile tests may pass None)
    cases.append((None, "--server", "none"))
    cases.append(("", "--server", "empty"))
    cases.append(("   ", "--server", "whitespace"))
    cases.append(("\t", "--server", "tab"))

    # Valid IPs
    cases.append(("203.0.113.5", "--server", "ipv4"))
    cases.append(("::1", "--server", "ipv6_loopback"))
    cases.append(("2001:db8::1", "--server", "ipv6_doc"))
    cases.append(("8.8.8.8", "--server", "ipv4_google"))

    # Valid hostnames
    cases.append(("whois.iana.org", "--server", "whois_iana"))
    cases.append(("example.com", "--server", "example_com"))
    cases.append(("Example.COM", "--server", "example_upper"))
    cases.append(("example.com.", "--server", "trailing_dot"))
    cases.append((" whois.iana.org ", "--server", "padded"))

    # Invalid: empty labels
    cases.append((".example.com", "--server", "leading_dot"))
    cases.append(("example..com", "--server", "double_dot"))
    cases.append(("example.com.", "--server", "trailing_dot_ok"))  # this is actually valid

    # Invalid: hyphen at start/end of label
    cases.append(("-bad.com", "--server", "hyphen_start"))
    cases.append(("bad-.com", "--server", "hyphen_end"))

    # Invalid: scheme separator
    cases.append(("http://example.com", "--server", "has_scheme_sep"))

    # Invalid: spaces/control chars
    cases.append(("host with spaces", "--server", "spaces"))
    cases.append(("host\ttab", "--server", "tab_char"))
    cases.append(("host\nnewline", "--server", "newline_char"))
    cases.append(("host\x00null", "--server", "null_byte"))
    cases.append(("host\x1f", "--server", "control_us"))
    cases.append(("host\x7f", "--server", "del"))

    # Various option names
    cases.append(("whois.iana.org", "--whois-server", "option_whois_server"))

    rng = random.Random(20261218)
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789.-:/ \\t\n"
    for i in range(50):
        s = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 40)))
        cases.append((s, "--server", f"random_{i}"))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _run_impl(func: Any, *args: Any) -> tuple[str, Any]:
    """Run an implementation function, returning ('ok', result) or ('error', message)."""
    try:
        result = func(*args)
        return ("ok", result)
    except click.UsageError as exc:
        return ("error", exc.message)
    except Exception as exc:  # noqa: BLE001
        return ("error", f"EXCEPTION {type(exc).__name__}: {exc}")


def _run_oracle(func: Any, *args: Any) -> tuple[str, Any]:
    """Run an oracle function, returning ('ok', result) or ('error', message)."""
    try:
        result = func(*args)
        return ("ok", result)
    except _UsageError as exc:
        return ("error", exc.message)
    except Exception as exc:  # noqa: BLE001
        return ("error", f"EXCEPTION {type(exc).__name__}: {exc}")


def verify_validate_s3_region() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for value, desc in generate_s3_region_inputs():
        label = f"_validate_s3_region({desc})"
        impl_status, impl_result = _run_impl(_validate_s3_region, value)
        oracle_status, oracle_result = _run_oracle(oracle_validate_s3_region, value)
        if impl_status != oracle_status:
            mismatches.append((label, f"impl={impl_status}({impl_result!r})", f"oracle={oracle_status}({oracle_result!r})"))
        elif impl_status == "ok" and impl_result != oracle_result:
            mismatches.append((label, repr(impl_result), repr(oracle_result)))
        elif impl_status == "error" and impl_result != oracle_result:
            mismatches.append((label, impl_result, oracle_result))
    return mismatches


def verify_validate_dns_resolver() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for value, option_name, desc in generate_dns_resolver_inputs():
        label = f"_validate_dns_resolver({desc})"
        impl_status, impl_result = _run_impl(_validate_dns_resolver, value, option_name)
        oracle_status, oracle_result = _run_oracle(oracle_validate_dns_resolver, value, option_name)
        if impl_status != oracle_status:
            mismatches.append((label, f"impl={impl_status}({impl_result!r})", f"oracle={oracle_status}({oracle_result!r})"))
        elif impl_status == "ok" and impl_result != oracle_result:
            mismatches.append((label, repr(impl_result), repr(oracle_result)))
        elif impl_status == "error" and impl_result != oracle_result:
            mismatches.append((label, impl_result, oracle_result))
    return mismatches


def verify_validate_api_url() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for value, option_name, desc in generate_api_url_inputs():
        label = f"_validate_api_url({desc})"
        impl_status, impl_result = _run_impl(_validate_api_url, value, option_name)
        oracle_status, oracle_result = _run_oracle(oracle_validate_api_url, value, option_name)
        if impl_status != oracle_status:
            mismatches.append((label, f"impl={impl_status}({impl_result!r})", f"oracle={oracle_status}({oracle_result!r})"))
        elif impl_status == "ok" and impl_result != oracle_result:
            mismatches.append((label, repr(impl_result), repr(oracle_result)))
        elif impl_status == "error" and impl_result != oracle_result:
            mismatches.append((label, impl_result, oracle_result))
    return mismatches


def verify_validate_whois_server() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for value, option_name, desc in generate_whois_server_inputs():
        label = f"_validate_whois_server({desc})"
        impl_status, impl_result = _run_impl(_validate_whois_server, value, option_name)
        oracle_status, oracle_result = _run_oracle(oracle_validate_whois_server, value, option_name)
        if impl_status != oracle_status:
            mismatches.append((label, f"impl={impl_status}({impl_result!r})", f"oracle={oracle_status}({oracle_result!r})"))
        elif impl_status == "ok" and impl_result != oracle_result:
            mismatches.append((label, repr(impl_result), repr(oracle_result)))
        elif impl_status == "error" and impl_result != oracle_result:
            mismatches.append((label, impl_result, oracle_result))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_validate_s3_region", verify_validate_s3_region()),
        ("_validate_dns_resolver", verify_validate_dns_resolver()),
        ("_validate_api_url", verify_validate_api_url()),
        ("_validate_whois_server", verify_validate_whois_server()),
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
    print(f"\n=== ALL CHECKS PASSED: {len(checks)} validators, 0 mismatches ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
