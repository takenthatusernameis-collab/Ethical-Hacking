"""Oracle verification tests for ethscan.target pure helpers.

These tests verify the pure helper functions in ethscan.target against
stdlib oracles (ipaddress, urllib.parse, re) over a hostile input matrix.

Functions verified:
- normalize_host
- parse_url
- check_port
- url_port
- check_target_port
- check_target_host
- check_target_path
- strip_userinfo
- format_host_header
"""

from __future__ import annotations

import ipaddress
import random
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse, ParseResult

import pytest

from ethscan.target import (
    TargetSpecError,
    check_port,
    check_target_host,
    check_target_path,
    check_target_port,
    format_host_header,
    normalize_host,
    parse_url,
    strip_userinfo,
    url_port,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

_DISALLOWED_HOST_RE = re.compile(r"[\x00-\x20\x7f]")


def oracle_normalize_host(target: str, default_scheme: str = "https://") -> str | None:
    """Oracle for normalize_host using stdlib only.

    Returns the normalized host, or None if the target has no usable host.
    Raises TargetSpecError if ``target`` is not a string.
    """
    if not isinstance(target, str):
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    normalized = target.strip()
    if "://" not in normalized:
        normalized = default_scheme + normalized

    try:
        parsed = urlparse(normalized)
    except ValueError:
        return None

    # Handle unbracketed IPv6 in authority (stdlib misparses this)
    netloc = parsed.netloc
    if netloc and "[" not in netloc:
        # Keep the userinfo out of the bracketing so the host is not
        # truncated, then restore it on the bracketed authority.
        userinfo = ""
        authority = netloc
        if "@" in authority:
            userinfo, _, authority = authority.rpartition("@")
            userinfo += "@"
        # Check if the authority is an IPv6 literal (possibly with port)
        port_part = None
        host_part = authority
        if ":" in authority:
            head, _, tail = authority.rpartition(":")
            if tail and tail.isdigit():
                port_part = tail
                host_part = head
        candidates = [host_part, authority]
        for candidate in candidates:
            try:
                ip = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            if isinstance(ip, ipaddress.IPv6Address):
                # Rebuild the authority with bracketed IPv6, restoring userinfo
                if candidate == authority:
                    new_netloc = f"[{candidate}]"
                else:
                    new_netloc = f"[{candidate}]:{port_part or ''}"
                parsed = parsed._replace(netloc=f"{userinfo}{new_netloc}")
                break

    host = (parsed.hostname or "").lower()
    return host if host else None


def oracle_parse_url(url: str) -> ParseResult | None:
    """Oracle for parse_url using stdlib only.

    Returns the parsed URL with IPv6 bracketing applied, or None if unparsable.
    Does NOT validate the port - that's done by url_port separately.
    Raises TargetSpecError if ``url`` is not a string.
    """
    if not isinstance(url, str):
        raise TargetSpecError(f"Could not parse host from target {url!r}")
    try:
        parsed = urlparse(url)
    except ValueError:
        return None

    netloc = parsed.netloc
    if netloc and "[" not in netloc:
        # Keep the userinfo out of the bracketing so the host is not
        # truncated, then restore it on the bracketed authority.
        userinfo = ""
        authority = netloc
        if "@" in authority:
            userinfo, _, authority = authority.rpartition("@")
            userinfo += "@"
        port_part = None
        host_part = authority
        if ":" in authority:
            head, _, tail = authority.rpartition(":")
            if tail and tail.isdigit():
                port_part = tail
                host_part = head
        candidates = [host_part, authority]
        for candidate in candidates:
            try:
                ip = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            if isinstance(ip, ipaddress.IPv6Address):
                if candidate == authority:
                    new_netloc = f"[{candidate}]"
                else:
                    new_netloc = f"[{candidate}]:{port_part or ''}"
                parsed = parsed._replace(netloc=f"{userinfo}{new_netloc}")
                break

    return parsed


def oracle_check_port(port: int | str) -> int | None:
    """Oracle for check_port using stdlib only.

    Returns the port number if valid, None if invalid. Raises
    TargetSpecError for inputs that are neither text nor an int, mirroring
    the implementation's documented contract.
    """
    if not isinstance(port, (str, int)):
        raise TargetSpecError(f"Invalid port {port!r}")
    try:
        if isinstance(port, str):
            value = int(port)
        else:
            value = port
    except ValueError:
        return None

    if value < 0 or value > 65535:
        return None

    return value


def oracle_check_target_host(target: str) -> bool:
    """Oracle for check_target_host using stdlib only.

    Returns True if host is acceptable (no spaces/control chars), False otherwise.
    Raises TargetSpecError if ``target`` is not a string.
    """
    if not isinstance(target, str):
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    from urllib.parse import unquote

    authority = target.strip()
    scheme_re = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")
    scheme = scheme_re.match(authority)
    if scheme is not None:
        authority = authority[scheme.end():]
    for delimiter in ("/", "?", "#"):
        index = authority.find(delimiter)
        if index != -1:
            authority = authority[:index]

    if _DISALLOWED_HOST_RE.search(authority):
        return False
    if _DISALLOWED_HOST_RE.search(unquote(authority)):
        return False
    return True


def oracle_check_target_path(target: str) -> bool:
    """Oracle for check_target_path using stdlib only.

    Returns True if path is acceptable, False otherwise.
    Raises TargetSpecError if ``target`` is not a string.
    """
    if not isinstance(target, str):
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    remainder = target.strip()
    scheme_re = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")
    scheme = scheme_re.match(remainder)
    if scheme is not None:
        remainder = remainder[scheme.end():]

    # The fragment is not sent to the server, so it is excluded first. The
    # request target starts at the first '/' or the first '?', whichever comes
    # first; a slash inside the query is not mistaken for the path.
    fragment = remainder.find("#")
    if fragment != -1:
        remainder = remainder[:fragment]
    start = len(remainder)
    for delimiter in ("/", "?"):
        index = remainder.find(delimiter)
        if index != -1 and index < start:
            start = index
    if start == len(remainder):
        path_part = ""
    else:
        path_part = remainder[start:]

    if path_part and _DISALLOWED_HOST_RE.search(path_part):
        return False
    return True


def oracle_check_target_port(target: str) -> None:
    """Oracle for check_target_port using stdlib only.

    Raises TargetSpecError if the target is not a string or carries a port
    that is not a valid port number.
    """
    if not isinstance(target, str):
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    parsed = oracle_parse_url(normalized)
    if parsed is None:
        raise TargetSpecError("Invalid URL")
    try:
        parsed.port  # noqa: B018
    except ValueError as exc:
        raise TargetSpecError(str(exc)) from exc


def oracle_strip_userinfo(url: str) -> str:
    """Oracle for strip_userinfo using stdlib only.

    Raises TargetSpecError if ``url`` is not a string.
    """
    if not isinstance(url, str):
        raise TargetSpecError(f"Could not parse host from target {url!r}")
    scheme, separator, remainder = url.partition("://")
    if not separator:
        scheme, remainder = "", url
    end = len(remainder)
    for delimiter in ("/", "?", "#"):
        index = remainder.find(delimiter)
        if index != -1 and index < end:
            end = index
    authority = remainder[:end]
    if "@" not in authority:
        return url
    host = authority.rsplit("@", 1)[1]
    return f"{scheme}{separator}{host}{remainder[end:]}"


def oracle_format_host_header(host: str) -> str:
    """Oracle for format_host_header using stdlib only.

    Raises TargetSpecError if ``host`` is not a string.
    """
    if not isinstance(host, str):
        raise TargetSpecError(f"Could not parse host from target {host!r}")
    candidate = host.strip()
    if not candidate or candidate.startswith("["):
        return candidate
    if "%" in candidate:
        candidate = candidate.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return host
    if isinstance(ip, ipaddress.IPv6Address):
        return f"[{candidate}]"
    return host


def oracle_url_port(parsed: ParseResult) -> int | None:
    """Oracle for url_port using stdlib only.

    Returns the port number if valid, None if invalid (no port or unparsable).
    """
    try:
        return parsed.port
    except ValueError:
        return None


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_hostile_targets() -> list[str]:
    """Generate a comprehensive matrix of hostile target strings."""
    targets = []

    # Empty/whitespace
    targets.extend(["", "   ", "\t\n", " \t \n "])

    # Schemes without hosts
    targets.extend([
        "http://", "https://", "redis://", "ftp://", "ssh://",
        "://", ":///", "://?", "://#",
    ])

    # Hosts with spaces
    targets.extend([
        "host name", "host\tname", "host\nname", "host\rname",
        " https://host name", "http://host name", "redis://host name",
        "host name:443", "https://host name:8443",
    ])

    # Hosts with control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        targets.extend([
            f"host{c}name",
            f"https://host{c}name",
            f"host{c}name:443",
            f"https://host{c}name:8443",
        ])

    # Percent-encoded control characters in host
    encoded_controls = ["%00", "%09", "%0a", "%0d", "%20", "%7f"]
    for ec in encoded_controls:
        targets.extend([
            f"{ec}host",
            f"host{ec}",
            f"host{ec}:443",
            f"https://{ec}host",
            f"https://host{ec}:8443",
        ])

    # IPv6 literals (bracketed and unbracketed)
    ipv6_literals = [
        "::1", "2001:db8::1", "fe80::1", "::ffff:192.0.2.1",
        "2001:db8:85a3::8a2e:370:7334",  # ends with :7334
        "[::1]", "[2001:db8::1]", "[fe80::1]",
        "[::1]:443", "[2001:db8::1]:8080",
    ]
    for ip in ipv6_literals:
        targets.extend([
            ip,
            f"https://{ip}",
            f"http://{ip}:8080",
            f"redis://{ip}:6379",
            f"{ip}/path",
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
            f"http://{ip}:8080",
            f"{ip}:443",
            f"https://{ip}:8443/path",
        ])

    # DNS names (valid and edge cases)
    dns_names = [
        "example.com", "sub.example.com", "localhost",
        "host-with-dash.com", "sub.domain.example.co.uk",
        "xn--bcher-kva.ch",  # IDN
        "a", "a.b", "a.b.c",
        "example..com",  # malformed
        "....",  # malformed
    ]
    for name in dns_names:
        targets.extend([
            name,
            f"https://{name}",
            f"http://{name}:8080",
            f"{name}:443",
            f"https://{name}/path?q=1#frag",
        ])

    # Userinfo in authority
    userinfo_cases = [
        "user:pass@example.com",
        "user@example.com",
        "user:@example.com",
        "https://user:pass@example.com",
        "https://user@example.com/path?q=1#frag",
        "ftp://user:pass@files.example.com",
        "ssh://git@github.com/user/repo",
    ]
    targets.extend(userinfo_cases)

    # Path/query with spaces and control chars
    path_hostile = [
        "https://example.com/a b",
        "https://example.com/a\tb",
        "https://example.com/a\nb",
        "https://example.com/ho\x00st",
        "https://example.com/path\x7f",
        "https://example.com/?q=a b",
        "https://example.com/?q=a\tb",
        "http://example.com/a b",
        "example.com/a b",
        "https://example.com?q=a b",
    ]
    targets.extend(path_hostile)

    # Valid paths (should be accepted)
    path_valid = [
        "https://example.com/path",
        "https://example.com/a%20b",
        "https://example.com/?q=1",
        "https://example.com/path?query=1",
        "https://example.com/path#frag",
        "https://example.com/path?query=1#frag",
        "https://example.com?q=1",
        "https://example.com?q=1#frag",
    ]
    targets.extend(path_valid)

    # Port edge cases
    port_cases = [
        "host:0", "host:1", "host:80", "host:443", "host:65535",
        "host:65536", "host:99999", "host:-1",
        "host:notaport", "host:1.5", "host: ", "host:\t",
        "[::1]:0", "[::1]:65535", "[::1]:65536",
        "https://host:0", "https://host:65535", "https://host:65536",
    ]
    targets.extend(port_cases)

    # Unparseable URLs (unmatched brackets)
    targets.extend([
        "http://[::1",
        "https://[::1",
        "http://example.com]",
        "http://[::1/path",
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
        "Http://Example.Com:8080",
        "ReDiS://LoCaLhOsT:6379",
    ])

    return targets


def generate_hostile_ports() -> list[Any]:
    """Generate hostile port inputs."""
    ports: list[Any] = []

    # Valid range
    ports.extend(range(-10, 65545))  # covers boundaries

    # String forms
    for p in (-1, 0, 1, 80, 443, 65535, 65536, 99999):
        ports.append(str(p))

    # Non-numeric strings
    ports.extend(["notaport", "1.5", "", " ", "\t", "\n", "80\x00", "①②③"])

    # Unicode digits (accepted by Python's int())
    ports.extend(["１２３", "٠١٢", "०१२"])  # fullwidth, Arabic-Indic, Devanagari

    # Very large numbers
    ports.extend([10**10, 10**20, str(10**10), str(10**20)])

    # Negative strings
    ports.extend(["-1", "-100", "-65536"])

    # Non-string, non-int inputs (the documented TargetSpecError case)
    ports.extend([None, 1.5, b"80"])

    return ports


def generate_hostile_hosts() -> list[str]:
    """Generate hostile host inputs for check_target_host."""
    hosts = []

    # Empty/whitespace
    hosts.extend(["", "   ", "\t\n"])

    # With spaces
    hosts.extend(["host name", " host", "host ", "hos t", "h o s t"])

    # With control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        hosts.extend([f"host{c}name", f"{c}host", f"host{c}"])

    # Percent-encoded
    encoded = ["%00", "%09", "%0a", "%0d", "%20", "%7f"]
    for e in encoded:
        hosts.extend([f"{e}host", f"host{e}", f"https://{e}host", f"host{e}:443"])

    # Valid hosts
    hosts.extend([
        "example.com", "localhost", "127.0.0.1", "::1", "[::1]",
        "sub.example.com", "host-with-dash.com", "fe80::1%eth0",
    ])

    # With schemes
    for h in ["example.com", "host name", "host\x00name"]:
        hosts.extend([f"https://{h}", f"http://{h}:8080", f"redis://{h}"])

    # Very long
    hosts.append("a" * 10000)

    return hosts


def generate_hostile_paths() -> list[str]:
    """Generate hostile path inputs for check_target_path."""
    paths = []

    # Valid paths (should pass)
    paths.extend([
        "example.com",
        "https://example.com",
        "https://example.com/",
        "https://example.com/path",
        "https://example.com/a%20b",
        "https://example.com/?q=1",
        "https://example.com/path?query=1",
        "https://example.com/path#frag",
        "https://example.com/path?query=1#frag",
    ])

    # Paths with spaces
    paths.extend([
        "https://example.com/a b",
        "https://example.com/a\tb",
        "https://example.com/a\nb",
        "https://example.com/a\rb",
        "https://example.com/ho\x00st",
        "https://example.com/path\x7f",
        "http://example.com/a b",
        "example.com/a b",
    ])

    # Query strings with spaces
    paths.extend([
        "https://example.com/?q=a b",
        "https://example.com/?q=a\tb",
        "https://example.com/path?q=a b",
        "https://example.com?q=a b",
    ])

    # Fragments with spaces (should be accepted - not sent to server)
    paths.extend([
        "https://example.com/path#has space",
        "https://example.com/path#tab\there",
        "https://example.com/#frag ment",
    ])

    # Percent-encoded in path (should be accepted - raw check only)
    paths.extend([
        "https://example.com/%00encoded",
        "https://example.com/a%20b",
        "https://example.com/%00%09%0a",
    ])

    # Very long
    paths.append("https://example.com/" + "a" * 10000)

    return paths


def generate_hostile_urls_for_strip_userinfo() -> list[str]:
    """Generate hostile URLs for strip_userinfo."""
    urls = []

    # Basic cases
    urls.extend([
        "http://user:pass@example.com",
        "https://user:pass@example.com/path?q=1#frag",
        "https://user@example.com",
        "user:pass@example.com",
        "user@example.com",
        "https://example.com",
        "https://example.com/path",
        "https://example.com:8443",
        "https://[::1]:443",
        "https://example.com/a@b",
        "example.com",
    ])

    # Edge cases
    urls.extend([
        "http://:@example.com",  # empty user, empty pass
        "http://user:@example.com",  # empty pass
        "http://:pass@example.com",  # empty user
        "https://user:pass@example.com:8080/path?q=1#frag",
        "ftp://user:pass@files.example.com",
        "ssh://git@github.com/user/repo",
        "https://user:pass@[::1]:443",
        "https://user:pass@fe80::1%eth0",
    ])

    # Multiple @ in path (should only strip first @ in authority)
    urls.extend([
        "https://example.com/user@domain.com",
        "https://user:pass@example.com/path@more",
        "https://example.com/a@b/c@d",
    ])

    # No scheme
    urls.extend([
        "user:pass@example.com/path",
        "user@example.com?query=1",
    ])

    return urls


def generate_hostile_hosts_for_format() -> list[str]:
    """Generate hostile host inputs for format_host_header."""
    hosts = []

    # IPv6 literals (should be bracketed)
    hosts.extend(["::1", "2001:db8::1", "fe80::1", "::ffff:192.0.2.1"])

    # Already bracketed (should stay same)
    hosts.extend(["[::1]", "[2001:db8::1]", "[fe80::1]"])

    # IPv6 with zone IDs (zone should be stripped)
    hosts.extend(["fe80::1%eth0", "fe80::1%en0", "[fe80::1%eth0]"])

    # IPv4 literals (should stay same)
    hosts.extend(["127.0.0.1", "192.168.1.1", "10.0.0.1", "0.0.0.0", "255.255.255.255"])

    # DNS names (should stay same)
    hosts.extend(["example.com", "localhost", "sub.example.com", "host-with-dash.com"])

    # Empty/whitespace
    hosts.extend(["", "   ", "\t\n"])

    # Invalid/weird
    hosts.extend(["notanip", "2001:db8::1::2", ":::", "host\x00name"])

    # Already bracketed with zone ID (weird but handle gracefully)
    hosts.extend(["[fe80::1%eth0]", "[::1%eth0]"])

    return hosts


def generate_check_target_port_targets() -> list[str]:
    """Generate a string matrix focused on port validation for check_target_port.

    Targets with a valid or absent port are accepted (no error); targets with an
    out-of-range or non-numeric port, or an unparsable authority, are rejected
    with TargetSpecError by both the implementation and the oracle.
    """
    targets = []

    # No port at all (should be accepted)
    targets.extend([
        "example.com",
        "https://example.com",
        "example.com/path?q=1#frag",
        "localhost",
        "127.0.0.1",
        "https://",
        "",
        "   ",
        "\t\n",
    ])

    # Valid ports (should be accepted)
    valid_ports = ["0", "1", "80", "443", "8080", "65535"]
    for p in valid_ports:
        targets.extend([
            f"example.com:{p}",
            f"https://example.com:{p}",
            f"http://example.com:{p}/path?q=1#frag",
        ])

    # Invalid ports (should raise TargetSpecError)
    invalid_ports = ["65536", "99999", "-1", "notaport", "1.5", " ", "\t", ""]
    for p in invalid_ports:
        targets.extend([
            f"example.com:{p}",
            f"https://example.com:{p}",
        ])

    # Bracketed IPv6 with and without port
    targets.extend([
        "[::1]",
        "[::1]:443",
        "[::1]:0",
        "[::1]:65535",
        "[::1]:65536",  # invalid
        "https://[::1]:443",
        "https://[::1]:65536",  # invalid
        "2001:db8::1",
        "[2001:db8::1]:443",
        "[2001:db8::1]:99999",  # invalid
    ])

    # Zone IDs
    targets.extend([
        "fe80::1%eth0",
        "fe80::1%eth0:443",
        "https://fe80::1%eth0:443",
        "[fe80::1%eth0]",
    ])

    # Userinfo with port
    targets.extend([
        "user:pass@example.com:443",
        "https://user:pass@example.com:443",
        "https://user:pass@example.com:65536",  # invalid
    ])

    # Unmatched brackets (unparsable authority -> TargetSpecError on both sides)
    targets.extend([
        "http://[::1",
        "https://[::1",
        "http://example.com]",
        "http://[::1/path",
        "https://[2001:db8::1",
    ])

    # Randomized host:port combos for broader coverage
    rng = random.Random(20261126 + 3)
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "host-with-dash.com", "xn--bcher-kva.ch",
    )
    ports = ("", ":0", ":80", ":443", ":6379", ":65535", ":65536",
             ":notaport", ":1.5", ":-1")
    schemes = ("http", "https", "redis", "ftp", "ssh")
    userinfos = ("", "user:", "user:pass", "user@")
    for _ in range(3000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        userinfo = rng.choice(userinfos)
        if userinfo:
            auth = f"{userinfo}@{host}{port}"
        else:
            auth = f"{host}{port}"
        targets.append(f"{scheme}://{auth}")
        targets.append(f"{host}{port}")

    return targets


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_normalize_host() -> list[tuple[str, str, str]]:
    """Verify normalize_host against oracle.

    Returns list of mismatches: (target, our_result, oracle_result)
    """
    mismatches = []
    targets = generate_hostile_targets()

    # Add random targets for broader coverage
    rng = random.Random(20261126)
    schemes = ("http", "https", "redis", "ftp", "ssh", "ldap", "smtp", "mongodb")
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "host-with-dash.com", "xn--bcher-kva.ch",
    )
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")
    ports = ("", ":80", ":443", ":6379", ":8443", ":8080", ":9999")
    userinfos = ("", "user:", "user:pass", "user@")

    for _ in range(5000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        userinfo = rng.choice(userinfos)

        if userinfo:
            auth = f"{userinfo}@{host}{port}"
        else:
            auth = f"{host}{port}"
        url = f"{scheme}://{auth}{path}"
        targets.append(url)

    for target in targets:
        try:
            our_result = normalize_host(target)
        except TargetSpecError:
            our_result = None
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_normalize_host(target)

        if our_result != oracle_result:
            mismatches.append((target, str(our_result), str(oracle_result)))

    return mismatches


def verify_parse_url() -> list[tuple[str, str, str]]:
    """Verify parse_url against oracle.

    Returns list of mismatches: (url, our_netloc, oracle_netloc)
    """
    mismatches = []
    targets = generate_hostile_targets()

    # Add more URL-specific cases
    rng = random.Random(20261126 + 1)
    schemes = ("http", "https", "redis", "ftp", "ssh", "ldap", "smtp", "mongodb")
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "host-with-dash.com", "xn--bcher-kva.ch", "2001:db8::1", "::1", "fe80::1",
    )
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")
    ports = ("", ":80", ":443", ":6379", ":8443", ":8080", ":9999")
    userinfos = ("", "user:", "user:pass", "user@")

    for _ in range(5000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        userinfo = rng.choice(userinfos)

        if userinfo:
            auth = f"{userinfo}@{host}{port}"
        else:
            auth = f"{host}{port}"
        url = f"{scheme}://{auth}{path}"
        targets.append(url)

    for url in targets:
        try:
            our_parsed = parse_url(url)
            # Don't access .port here - that's validated by url_port separately
            our_result = (our_parsed.scheme, our_parsed.netloc, our_parsed.path,
                         our_parsed.query, our_parsed.fragment, our_parsed.hostname)
        except TargetSpecError:
            our_result = None
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((url, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_parsed = oracle_parse_url(url)
        if oracle_parsed is None:
            oracle_result = None
        else:
            oracle_result = (oracle_parsed.scheme, oracle_parsed.netloc, oracle_parsed.path,
                            oracle_parsed.query, oracle_parsed.fragment, oracle_parsed.hostname)

        if our_result != oracle_result:
            mismatches.append((url, str(our_result), str(oracle_result)))

    return mismatches


def verify_check_port() -> list[tuple[str, str, str]]:
    """Verify check_port against oracle.

    Returns list of mismatches: (port_input, our_result, oracle_result)
    """
    mismatches = []
    ports = generate_hostile_ports()

    for port in ports:
        port_str = repr(port)

        try:
            our_result = check_port(port)
        except TargetSpecError:
            our_result = None
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((port_str, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        try:
            oracle_result = oracle_check_port(port)
        except TargetSpecError:
            oracle_result = None

        if our_result != oracle_result:
            mismatches.append((port_str, str(our_result), str(oracle_result)))

    return mismatches


def verify_url_port() -> list[tuple[str, str, str]]:
    """Verify url_port against oracle.

    Returns list of mismatches: (url, our_result, oracle_result)
    """
    mismatches = []
    targets = generate_hostile_targets()

    # Add more URL-specific cases
    rng = random.Random(20261126 + 2)
    schemes = ("http", "https", "redis", "ftp", "ssh", "ldap", "smtp", "mongodb")
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "host-with-dash.com", "xn--bcher-kva.ch", "2001:db8::1", "::1", "fe80::1",
    )
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")
    ports = ("", ":80", ":443", ":6379", ":8443", ":8080", ":9999", ":notaport", ":65536", ":-1")
    userinfos = ("", "user:", "user:pass", "user@")

    for _ in range(5000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        userinfo = rng.choice(userinfos)

        if userinfo:
            auth = f"{userinfo}@{host}{port}"
        else:
            auth = f"{host}{port}"
        url = f"{scheme}://{auth}{path}"
        targets.append(url)

    for url in targets:
        try:
            our_parsed = parse_url(url)
            try:
                our_result: int | str | None = url_port(our_parsed)
            except TargetSpecError:
                our_result = None
        except TargetSpecError:
            # parse_url failed, so url_port wouldn't be called
            our_result = "PARSE_FAILED"
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((url, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_parsed = oracle_parse_url(url)
        if oracle_parsed is None:
            oracle_result: int | str | None = "PARSE_FAILED"
        else:
            oracle_result = oracle_url_port(oracle_parsed)

        if our_result != oracle_result:
            mismatches.append((url, str(our_result), str(oracle_result)))

    return mismatches


def verify_check_target_host() -> list[tuple[str, str, str]]:
    """Verify check_target_host against oracle.

    Returns list of mismatches: (target, our_result, oracle_result)
    where result is True (accepted) or False (rejected)
    """
    mismatches = []
    targets = generate_hostile_hosts()

    for target in targets:
        try:
            check_target_host(target)
            our_result = True
        except TargetSpecError:
            our_result = False
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_check_target_host(target)

        if our_result != oracle_result:
            mismatches.append((target, str(our_result), str(oracle_result)))

    return mismatches


def verify_check_target_path() -> list[tuple[str, str, str]]:
    """Verify check_target_path against oracle.

    Returns list of mismatches: (target, our_result, oracle_result)
    where result is True (accepted) or False (rejected)
    """
    mismatches = []
    targets = generate_hostile_paths()

    for target in targets:
        try:
            check_target_path(target)
            our_result = True
        except TargetSpecError:
            our_result = False
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_check_target_path(target)

        if our_result != oracle_result:
            mismatches.append((target, str(our_result), str(oracle_result)))

    return mismatches


def verify_strip_userinfo() -> list[tuple[str, str, str]]:
    """Verify strip_userinfo against oracle.

    Returns list of mismatches: (url, our_result, oracle_result)
    """
    mismatches = []
    urls = generate_hostile_urls_for_strip_userinfo()

    for url in urls:
        try:
            our_result = strip_userinfo(url)
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((url, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_strip_userinfo(url)

        if our_result != oracle_result:
            mismatches.append((url, our_result, oracle_result))

    return mismatches


def verify_format_host_header() -> list[tuple[str, str, str]]:
    """Verify format_host_header against oracle.

    Returns list of mismatches: (host, our_result, oracle_result)
    """
    mismatches = []
    hosts = generate_hostile_hosts_for_format()

    for host in hosts:
        try:
            our_result = format_host_header(host)
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((host, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_format_host_header(host)

        if our_result != oracle_result:
            mismatches.append((host, our_result, oracle_result))

    return mismatches


def verify_check_target_port() -> list[tuple[str, str, str]]:
    """Verify check_target_port against oracle over a string matrix.

    Compares whether check_target_port and oracle_check_target_port agree on
    accepting (no error) or rejecting (TargetSpecError) each target.

    Returns list of mismatches: (target, our_result, oracle_result)
    """
    mismatches = []
    targets = generate_check_target_port_targets()

    for target in targets:
        try:
            check_target_port(target)
            our_result = "OK"
        except TargetSpecError:
            our_result = "TargetSpecError"
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        try:
            oracle_check_target_port(target)
            oracle_result = "OK"
        except TargetSpecError:
            oracle_result = "TargetSpecError"
        except (ValueError, TypeError, AttributeError) as e:
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        if our_result != oracle_result:
            mismatches.append((target, our_result, oracle_result))

    return mismatches


# (helper name, implementation, oracle, non-string inputs)
_NON_STRING_VERIFY_CASES: tuple[
    tuple[str, Callable[[Any], Any], Callable[[Any], Any], tuple[Any, ...]],
    ...,
] = (
    ("parse_url", parse_url, oracle_parse_url, (None, 123, 1.5, b"https://example.com")),
    ("strip_userinfo", strip_userinfo, oracle_strip_userinfo, (None, 123, 1.5)),
    ("check_target_path", check_target_path, oracle_check_target_path, (None, 123, 1.5)),
    ("check_target_host", check_target_host, oracle_check_target_host, (None, 123, 1.5)),
    ("check_target_port", check_target_port, oracle_check_target_port, (None, 123, 1.5)),
    ("normalize_host", normalize_host, oracle_normalize_host, (None, 123, 1.5)),
    ("format_host_header", format_host_header, oracle_format_host_header, (None, 123, 1.5)),
)

_NON_STRING_CASES: tuple[
    tuple[Callable[[Any], Any], Callable[[Any], Any], Any],
    ...,
] = tuple(
    (impl, oracle, value)
    for _, impl, oracle, values in _NON_STRING_VERIFY_CASES
    for value in values
)


def verify_non_string_inputs() -> list[tuple[str, str, str]]:
    """Verify that every public target helper rejects non-string inputs.

    Both the implementation and its oracle must raise TargetSpecError. A
    missing guard or a non-TargetSpecError escape is a mismatch; these inputs
    are never recorded as ORACLE_N/A.

    Returns list of mismatches: (helper, input, description).
    """
    mismatches = []
    for name, impl, oracle, values in _NON_STRING_VERIFY_CASES:
        for value in values:
            try:
                impl(value)
            except TargetSpecError:
                impl_result = "TargetSpecError"
            except Exception as e:  # noqa: BLE001
                impl_result = f"EXCEPTION: {type(e).__name__}: {e}"
            else:
                impl_result = "NO_ERROR"

            try:
                oracle(value)
            except TargetSpecError:
                oracle_result = "TargetSpecError"
            except Exception as e:  # noqa: BLE001
                oracle_result = f"EXCEPTION: {type(e).__name__}: {e}"
            else:
                oracle_result = "NO_ERROR"

            if impl_result != "TargetSpecError" or oracle_result != "TargetSpecError":
                mismatches.append((name, repr(value), f"ours={impl_result}, oracle={oracle_result}"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Tests
# ──────────────────────────────────────────────────────────────────────────────

def test_normalize_host_matches_oracle() -> None:
    """normalize_host output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_normalize_host()
    if mismatches:
        details = "\n".join(
            f"  normalize_host({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"normalize_host has {len(mismatches)} mismatches:\n{details}")


def test_parse_url_matches_oracle() -> None:
    """parse_url output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_parse_url()
    if mismatches:
        details = "\n".join(
            f"  parse_url({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"parse_url has {len(mismatches)} mismatches:\n{details}")


def test_check_port_matches_oracle() -> None:
    """check_port output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_check_port()
    if mismatches:
        details = "\n".join(
            f"  check_port({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"check_port has {len(mismatches)} mismatches:\n{details}")


@pytest.mark.parametrize("port", [None, 1.5, b"80", object()])
def test_oracle_check_port_raises_target_spec_error_for_non_numeric_inputs(port: object) -> None:
    """oracle_check_port rejects non-string, non-int inputs, mirroring check_port."""
    with pytest.raises(TargetSpecError) as excinfo:
        oracle_check_port(port)  # type: ignore[arg-type]
    assert str(excinfo.value) == f"Invalid port {port!r}"


def test_standalone_oracle_verifier_passes() -> None:
    """The shipped standalone checker exits 0 and reports all verifications OK."""
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, str(root / "oracle_verify_target.py")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert "ALL VERIFICATIONS PASSED" in proc.stderr
    assert "Verifying oracle check_port type guard...\n  OK" in proc.stderr


def test_standalone_guard_catches_dropped_oracle_guard(monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: N803
    """Monkeypatching a dropped oracle guard must make the standalone verifier fail.

    Control call: the clean guard returns [] and raises TargetSpecError for
    non-str/non-int inputs. With the guard dropped (returns None), exactly 4
    mismatches are reported, all expected TargetSpecError. This prevents a
    future silent regression of the type-guard contract.
    """
    import oracle_verify_target as mod

    assert mod.verify_oracle_check_port_type_guard() == []
    real = mod.oracle_check_port

    def broken(port: object) -> int | None:
        if not isinstance(port, (str, int)):
            return None
        return real(port)

    monkeypatch.setattr(mod, "oracle_check_port", broken)
    mismatches = mod.verify_oracle_check_port_type_guard()
    assert len(mismatches) == 4
    assert all(m[2] == "TargetSpecError" for m in mismatches)


def test_url_port_matches_oracle() -> None:
    """url_port output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_url_port()
    if mismatches:
        details = "\n".join(
            f"  url_port({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"url_port has {len(mismatches)} mismatches:\n{details}")


def test_check_target_host_matches_oracle() -> None:
    """check_target_host output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_check_target_host()
    if mismatches:
        details = "\n".join(
            f"  check_target_host({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"check_target_host has {len(mismatches)} mismatches:\n{details}")


def test_check_target_path_matches_oracle() -> None:
    """check_target_path output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_check_target_path()
    if mismatches:
        details = "\n".join(
            f"  check_target_path({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"check_target_path has {len(mismatches)} mismatches:\n{details}")


_PATH_QUERY_SLASH_CASES: tuple[tuple[str, bool], ...] = (
    # A slash inside the query is not the path start: a space or control
    # character before it is still in the request target and must be rejected.
    ("https://example.com?q=a b/path", True),
    ("https://example.com?q=a\tb/path", True),
    ("https://example.com?q=a\x00b/path", True),
    ("https://example.com?x/y z", True),
    ("https://example.com?x\ty/z", True),
    # A clean query containing a slash is valid.
    ("https://example.com?q=a/b", False),
    ("https://example.com/path?q=a/b", False),
    # Fragment content, including slashes, is not sent and is accepted.
    ("https://example.com#frag ment/path", False),
    ("https://example.com/a#frag ment/path", False),
    ("https://example.com?q=a/b#frag ment", False),
)


@pytest.mark.parametrize(("target", "should_reject"), _PATH_QUERY_SLASH_CASES)
def test_check_target_path_oracle_agrees_on_query_slash_regression(
    target: str,
    should_reject: bool,
) -> None:
    """The shipped oracle must agree with the implementation on query slashes.

    Regression: the old oracle split the request target at the first '/' even
    when a '?' came first, so it accepted a space or control character hidden
    in the query before that slash.
    """
    if should_reject:
        with pytest.raises(TargetSpecError):
            check_target_path(target)
        assert oracle_check_target_path(target) is False
    else:
        check_target_path(target)
        assert oracle_check_target_path(target) is True


def test_path_of_matches_oracle() -> None:
    """_path_of output matches stdlib oracle for all hostile inputs."""
    import oracle_verify_target as mod

    mismatches = mod.verify_path_of()
    if mismatches:
        details = "\n".join(
            f"  _path_of({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"  ... and {len(mismatches) - 20} more"
        pytest.fail(f"_path_of has {len(mismatches)} mismatches:\n{details}")


def test_strip_userinfo_matches_oracle() -> None:
    """strip_userinfo output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_strip_userinfo()
    if mismatches:
        details = "\n".join(
            f"  strip_userinfo({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"strip_userinfo has {len(mismatches)} mismatches:\n{details}")


def test_format_host_header_matches_oracle() -> None:
    """format_host_header output matches stdlib oracle for all hostile inputs."""
    mismatches = verify_format_host_header()
    if mismatches:
        details = "\n".join(
            f"  format_host_header({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"format_host_header has {len(mismatches)} mismatches:\n{details}")


def test_check_target_port_matches_oracle() -> None:
    """check_target_port accept/reject decisions match stdlib oracle."""
    mismatches = verify_check_target_port()
    if mismatches:
        details = "\n".join(
            f"  check_target_port({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"check_target_port has {len(mismatches)} mismatches:\n{details}")


@pytest.mark.parametrize(("impl", "oracle", "value"), _NON_STRING_CASES)
def test_non_string_inputs_raise_target_spec_error(
    impl: Callable[[Any], Any],
    oracle: Callable[[Any], Any],
    value: Any,
) -> None:
    """Both implementation and oracle reject non-string inputs."""
    with pytest.raises(TargetSpecError):
        impl(value)
    with pytest.raises(TargetSpecError):
        oracle(value)


def test_non_string_inputs_verify_function() -> None:
    """The shared non-string verification reports no mismatches."""
    mismatches = verify_non_string_inputs()
    if mismatches:
        details = "\n".join(
            f"  {name}({inp!r}) => {detail}" for name, inp, detail in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"non-string inputs have {len(mismatches)} mismatches:\n{details}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])