"""Property tests for ``fuzz._normalize_base_url`` and ``fuzz._join_url``.

``_normalize_base_url`` turns a bare host, a ``host:port`` pair, or a scheme URL
into a ``scheme://netloc`` base URL (defaulting to ``https``, dropping userinfo
and path, bracketing IPv6 literals, validating the port, and rejecting targets
without a usable host). The existing ``test_fuzz.py`` only covers a handful of
fixed examples, so a regression in the scheme defaulting, userinfo stripping,
IPv6 bracketing, port validation, or the empty-host guard could still pass them.

These tests use an *independent* from-scratch oracle re-implemented directly on
top of :mod:`urllib.parse` (never calling ``_normalize_base_url``), over
explicit cases, a deterministic matrix, and a seeded random fuzz. The helper is
pure for valid input, so the oracle can be evaluated without any I/O.
"""
from __future__ import annotations

import ipaddress
import random
import re
from urllib.parse import ParseResult, SplitResult, unquote, urlparse

import pytest

from ethscan.fuzz import _join_url, _normalize_base_url
from ethscan.target import TargetSpecError

_PROPERTY_SEED = 20261216

_DISALLOWED_HOST_RE = re.compile(r"[\x00-\x20\x7f]")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")


# ---------------------------------------------------------------------------
# Independent oracle (re-implemented from the documented contract, never calls
# ethscan.fuzz._normalize_base_url).
# ---------------------------------------------------------------------------


def _host_of(target: str) -> str:
    """Return the authority part of a raw target string (scheme/path stripped)."""
    remainder = target.strip()
    scheme = _SCHEME_RE.match(remainder)
    if scheme is not None:
        remainder = remainder[scheme.end():]
    for delimiter in ("/", "?", "#"):
        index = remainder.find(delimiter)
        if index != -1:
            remainder = remainder[:index]
    return remainder


def _bracket_ipv6_netloc(parsed: ParseResult) -> ParseResult:
    """Bracket an unbracketed IPv6 literal in the authority of ``parsed``.

    The userinfo is kept out of the bracketing so the host is not truncated,
    then restored on the bracketed authority.
    """
    netloc = parsed.netloc
    if not netloc or "[" in netloc:
        return parsed
    userinfo = ""
    authority = netloc
    if "@" in authority:
        userinfo, _, authority = authority.rpartition("@")
        userinfo += "@"
    port_part: str | None = None
    host_part = authority
    if ":" in authority:
        head, _, tail = authority.rpartition(":")
        if tail and tail.isdigit():
            port_part = tail
            host_part = head
    for candidate in (host_part, authority):
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if isinstance(ip, ipaddress.IPv4Address):
            continue
        if candidate == authority:
            new_netloc = "[" + candidate + "]"
        else:
            new_netloc = "[" + candidate + "]:" + (port_part or "")
        return parsed._replace(netloc=f"{userinfo}{new_netloc}")
    return parsed


def _check_target_host(target: str) -> None:
    """Reject a target whose host contains a space or a control character."""
    authority = _host_of(target)
    if _DISALLOWED_HOST_RE.search(authority):
        raise TargetSpecError("Target host contains a space or control character")
    if _DISALLOWED_HOST_RE.search(unquote(authority)):
        raise TargetSpecError("Target host contains a space or control character")


def _parse_url(url: str) -> ParseResult:
    """Parse a URL, bracketing IPv6 and reporting unmatched brackets as TargetSpecError."""
    try:
        parsed = _bracket_ipv6_netloc(urlparse(url))
    except ValueError as exc:
        raise TargetSpecError(str(exc)) from exc
    return parsed


def _url_port(parsed: SplitResult | ParseResult) -> int | None:
    """Return the port of a parsed URL, raising TargetSpecError on a bad port."""
    try:
        return parsed.port
    except ValueError as exc:
        raise TargetSpecError(str(exc)) from exc


def _strip_userinfo_authority(authority: str) -> str:
    """Return an authority netloc with its userinfo part removed."""
    if "@" not in authority:
        return authority
    return authority.rsplit("@", 1)[1]


def oracle_normalize_base_url(target: str) -> str:
    """Independent re-implementation of the ``_normalize_base_url`` contract."""
    normalized = target.strip()
    if "://" not in normalized:
        normalized = "https://" + normalized
    _check_target_host(normalized)
    parsed = _parse_url(normalized)
    _url_port(parsed)
    host = parsed.hostname or ""
    if not host:
        raise TargetSpecError(f"Could not parse host from target {target!r}")
    return f"{parsed.scheme}://{_strip_userinfo_authority(parsed.netloc)}"


def _assert_matches(target: str) -> None:
    assert _normalize_base_url(target) == oracle_normalize_base_url(target)


def _assert_both_raise(target: str) -> None:
    with pytest.raises(TargetSpecError):
        _normalize_base_url(target)
    with pytest.raises(TargetSpecError):
        oracle_normalize_base_url(target)


# ---------------------------------------------------------------------------
# Explicit valid cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "target,expected",
    [
        ("example.com", "https://example.com"),
        ("EXAMPLE.COM", "https://EXAMPLE.COM"),
        ("www.Example.COM", "https://www.Example.COM"),
        ("www.example.com", "https://www.example.com"),
        ("sub.example.co.uk", "https://sub.example.co.uk"),
        ("a.b.c", "https://a.b.c"),
        ("localhost", "https://localhost"),
        ("my-domain.example", "https://my-domain.example"),
        ("x1.io", "https://x1.io"),
        ("http://example.com", "http://example.com"),
        ("https://example.com", "https://example.com"),
        ("HTTP://Example.COM", "http://Example.COM"),
        ("https://example.com:8443", "https://example.com:8443"),
        ("example.com:8080", "https://example.com:8080"),
        ("http://user:pass@example.com", "http://example.com"),
        ("https://user@example.com/path", "https://example.com"),
        ("https://example.com/path", "https://example.com"),
        ("https://example.com/path?q=1", "https://example.com"),
        ("https://example.com#frag", "https://example.com"),
        ("   example.com   ", "https://example.com"),
        ("https://[::1]", "https://[::1]"),
        ("https://[::1]:443", "https://[::1]:443"),
        ("https://2001:db8::1", "https://[2001:db8::1]"),
        ("https://2001:db8::1:443", "https://[2001:db8::1]:443"),
        ("2001:db8::1", "https://[2001:db8::1]"),
        ("2001:db8::1:443", "https://[2001:db8::1]:443"),
        ("127.0.0.1", "https://127.0.0.1"),
        ("127.0.0.1:8080", "https://127.0.0.1:8080"),
        ("https://127.0.0.1:8080", "https://127.0.0.1:8080"),
    ],
)
def test_normalize_base_url_matches_oracle_for_valid_targets(
    target: str, expected: str
) -> None:
    assert _normalize_base_url(target) == expected
    assert oracle_normalize_base_url(target) == expected


# ---------------------------------------------------------------------------
# Explicit invalid cases (both implementation and oracle must raise)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "target",
    [
        "",
        "   ",
        "https://",
        "http://",
        "://no-host",
        "redis://",
        "/",
        "https://example.com:notaport",
        "https://example.com:99999",
        "https://ex ample.com",
        "https://:6379",
        ":6379",
        "http://:80/x",
        "https://user@:6379",
        "https://@",
        "http://[::1",
        "http://example.com]",
        "https://%00example.com",
    ],
)
def test_normalize_base_url_rejects_invalid_targets(target: str) -> None:
    _assert_both_raise(target)


# ---------------------------------------------------------------------------
# Structural invariants
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "target",
    [
        "example.com",
        "https://example.com",
        "http://user:pass@example.com:8080/path?q=1#frag",
        "https://[::1]:443",
        "2001:db8::1",
        "EXAMPLE.COM",
    ],
)
def test_normalize_base_url_shape_invariants(target: str) -> None:
    base = _normalize_base_url(target)
    # Always a scheme://netloc: no userinfo, no path, no query, no fragment.
    assert "://" in base
    scheme, _, rest = base.partition("://")
    assert scheme in ("http", "https")
    assert "@" not in rest
    assert "/" not in rest
    assert "?" not in rest
    assert "#" not in rest
    assert base == oracle_normalize_base_url(target)


# ---------------------------------------------------------------------------
# Deterministic matrix over small valid hosts, schemes, and ports
# ---------------------------------------------------------------------------


_HOSTS = [
    "example.com",
    "EXAMPLE.COM",
    "www.example.com",
    "sub.example.co.uk",
    "localhost",
    "my-domain.example",
    "x1.io",
    "127.0.0.1",
    "192.168.1.1",
    "[::1]",
    "[2001:db8::1]",
    "2001:db8::1",
]
_PORTS = [None, 80, 443, 8080, 8443]
_SCHEMES = [None, "http", "https"]


def test_normalize_base_url_deterministic_matrix() -> None:
    for host in _HOSTS:
        for scheme in _SCHEMES:
            for port in _PORTS:
                parts: list[str] = []
                if scheme is not None:
                    parts.append(f"{scheme}://")
                parts.append(host)
                if port is not None:
                    parts.append(f":{port}")
                target = "".join(parts)
                _assert_matches(target)


# ---------------------------------------------------------------------------
# Seeded random fuzz
# ---------------------------------------------------------------------------


def _random_target(rng: random.Random) -> str:
    scheme_part = rng.choice(["http://", "https://", "HTTP://", ""]) if rng.random() < 0.7 else ""
    userinfo = rng.choice(["", "user@", "user:pass@"]) if rng.random() < 0.3 else ""
    host = rng.choice(
        [
            "example.com",
            "EXAMPLE.COM",
            "www.example.com",
            "sub.example.co.uk",
            "localhost",
            "127.0.0.1",
            "[::1]",
            "[2001:db8::1]",
            "2001:db8::1",
            "my-host.example",
        ]
    )
    port_part = f":{rng.choice([80, 443, 8080, 8443, 3306])}" if rng.random() < 0.5 else ""
    path_part = rng.choice(["", "/admin", "/path?q=1", "#frag"]) if rng.random() < 0.5 else ""
    target = scheme_part + userinfo + host + port_part + path_part
    if rng.random() < 0.1:
        target = " " + target + " "
    return target


def test_normalize_base_url_seeded_random_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(3000):
        target = _random_target(rng)
        try:
            actual = _normalize_base_url(target)
            actual_raised = False
        except TargetSpecError:
            actual = None
            actual_raised = True
        try:
            expected = oracle_normalize_base_url(target)
            expected_raised = False
        except TargetSpecError:
            expected = None
            expected_raised = True
        assert actual_raised == expected_raised, f"divergent raise behavior for {target!r}"
        if not actual_raised:
            assert actual == expected, f"divergent output for {target!r}: {actual!r} != {expected!r}"


# ---------------------------------------------------------------------------
# _join_url explicit coverage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base,path,expected",
    [
        ("https://example.com", "/admin", "https://example.com/admin"),
        ("https://example.com", "admin", "https://example.com/admin"),
        ("https://example.com/", "/admin", "https://example.com/admin"),
        ("https://example.com/", "admin/", "https://example.com/admin/"),
        ("https://example.com", "", "https://example.com/"),
        ("https://example.com/", "", "https://example.com/"),
        ("https://example.com", "/", "https://example.com/"),
        ("https://example.com:8443", "/admin", "https://example.com:8443/admin"),
        ("https://[::1]", "/admin", "https://[::1]/admin"),
    ],
)
def test_join_url_matches_expected(base: str, path: str, expected: str) -> None:
    assert _join_url(base, path) == expected


def test_join_url_normalized_base_url_roundtrip() -> None:
    """_join_url accepts the base URL that _normalize_base_url produces."""
    for target in ["example.com", "https://example.com:8443", "http://[::1]:443"]:
        base = _normalize_base_url(target)
        joined = _join_url(base, "/admin")
        assert joined == base.rstrip("/") + "/admin"
