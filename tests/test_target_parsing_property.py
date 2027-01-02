"""Property tests locking the ``target`` raw-string parsing helpers.

``_host_of`` returns the authority part of a raw target string (scheme and
path/query/fragment removed, userinfo and port kept) and ``_path_of`` returns
the path+query part (fragment excluded). ``check_target_host`` /
``check_target_path`` build on them to reject a host or path that carries a
space or control character before ``http.client`` can raise an
``http.client.InvalidURL`` (which derives from ``HTTPException`` and not from
``ValueError`` and would otherwise escape to the user as a raw traceback).
``_bracket_ipv6_netloc`` brackets an unbracketed IPv6 literal in the authority
so ``urllib.parse`` does not read the text after the first colon as the port.

The existing ``test_target*`` tests exercise ``check_target_host`` /
``check_target_path`` / ``parse_url`` / ``normalize_host`` end to end, but they
never call these three helpers directly, so a regression in the exact
string-splitting contract (for example dropping the userinfo, keeping the
fragment, or failing to bracket ``2001:db8::1:6379``) could still pass them.
These tests use an *independent* from-scratch oracle (none call the production
helpers) plus a seeded hostile-shape fuzz and a never-raise sweep.
"""

from __future__ import annotations

import ipaddress
import random
import re
from typing import Any
from urllib.parse import ParseResult, urlparse

import pytest

from ethscan.target import _bracket_ipv6_netloc, _host_of, _path_of

_PROPERTY_SEED = 20261202

# Independent re-derivation of the scheme pattern (kept separate from the
# production ``_SCHEME_RE`` so the oracle does not reuse production state).
_SCHEME_ORACLE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")
_HOST_SPLIT_RE = re.compile(r"[/?#]")


def _oracle_host_of(target: str) -> str:
    """Independent oracle for ``_host_of``: strip, drop scheme, cut at /?/#."""
    remainder = target.strip()
    match = _SCHEME_ORACLE_RE.match(remainder)
    if match is not None:
        remainder = remainder[match.end():]
    return _HOST_SPLIT_RE.split(remainder, maxsplit=1)[0]


def _oracle_path_of(target: str) -> str:
    """Independent oracle for ``_path_of``: path+query, fragment excluded.

    The fragment (``#...``) is never sent to the server and is excluded first.
    The path starts at the first ``/`` and the query at the first ``?``;
    whichever comes first marks the start of the portion that is sent, so a
    query that itself contains a slash is not mistaken for the path.
    """
    remainder = target.strip()
    match = _SCHEME_ORACLE_RE.match(remainder)
    if match is not None:
        remainder = remainder[match.end():]
    fragment = remainder.find("#")
    if fragment != -1:
        remainder = remainder[:fragment]
    start = len(remainder)
    for delimiter in ("/", "?"):
        index = remainder.find(delimiter)
        if index != -1 and index < start:
            start = index
    if start == len(remainder):
        return ""
    return remainder[start:]


def _oracle_bracket(parsed: ParseResult) -> ParseResult:
    """Independent oracle for ``_bracket_ipv6_netloc`` (brackets IPv6 only).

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
    host_part = authority
    port_part: str | None = None
    if ":" in authority:
        head, _, tail = authority.rpartition(":")
        if tail and tail.isdigit():
            host_part = head
            port_part = tail
    for candidate in (host_part, authority):
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if ip.version != 6:
            continue
        if candidate == authority:
            return parsed._replace(netloc=f"{userinfo}[{candidate}]")
        return parsed._replace(netloc=f"{userinfo}[{candidate}]:{port_part or ''}")
    return parsed


# ---------------------------------------------------------------------------
# Spec vectors: _host_of
# ---------------------------------------------------------------------------

_HOST_SPEC_VECTORS: list[tuple[str, str]] = [
    ("example.com", "example.com"),
    ("host", "host"),
    ("https://example.com/path", "example.com"),
    ("https://example.com:8080/x", "example.com:8080"),
    ("http://user:pass@example.com", "user:pass@example.com"),
    ("example.com?q=1", "example.com"),
    ("example.com#frag", "example.com"),
    ("  example.com  ", "example.com"),
    ("redis://2001:db8::1", "2001:db8::1"),
    ("", ""),
    ("https://", ""),
    ("example.com/path?q#f", "example.com"),
    ("ftp://host:21/dir/file", "host:21"),
    ("HTTPS://Example.COM/Path", "Example.COM"),
    ("host?q=a/b", "host"),
    ("host#f/x", "host"),
    ("host/p#f?q", "host"),
    ("://foo", ":"),
]


@pytest.mark.parametrize(("target", "expected"), _HOST_SPEC_VECTORS)
def test_host_of_spec(target: str, expected: str) -> None:
    assert _host_of(target) == expected
    assert _host_of(target) == _oracle_host_of(target)


def test_host_of_returns_str() -> None:
    for target in ("", "x", "https://a/b", "  ", "a?b#c", "u:p@h:1"):
        result = _host_of(target)
        assert type(result) is str


def test_host_of_idempotent() -> None:
    for target in _HOST_SPEC_VECTORS:
        once = _host_of(target[0])
        assert _host_of(once) == once


# ---------------------------------------------------------------------------
# Spec vectors: _path_of
# ---------------------------------------------------------------------------

_PATH_SPEC_VECTORS: list[tuple[str, str]] = [
    ("example.com", ""),
    ("host", ""),
    ("https://example.com/path", "/path"),
    ("https://example.com:8080/x", "/x"),
    ("http://user:pass@example.com", ""),
    ("example.com?q=1", "?q=1"),
    ("example.com#frag", ""),
    ("  example.com  ", ""),
    ("redis://2001:db8::1", ""),
    ("", ""),
    ("https://", ""),
    ("example.com/path?q#f", "/path?q"),
    ("ftp://host:21/dir/file", "/dir/file"),
    ("HTTPS://Example.COM/Path", "/Path"),
    ("host?q=a/b", "?q=a/b"),
    ("host#f/x", ""),
    ("host/p#f?q", "/p"),
]


@pytest.mark.parametrize(("target", "expected"), _PATH_SPEC_VECTORS)
def test_path_of_spec(target: str, expected: str) -> None:
    assert _path_of(target) == expected
    assert _path_of(target) == _oracle_path_of(target)


def test_path_of_returns_str() -> None:
    for target in ("", "x", "https://a/b", "  ", "a?b#c", "u:p@h:1"):
        result = _path_of(target)
        assert type(result) is str


def test_path_of_idempotent() -> None:
    for target in _PATH_SPEC_VECTORS:
        once = _path_of(target[0])
        assert _path_of(once) == once


# ---------------------------------------------------------------------------
# Spec vectors: _bracket_ipv6_netloc
# ---------------------------------------------------------------------------

_BRACKET_SPEC_VECTORS: list[tuple[str, str]] = [
    ("https://example.com", "example.com"),
    ("https://127.0.0.1", "127.0.0.1"),
    ("https://example.com:8080", "example.com:8080"),
    ("https://user:pass@example.com", "user:pass@example.com"),
    ("https://host:", "host:"),
    ("https://[2001:db8::1]", "[2001:db8::1]"),
    ("https://[::1]:8080", "[::1]:8080"),
    ("https://2001:db8::1", "[2001:db8::1]"),
    ("redis://2001:db8::1", "[2001:db8::1]"),
    ("redis://2001:db8::1:6379", "[2001:db8::1]:6379"),
    ("https://2001:db8::1:abc", "[2001:db8::1:abc]"),
    ("https://[fe80::1%eth0]", "[fe80::1%eth0]"),
]


@pytest.mark.parametrize(("url", "expected_netloc"), _BRACKET_SPEC_VECTORS)
def test_bracket_ipv6_netloc_spec(url: str, expected_netloc: str) -> None:
    parsed = urlparse(url)
    result = _bracket_ipv6_netloc(parsed)
    oracle = _oracle_bracket(parsed)
    assert result.netloc == expected_netloc
    assert oracle.netloc == expected_netloc
    assert result == oracle


def test_bracket_ipv6_netloc_idempotent() -> None:
    for url, _ in _BRACKET_SPEC_VECTORS:
        once = _bracket_ipv6_netloc(urlparse(url))
        twice = _bracket_ipv6_netloc(once)
        assert twice == once


def test_bracket_ipv6_netloc_does_not_mutate_input() -> None:
    parsed = urlparse("redis://2001:db8::1:6379")
    snapshot = parsed.netloc
    _bracket_ipv6_netloc(parsed)
    assert parsed.netloc == snapshot


# ---------------------------------------------------------------------------
# Seeded fuzz: production must agree with the independent oracle
# ---------------------------------------------------------------------------

_TARGET_ALPHABET = "abAB01:/?#@[]%. -_\t"
_NETLOC_ALPHABET = "abAB01:[]%.@-_"


def _random_target(rng: random.Random) -> str:
    length = rng.randint(0, 14)
    body = "".join(rng.choice(_TARGET_ALPHABET) for _ in range(length))
    if rng.random() < 0.4:
        return rng.choice(("http://", "https://", "redis://", "FTP://")) + body
    return body


def _random_netloc(rng: random.Random) -> str:
    length = rng.randint(0, 16)
    return "".join(rng.choice(_NETLOC_ALPHABET) for _ in range(length))


def test_host_and_path_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        target = _random_target(rng)
        assert _host_of(target) == _oracle_host_of(target)
        assert _path_of(target) == _oracle_path_of(target)


def test_bracket_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        netloc = _random_netloc(rng)
        parsed = ParseResult(
            scheme="x", netloc=netloc, path="", params="", query="", fragment=""
        )
        result = _bracket_ipv6_netloc(parsed)
        oracle = _oracle_bracket(parsed)
        assert result == oracle
        assert result.netloc == oracle.netloc


# ---------------------------------------------------------------------------
# Never-raise sweep over arbitrary shapes
# ---------------------------------------------------------------------------

_HOSTILE_TARGETS: list[Any] = [
    "",
    " ",
    "\t\n",
    "x",
    "https://",
    "://",
    "a/b/c",
    "a?b?c",
    "a#b#c",
    "user:pass@host:99/p?q#f",
    "[::1]",
    "2001:db8::1:6379",
    "%00%20",
    "host\x00name",
    "host\nname",
    "?" * 8,
    "/" * 8,
    "#" * 8,
    "@" * 4,
    ":" * 6,
]


def test_host_and_path_never_raise_on_arbitrary_shapes() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(3000):
        target = rng.choice(_HOSTILE_TARGETS) if rng.random() < 0.5 else _random_target(rng)
        host = _host_of(target)
        path = _path_of(target)
        assert type(host) is str
        assert type(path) is str
        # The exact operations the callers perform must not raise.
        host.strip()
        path.strip()


def test_bracket_never_raises_on_arbitrary_netrules() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(3000):
        netloc = rng.choice(_HOSTILE_TARGETS) if rng.random() < 0.5 else _random_netloc(rng)
        parsed = ParseResult(
            scheme="x", netloc=netloc, path="", params="", query="", fragment=""
        )
        result = _bracket_ipv6_netloc(parsed)
        assert type(result) is ParseResult
        assert type(result.netloc) is str