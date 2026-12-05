#!/usr/bin/env python3
"""Independent oracle verification for ethscan.urlcheck pure helpers.

This script verifies the pure helper functions in ethscan.urlcheck against
stdlib-only oracles over a hostile input matrix.

Functions verified:
- _normalize_url

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import sys

from ethscan.urlcheck import _normalize_url

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_normalize_url(target: str) -> str:
    """Oracle for _normalize_url using stdlib only.

    Independently re-implements: strip surrounding whitespace; if the scheme
    separator "://" is not present, prepend "https://". No network, no
    validation beyond the scheme check.
    """
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    return normalized


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────


def generate_hostile_targets() -> list[str]:
    """Generate a comprehensive matrix of hostile target strings."""
    targets: list[str] = []

    # Empty / whitespace only
    targets.extend(["", "   ", "\t\n", " \t \n ", "\t", "\n", "\r", "  "])

    # No scheme -> should get "https://" prepended
    targets.extend([
        "example.com",
        "sub.example.com",
        "localhost",
        "127.0.0.1",
        "192.168.1.1",
        "[::1]",
        "[2001:db8::1]",
        "[fe80::1]",
        "host-with-dash.com",
        "xn--bcher-kva.ch",
        "example.com:8443",
        "example.com/path",
        "example.com/path?q=1#frag",
        "example.com?q=1",
        "example.com#frag",
        ":8080",
        "user@:8080",
    ])

    # Already has a scheme -> unchanged
    targets.extend([
        "https://example.com",
        "http://example.com:8080",
        "ftp://files.example.com",
        "redis://localhost:6379",
        "ssh://git@github.com/user/repo",
        "https://[::1]:443",
        "http://user:pass@example.com",
        "HTTPS://EXAMPLE.COM",
        "Http://Example.Com:8080",
        "ReDiS://LoCaLhOsT:6379",
        "https://example.com/a b",
        "https://example.com/日本語",
        "https://exämple.com",
        "https://example.com:8443/path?q=1#frag",
    ])

    # Scheme-like but not a real separator / edge forms
    targets.extend([
        "://",
        "https://",
        "http://",
        "://example.com",
        "htps://example.com",
        "https:/example.com",
        "https:///example.com",
        ":///",
        "://?",
        "://#",
    ])

    # Leading / trailing whitespace around hosts and URLs
    targets.extend([
        "  example.com  ",
        "\thttps://example.com\t",
        " https://example.com ",
        "   https://example.com:8443   ",
    ])

    # Control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        targets.extend([
            f"host{c}name",
            f"https://host{c}name",
            f"  {c}host{c}  ",
            f"https://{c}host{c}:443",
        ])

    # Percent-encoded / unicode / very long
    targets.extend([
        "%00host",
        "host%20name",
        "１２３",
        "https://例子.测试",
        "https://example.com/" + "a" * 5000,
        "a" * 1000 + ".com",
        "https://example.com/" + "a" * 5000,
    ])

    return targets


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────


def verify_normalize_url() -> list[tuple[str, str, str]]:
    """Verify _normalize_url against the stdlib oracle.

    Returns list of mismatches: (target, our_result, oracle_result)
    """
    mismatches: list[tuple[str, str, str]] = []
    targets = generate_hostile_targets()

    # Add randomized cases for broader coverage
    rng = random.Random(20261205)
    schemes = ("http", "https", "ftp", "redis", "ssh", "ldap", "mongodb")
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "host-with-dash.com", "xn--bcher-kva.ch",
    )
    ports = ("", ":80", ":443", ":6379", ":8443", ":8080", ":9999")
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")

    for _ in range(5000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        url = f"{scheme}://{host}{port}{path}"
        targets.append(url)
        targets.append(f"{host}{port}{path}")  # no-scheme variant

    for target in targets:
        try:
            our_result = _normalize_url(target)
        except Exception as e:  # noqa: BLE001
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_normalize_url(target)

        if our_result != oracle_result:
            mismatches.append((target, str(our_result), str(oracle_result)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    print("Verifying _normalize_url...", file=sys.stderr)
    mismatches = verify_normalize_url()
    if mismatches:
        all_mismatches.extend([("_normalize_url",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
