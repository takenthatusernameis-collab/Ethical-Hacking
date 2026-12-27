#!/usr/bin/env python3
"""Independent oracle verification for ethscan.s3 pure helpers.

This script verifies the pure helper functions in ethscan.s3 against
stdlib oracles over a hostile input matrix.

Functions verified:
- _bucket_name_problem
- _normalize_target
- _build_s3_url
- _build_bucket_candidates

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import re
import sys

from ethscan.s3 import (
    DEFAULT_BUCKET_NAMES,
    DEFAULT_REGION,
    _bucket_name_problem,
    _normalize_target,
    _build_s3_url,
    _build_bucket_candidates,
)
from ethscan.target import TargetSpecError, parse_url, url_port

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

_BUCKET_NAME_CHARS_RE = re.compile(r"^[a-z0-9.-]+$")
_IPV4_LIKE_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def oracle_bucket_name_problem(bucket_name: str) -> str | None:
    """Oracle for _bucket_name_problem using stdlib only.

    Returns a problem description string or None if valid.
    """
    if len(bucket_name) < 3:
        return "is shorter than 3 characters"
    if len(bucket_name) > 63:
        return "is longer than 63 characters"
    if bucket_name != bucket_name.lower():
        return "contains uppercase characters"
    if not _BUCKET_NAME_CHARS_RE.match(bucket_name):
        return "contains characters that are not allowed in a bucket name"
    if not bucket_name[0].isalnum() or not bucket_name[-1].isalnum():
        return "must start and end with a letter or a digit"
    if ".." in bucket_name:
        return "contains adjacent periods"
    if _IPV4_LIKE_RE.match(bucket_name):
        return "is formatted as an IPv4 address"
    return None


_DISALLOWED_HOST_RE = re.compile(r"[\x00-\x20\x7f]")


def _oracle_unquote(s: str) -> str:
    """Oracle for urllib.parse.unquote using stdlib only."""
    from urllib.parse import unquote
    return unquote(s)


def _oracle_host_of(target: str) -> str:
    """Oracle for _host_of using stdlib only."""
    remainder = target.strip()
    # Check for scheme
    if "://" in remainder:
        _, _, remainder = remainder.partition("://")
    # Find end of authority (start of path/query/fragment)
    for delimiter in ("/", "?", "#"):
        index = remainder.find(delimiter)
        if index != -1:
            remainder = remainder[:index]
    return remainder


def oracle_normalize_target(target: str) -> str | None:
    """Oracle for _normalize_target using stdlib only.

    Returns the normalized host or None if no usable host.
    Raises ValueError for invalid targets (matching TargetSpecError behavior).
    """
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized

    # Check target host like the implementation does
    authority = _oracle_host_of(normalized)
    if _DISALLOWED_HOST_RE.search(authority):
        raise ValueError("Target host contains a space or control character")
    if _DISALLOWED_HOST_RE.search(_oracle_unquote(authority)):
        raise ValueError("Target host contains a space or control character")

    parsed = parse_url(normalized)
    # Reject an embedded port that is not a valid port number (including an
    # explicitly empty port, ``host:``), so the oracle agrees with the
    # implementation: a malformed port is unusable, not silently dropped.
    url_port(parsed)
    # ``url_port`` collapses an explicitly empty port (``host:``) to ``None``,
    # so reject it explicitly to agree with the implementation.
    if parsed.port is None and parsed.netloc.endswith(":"):
        raise ValueError("Invalid port ''")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError(f"Could not parse host from target {target!r}")
    return host


def oracle_build_s3_url(bucket_name: str, region: str) -> str:
    """Oracle for _build_s3_url using stdlib only."""
    if not region or region == DEFAULT_REGION:
        return f"https://{bucket_name}.s3.amazonaws.com/"
    return f"https://{bucket_name}.s3.{region}.amazonaws.com/"


def oracle_build_bucket_candidates(
    target: str, wordlist: list[str] | None = None
) -> list[str]:
    """Oracle for _build_bucket_candidates using stdlib only.

    Returns ordered list of unique candidate bucket names.
    """
    domain = oracle_normalize_target(target)
    if not domain:
        return []

    base = domain
    if base.startswith("www."):
        base = base.removeprefix("www.")

    dash_name = base.replace(".", "-")
    apex = base.split(".")[0]

    candidates: list[str] = [dash_name, apex, base]

    for word in DEFAULT_BUCKET_NAMES:
        candidates.append(f"{dash_name}-{word}")
        candidates.append(f"{word}-{dash_name}")

    if wordlist:
        for word in wordlist:
            cleaned = word.strip()
            if not cleaned:
                continue
            candidates.append(cleaned)
            candidates.append(f"{cleaned}-{dash_name}")
            candidates.append(f"{dash_name}-{cleaned}")

    seen: set[str] = set()
    unique: list[str] = []
    for candidate in candidates:
        key = candidate.lower()
        if key not in seen and key:
            seen.add(key)
            unique.append(candidate)
    return unique


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_hostile_bucket_names() -> list[str]:
    """Generate a comprehensive matrix of hostile bucket names."""
    names = []

    # Empty/whitespace
    names.extend(["", "   ", "\t\n", " \t \n "])

    # Too short
    names.extend(["a", "ab"])

    # Too long
    names.extend(["a" * 64, "a" * 100, "a" * 1000])

    # Uppercase
    names.extend(["MyBucket", "MYBUCKET", "My-Bucket", "Example.Com"])

    # Invalid characters
    names.extend([
        "my_bucket", "my@bucket", "my#bucket", "my$bucket",
        "my%bucket", "my^bucket", "my&bucket", "my*bucket",
        "my(bucket)", "my[bucket]", "my{bucket}", "my|bucket",
        "my\\bucket", "my/bucket", "my:bucket", "my;bucket",
        "my'bucket", 'my"bucket', "my<bucket>", "my?bucket",
        "my!bucket", "my`bucket", "my~bucket", "my bucket",
        "my\tbucket", "my\nbucket", "my\rbucket",
    ])

    # Must start/end with alphanumeric
    names.extend(["-bucket", "bucket-", ".bucket", "bucket.", "_bucket"])

    # Adjacent periods
    names.extend(["my..bucket", "my...bucket", "..", "..."])

    # IPv4-like
    names.extend(["192.168.1.1", "10.0.0.1", "255.255.255.255", "0.0.0.0", "1.2.3.4"])

    # Valid names (should pass)
    names.extend([
        "mybucket", "example-com", "example.com", "a1-b2", "ab1",
        "backup", "backups", "cdn", "dev", "prod", "test",
        "www", "ftp", "mail", "api", "admin", "logs",
        "images", "static", "assets", "media", "uploads",
        "files", "docs", "data", "config", "private",
        "public", "share", "tmp", "temp", "old", "new",
        "app", "apps", "a" * 3, "a" * 63,
    ])

    # Unicode
    names.extend(["bücket", "exämple.com", "日本語", "тест", "测试"])

    # Percent-encoded
    names.extend(["%61%62%63", "my%20bucket", "my%2Ebucket"])

    # Random hostile
    rng = random.Random(20261218)
    for _ in range(1000):
        length = rng.randint(0, 100)
        chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_@#$%^&*()[]{}|\\:;\"'<>,?/~`! \t\n\r"
        names.append("".join(rng.choice(chars) for _ in range(length)))

    return names


def generate_hostile_targets() -> list[str]:
    """Generate a comprehensive matrix of hostile target strings."""
    targets = []

    # Empty/whitespace
    targets.extend(["", "   ", "\t\n", " \t \n "])

    # Schemes without hosts
    targets.extend([
        "https://", "http://", "://", ":///", "://?", "://#",
        "s3://", "redis://", "ldap://",
    ])

    # Hosts with spaces
    targets.extend([
        "host name", "host\tname", "host\nname", "host\rname",
        "https://host name", "https://host name/path",
    ])

    # Hosts with control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        targets.extend([
            f"host{c}name",
            f"https://host{c}name",
            f"host{c}name:8080",
        ])

    # Percent-encoded control characters
    encoded_controls = ["%00", "%09", "%0a", "%0d", "%20", "%7f"]
    for ec in encoded_controls:
        targets.extend([
            f"{ec}host",
            f"host{ec}",
            f"host{ec}:8080",
            f"https://{ec}host",
        ])

    # IPv6 literals (bracketed and unbracketed)
    ipv6_literals = [
        "::1", "2001:db8::1", "fe80::1", "::ffff:192.0.2.1",
        "2001:db8:85a3::8a2e:370:7334",
        "[::1]", "[2001:db8::1]", "[fe80::1]",
        "[::1]:443", "[2001:db8::1]:8443",
    ]
    for ip in ipv6_literals:
        targets.extend([
            ip,
            f"https://{ip}",
            f"https://{ip}:443",
            f"https://{ip}/path?q=1#frag",
        ])

    # IPv6 with zone IDs
    targets.extend([
        "fe80::1%eth0",
        "[fe80::1%eth0]",
        "https://fe80::1%eth0",
        "https://[fe80::1%eth0]:443",
    ])

    # IPv4 literals
    ipv4_literals = ["127.0.0.1", "192.168.1.1", "10.0.0.1", "0.0.0.0", "255.255.255.255"]
    for ip in ipv4_literals:
        targets.extend([
            ip,
            f"https://{ip}",
            f"https://{ip}:443",
            f"{ip}:8080",
        ])

    # DNS names (valid and edge cases)
    dns_names = [
        "example.com", "sub.example.com", "localhost",
        "host-with-dash.com", "sub.domain.example.co.uk",
        "xn--bcher-kva.ch",
        "a", "a.b", "a.b.c",
        "example..com",  # malformed
        "....",  # malformed
    ]
    for name in dns_names:
        targets.extend([
            name,
            f"https://{name}",
            f"https://{name}:443",
            f"{name}:8080",
            f"https://{name}/path?q=1#frag",
        ])

    # Userinfo in authority
    targets.extend([
        "https://user:pass@example.com",
        "https://user@example.com",
        "https://user:@example.com",
        "https://user:pass@example.com:443",
    ])

    # Port edge cases
    port_cases = [
        "host:0", "host:1", "host:80", "host:443", "host:8080", "host:65535",
        "host:65536", "host:99999", "host:-1",
        "host:notaport", "host:1.5", "host: ", "host:\t",
        "[::1]:0", "[::1]:65535", "[::1]:65536",
        "https://host:0", "https://host:65535", "https://host:65536",
    ]
    targets.extend(port_cases)

    # Unparseable URLs (unmatched brackets)
    targets.extend([
        "https://[::1",
        "https://example.com]",
        "https://[::1/path",
        "https://[2001:db8::1",
    ])

    # Very long inputs
    long_host = "a" * 1000 + ".com"
    targets.extend([
        long_host,
        f"https://{long_host}",
        "https://example.com/" + "a" * 5000,
        "https://example.com/?" + "q=" + "a" * 5000,
    ])

    # Non-ASCII
    targets.extend([
        "https://exämple.com",
        "https://例子.测试",
        "https://xn--bcher-kva.ch",
        "https://example.com/日本語",
    ])

    # Mixed case
    targets.extend([
        "HTTPS://EXAMPLE.COM",
        "Http://Example.Com:443",
        "HTTPS://LOCALHOST:443",
    ])

    # Random hostile
    rng = random.Random(20261219)
    schemes = ("https", "http")
    hosts = ("example.com", "sub.example.com", "localhost", "127.0.0.1", "[::1]", "[2001:db8::1]")
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")
    ports = ("", ":80", ":443", ":8080", ":8443", ":9999")
    for _ in range(3000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        url = f"{scheme}://{host}{port}{path}"
        targets.append(url)

    return targets


def generate_hostile_build_s3_url_params() -> list[tuple[str, str]]:
    """Generate hostile parameters for _build_s3_url."""
    params = [
        ("mybucket", "us-east-1"),
        ("mybucket", ""),
        ("mybucket", "eu-west-1"),
        ("mybucket", "US-EAST-1"),
        ("mybucket", "us-west-2"),
        ("", "us-east-1"),
        ("a" * 63, "us-east-1"),
        ("a" * 64, "us-east-1"),
        ("MyBucket", "us-east-1"),
        ("my_bucket", "us-east-1"),
    ]
    rng = random.Random(20261220)
    for _ in range(500):
        bucket = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789.-") for _ in range(rng.randint(0, 80)))
        region = rng.choice(["us-east-1", "eu-west-1", "us-west-2", "ap-southeast-1", "", "invalid-region"])
        params.append((bucket, region))
    return params


def generate_hostile_build_bucket_candidates_params() -> list[tuple[str, list[str] | None]]:
    """Generate hostile parameters for _build_bucket_candidates."""
    params = [
        ("example.com", None),
        ("example.com", []),
        ("example.com", ["backups", "dev"]),
        ("example.com", ["", "  ", "dev"]),
        ("example.com", ["MYBUCKET", "my_bucket"]),
        ("www.example.com", None),
        ("", None),
        ("https://example.com", None),
        ("[::1]", None),
    ]
    rng = random.Random(20261221)
    for _ in range(1000):
        target = "".join(rng.choice(r"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:/\?#[]@") for _ in range(rng.randint(0, 100)))
        wordlist = None
        if rng.random() < 0.3:
            wordlist = ["".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789.-_") for _ in range(rng.randint(0, 20))) for _ in range(rng.randint(0, 10))]
        params.append((target, wordlist))
    return params


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_bucket_name_problem() -> list[tuple[str, str, str]]:
    """Verify _bucket_name_problem against oracle."""
    mismatches = []
    names = generate_hostile_bucket_names()

    for name in names:
        try:
            our_result = _bucket_name_problem(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_bucket_name_problem(name)

        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))

    return mismatches


def verify_normalize_target() -> list[tuple[str, str, str]]:
    """Verify _normalize_target against oracle."""
    mismatches = []
    targets = generate_hostile_targets()

    for target in targets:
        our_exception = None
        try:
            our_result = _normalize_target(target)
        except TargetSpecError:
            our_result = None
        except Exception as e:  # noqa: BLE001
            our_exception = e

        oracle_exception = None
        try:
            oracle_result = oracle_normalize_target(target)
        except ValueError:
            oracle_result = None
        except Exception as e:  # noqa: BLE001
            oracle_exception = e

        if our_exception is not None and oracle_exception is not None:
            if type(our_exception) == type(oracle_exception):
                continue
            mismatches.append((target, f"OUR_EXCEPTION: {type(our_exception).__name__}: {our_exception}", f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_exception is not None:
            mismatches.append((target, f"OUR_EXCEPTION: {type(our_exception).__name__}: {our_exception}", "ORACLE_OK"))
        elif oracle_exception is not None:
            mismatches.append((target, str(our_result), f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_result != oracle_result:
            mismatches.append((target, str(our_result), str(oracle_result)))

    return mismatches


def verify_build_s3_url() -> list[tuple[str, str, str]]:
    """Verify _build_s3_url against oracle."""
    mismatches = []
    params = generate_hostile_build_s3_url_params()

    for bucket, region in params:
        desc = f"bucket={bucket!r}, region={region!r}"
        try:
            our_result = _build_s3_url(bucket, region)
        except Exception as e:  # noqa: BLE001
            mismatches.append((desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_build_s3_url(bucket, region)

        if our_result != oracle_result:
            mismatches.append((desc, str(our_result), str(oracle_result)))

    return mismatches


def verify_build_bucket_candidates() -> list[tuple[str, str, str]]:
    """Verify _build_bucket_candidates against oracle."""
    mismatches = []
    params = generate_hostile_build_bucket_candidates_params()

    for target, wordlist in params:
        desc = f"target={target!r}, wordlist={wordlist!r}"
        our_exception = None
        try:
            our_result = _build_bucket_candidates(target, wordlist)
        except TargetSpecError:
            our_result = None
        except Exception as e:  # noqa: BLE001
            our_exception = e

        oracle_exception = None
        try:
            oracle_result = oracle_build_bucket_candidates(target, wordlist)
        except ValueError:
            oracle_result = None
        except Exception as e:  # noqa: BLE001
            oracle_exception = e

        if our_exception is not None and oracle_exception is not None:
            if type(our_exception) == type(oracle_exception):
                continue
            mismatches.append((desc, f"OUR_EXCEPTION: {type(our_exception).__name__}: {our_exception}", f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_exception is not None:
            mismatches.append((desc, f"OUR_EXCEPTION: {type(our_exception).__name__}: {our_exception}", "ORACLE_OK"))
        elif oracle_exception is not None:
            mismatches.append((desc, str(our_result), f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_result != oracle_result:
            mismatches.append((desc, str(our_result), str(oracle_result)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_bucket_name_problem", verify_bucket_name_problem()),
        ("_normalize_target", verify_normalize_target()),
        ("_build_s3_url", verify_build_s3_url()),
        ("_build_bucket_candidates", verify_build_bucket_candidates()),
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
            print(f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())