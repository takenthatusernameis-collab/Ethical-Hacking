"""Property tests locking the ``s3`` bucket-name validator.

``_bucket_name_problem`` decides whether a candidate string can be a real S3
bucket name and, when it cannot, returns the *first* violated rule as a short
human message. The existing ``test_s3*`` tests only exercise a handful of fixed
examples, so a regression in rule ordering, boundary handling, or the
IPv4-address special case would still pass them.

These tests use an *independent* from-scratch oracle that re-derives the
expected message directly from the documented AWS S3 bucket-naming rules (the
spec), never calling any ``ethscan`` helper. A deterministic exhaustive sweep
over a small adversarial alphabet, a seeded random fuzz over arbitrary unicode,
and explicit boundary cases prove the implementation matches the spec exactly
and never raises for any ``str`` input.
"""

from __future__ import annotations

import random
import re

import pytest

from ethscan.s3 import _bucket_name_problem

_PROPERTY_SEED = 20261201

# Independent copies of the documented spec regexes (not imported from
# ethscan). A bucket name is a DNS label: lowercase letters, digits, dots and
# hyphens; and the IPv4 special case is four 1-3 digit octets.
_CHARS_RE = re.compile(r"^[a-z0-9.-]+$")
_IPV4_LIKE_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")

# Rule messages, in the exact priority order the spec evaluates them.
_MSG_SHORT = "is shorter than 3 characters"
_MSG_LONG = "is longer than 63 characters"
_MSG_UPPER = "contains uppercase characters"
_MSG_CHARS = "contains characters that are not allowed in a bucket name"
_MSG_EDGES = "must start and end with a letter or a digit"
_MSG_DOTS = "contains adjacent periods"
_MSG_IPV4 = "is formatted as an IPv4 address"


def _oracle(name: str) -> str | None:
    """Independent spec oracle: first violated S3 bucket rule, or ``None``."""
    if len(name) < 3:
        return _MSG_SHORT
    if len(name) > 63:
        return _MSG_LONG
    if name != name.lower():
        return _MSG_UPPER
    if not _CHARS_RE.match(name):
        return _MSG_CHARS
    if not name[0].isalnum() or not name[-1].isalnum():
        return _MSG_EDGES
    if ".." in name:
        return _MSG_DOTS
    if _IPV4_LIKE_RE.match(name):
        return _MSG_IPV4
    return None


def _assert_matches(name: str) -> None:
    assert _bucket_name_problem(name) == _oracle(name)


# ---------------------------------------------------------------------------
# Explicit rule / boundary coverage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "mybucket",
        "example-com",
        "example.com",
        "a1-b2",
        "ab1",
        "abc",
        "a" * 63,
        "0.0.0.0a",
        "1.2.3.4a",
    ],
    ids=[
        "simple",
        "hyphen",
        "dot",
        "alnum-hyphen",
        "two-digit",
        "min-length",
        "max-length",
        "ipv4-like-suffix",
        "ipv4-like-suffix2",
    ],
)
def test_valid_names_have_no_problem(name: str) -> None:
    assert _bucket_name_problem(name) is None
    _assert_matches(name)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ab", _MSG_SHORT),
        ("", _MSG_SHORT),
        ("a" * 64, _MSG_LONG),
        ("MyBucket", _MSG_UPPER),
        ("my_bucket", _MSG_CHARS),
        ("my bucket", _MSG_CHARS),
        ("-bucket", _MSG_EDGES),
        ("bucket-", _MSG_EDGES),
        (".bucket", _MSG_EDGES),
        ("my..bucket", _MSG_DOTS),
        ("192.168.5.4", _MSG_IPV4),
        ("999.999.999.999", _MSG_IPV4),
        ("::1", _MSG_CHARS),
    ],
    ids=[
        "too-short-2",
        "empty",
        "too-long",
        "uppercase",
        "underscore",
        "space",
        "leading-hyphen",
        "trailing-hyphen",
        "leading-dot",
        "adjacent-dots",
        "ipv4",
        "ipv4-big-octets",
        "ipv6",
    ],
)
def test_invalid_names_report_expected_message(name: str, expected: str) -> None:
    assert _bucket_name_problem(name) == expected
    _assert_matches(name)


@pytest.mark.parametrize("length", [0, 1, 2, 3, 4, 62, 63, 64, 65])
def test_length_boundaries(length: int) -> None:
    # A repeated interior-safe char keeps every other rule satisfied so the
    # length rule is the one under test at each boundary.
    name = "a" * length if length < 3 else "a" + "b" * (length - 2) + "c"
    _assert_matches(name)


def test_rule_priority_short_beats_everything() -> None:
    # A 2-char uppercase/invalid name must report the length rule first.
    assert _bucket_name_problem("A_") == _MSG_SHORT


def test_rule_priority_upper_beats_charset() -> None:
    # Uppercase and an illegal char: uppercase is reported first.
    assert _bucket_name_problem("My_Bucket") == _MSG_UPPER


def test_rule_priority_charset_beats_edges() -> None:
    # Illegal char plus a bad leading edge: charset is reported first.
    assert _bucket_name_problem("_bucket") == _MSG_CHARS


def test_rule_priority_edges_beats_dots() -> None:
    # Bad leading edge plus adjacent dots: edges reported first.
    assert _bucket_name_problem("-a..b") == _MSG_EDGES


def test_rule_priority_dots_beats_ipv4() -> None:
    # Adjacent dots plus IPv4 shape is not both reachable; dots wins over the
    # catch-all when both could apply to a crafted value.
    assert _bucket_name_problem("1..2.3.4") == _MSG_DOTS


def test_ipv4_requires_exactly_four_octets() -> None:
    # Three octets is a valid name; five octets is not IPv4-like.
    assert _bucket_name_problem("1.2.3") is None
    assert _bucket_name_problem("1.2.3.4.5") is None
    _assert_matches("1.2.3")
    _assert_matches("1.2.3.4.5")


def test_trailing_newline_is_not_lowercase_charset_issue() -> None:
    # ``$`` in the spec regex matches before a trailing newline, so the charset
    # check passes and the trailing-newline fails the edge rule instead.
    _assert_matches("abc\n")


# ---------------------------------------------------------------------------
# Deterministic exhaustive sweep over an adversarial alphabet
# ---------------------------------------------------------------------------


def _alphabet_strings(alphabet: str, max_len: int) -> list[str]:
    out: list[str] = [""]
    frontier = [""]
    for _ in range(max_len):
        nxt: list[str] = []
        for prefix in frontier:
            for ch in alphabet:
                nxt.append(prefix + ch)
        out.extend(nxt)
        frontier = nxt
    return out


def test_exhaustive_small_alphabet_sweep() -> None:
    # Every string up to length 4 over an alphabet that exercises each rule:
    # lowercase, uppercase, digit, dot, hyphen, underscore, newline.
    alphabet = "aA1.-_\n"
    for name in _alphabet_strings(alphabet, 4):
        _assert_matches(name)


# ---------------------------------------------------------------------------
# Seeded random fuzz over arbitrary unicode
# ---------------------------------------------------------------------------


def test_seeded_random_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    pools = [
        "abcdefghijklmnopqrstuvwxyz",
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        "0123456789",
        ".-_ \t\n",
        "abcABC012.-",
        "!@#$%^&*()[]{}",
        "éÀüñç",
        "\x00\x01\x7f",
    ]
    for _ in range(5000):
        length = rng.randint(0, 70)
        chars = []
        for _ in range(length):
            pool = rng.choice(pools)
            chars.append(rng.choice(pool))
        name = "".join(chars)
        _assert_matches(name)


def test_random_valid_names_accepted() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    interior = "abcdefghijklmnopqrstuvwxyz0123456789-"
    for _ in range(2000):
        length = rng.randint(3, 63)
        # Build from dot-free interior segments joined by single dots so the
        # name is guaranteed valid (no adjacent dots, alnum start/end).
        segments = []
        remaining = length - 2  # reserve one char each for the ends
        while remaining > 0:
            seg_len = rng.randint(1, remaining)
            segments.append(
                "".join(rng.choice(interior) for _ in range(seg_len))
            )
            remaining -= seg_len
            if remaining > 0:
                segments.append(".")  # single dot separator
                remaining -= 1
        name = "a" + "".join(segments) + "b"
        assert _bucket_name_problem(name) is None
        _assert_matches(name)


# ---------------------------------------------------------------------------
# Never-raise contract for arbitrary str input
# ---------------------------------------------------------------------------


def test_never_raises_for_any_string() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(3000):
        length = rng.randint(0, 40)
        name = "".join(chr(rng.randint(0, 0x2FFF)) for _ in range(length))
        result = _bucket_name_problem(name)
        assert result is None or isinstance(result, str)