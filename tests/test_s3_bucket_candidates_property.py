"""Property tests for the ``s3._build_bucket_candidates`` helper.

``_build_bucket_candidates`` turns a target domain plus an optional wordlist
into the ordered candidate bucket names that ``run_s3`` probes. The existing
``test_s3*`` tests only cover a handful of fixed examples, so a regression in
the ``www.`` stripping, the dash/apex/base triple, the default-word
combinations, the wordlist expansion, or the case-insensitive de-duplication
could still pass them.

These tests use an *independent* from-scratch oracle re-derived from the
helper's docstring (never calling the implementation), over explicit cases, a
seeded random fuzz, and URL-delegation checks. The helper is pure for valid
bare hostnames, so the oracle can be evaluated without any I/O.
"""
from __future__ import annotations

import random

import pytest

from ethscan.s3 import DEFAULT_BUCKET_NAMES, _build_bucket_candidates

_PROPERTY_SEED = 20261216


def _oracle(domain: str, wordlist: list[str] | None = None) -> list[str]:
    """Independent candidate generator from the documented algorithm.

    The domain is lowercased and a single leading ``www.`` is stripped before
    building the dash/apex/base triple; wordlist entries are only stripped and
    de-duplicated case-insensitively, keeping their original case.
    """
    host = domain.strip().lower()
    base = host[4:] if host.startswith("www.") else host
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
        if key and key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def _assert_matches(domain: str, wordlist: list[str] | None = None) -> None:
    assert _build_bucket_candidates(domain, wordlist) == _oracle(domain, wordlist)


# ---------------------------------------------------------------------------
# Explicit cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "domain",
    [
        "example.com",
        "EXAMPLE.COM",
        "WWW.Example.COM",
        "www.example.com",
        "sub.example.co.uk",
        "a.b.c",
        "localhost",
        "my-domain.example",
        "x1.io",
    ],
)
def test_candidates_match_oracle_for_bare_domains(domain: str) -> None:
    _assert_matches(domain)


@pytest.mark.parametrize(
    "wordlist",
    [
        None,
        [],
        [""],
        ["", "   ", "\t\n"],
        ["dev"],
        ["DEV", "dev"],
        ["Backups", "dev", "test"],
        ["  dev  ", "a b", "x.y"],
        ["-lead", "trail-", "a..b", "-", ".", "ünïcode"],
        ["www.example.com", "Example-Com"],
        ["example-com"],
    ],
)
def test_candidates_match_oracle_for_wordlists(wordlist: list[str] | None) -> None:
    _assert_matches("example.com", wordlist)


def test_candidates_first_occurrence_case_wins() -> None:
    candidates = _build_bucket_candidates("example.com", wordlist=["DEV", "dev"])
    assert "DEV" in candidates
    assert "dev" not in candidates


def test_candidates_wordlist_entry_is_not_lowercased() -> None:
    # Only the de-duplication key is lowercased; the emitted word keeps its case.
    candidates = _build_bucket_candidates("example.com", wordlist=["MiXeD"])
    assert "MiXeD" in candidates
    assert "mixed" not in candidates


def test_candidates_url_delegates_to_bare_domain() -> None:
    # Domain extraction (scheme, userinfo, port, path) is owned by the shared
    # target helpers; this pins that candidates are derived from the bare
    # hostname, in the same order and with the same casing.
    assert _build_bucket_candidates("https://Example.COM/path") == _build_bucket_candidates(
        "example.com"
    )
    assert _build_bucket_candidates(
        "http://user:pass@Sub.EXAMPLE.co.uk:8080/x"
    ) == _build_bucket_candidates("sub.example.co.uk")


# ---------------------------------------------------------------------------
# Deterministic exhaustive sweep over small valid domains and words
# ---------------------------------------------------------------------------


def _valid_domains() -> list[str]:
    labels = ["a", "ab", "x1", "my-lab", "a-b", "123"]
    out: list[str] = []
    for first in labels:
        out.append(first)
        for second in labels:
            out.append(f"{first}.{second}")
            out.append(f"www.{first}.{second}")
    return out


def _word_pool() -> list[str]:
    return [
        "",
        " ",
        "\t",
        "dev",
        "DEV",
        "Backups",
        "a b",
        "x.y",
        "-lead",
        "trail-",
        "a..b",
        "-",
        ".",
        "ünïcode",
        "  spaced  ",
        "example-com",
        "www.example",
    ]


def test_exhaustive_small_domain_wordlist_sweep() -> None:
    words = _word_pool()
    for domain in _valid_domains():
        _assert_matches(domain)
        for word in words:
            _assert_matches(domain, [word])
        _assert_matches(domain, words[:4])


# ---------------------------------------------------------------------------
# Seeded random fuzz
# ---------------------------------------------------------------------------


def _random_domain(rng: random.Random) -> str:
    label_count = rng.randint(1, 3)
    labels: list[str] = []
    for _ in range(label_count):
        length = rng.randint(1, 12)
        label = "".join(rng.choice("abcXYZ019-") for _ in range(length))
        # Keep every label a valid DNS label: start/end alphanumeric.
        label = label.strip("-") or "a"
        if not label[0].isalnum():
            label = "a" + label
        if not label[-1].isalnum():
            label = label + "a"
        labels.append(label)
    host = ".".join(labels)
    if rng.random() < 0.3:
        host = "www." + host
    if rng.random() < 0.3:
        host = host.upper()
    return host


def _random_wordlist(rng: random.Random) -> list[str] | None:
    if rng.random() < 0.25:
        return None
    count = rng.randint(0, 5)
    words: list[str] = []
    for _ in range(count):
        length = rng.randint(0, 12)
        word = "".join(rng.choice("abZ09-_. \t") for _ in range(length))
        words.append(word)
    return words


def test_seeded_random_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(3000):
        domain = _random_domain(rng)
        wordlist = _random_wordlist(rng)
        _assert_matches(domain, wordlist)


def test_never_emits_duplicates_case_insensitively() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        domain = _random_domain(rng)
        wordlist = _random_wordlist(rng)
        candidates = _build_bucket_candidates(domain, wordlist)
        keys = [candidate.lower() for candidate in candidates]
        assert len(keys) == len(set(keys))
        assert candidates == _oracle(domain, wordlist)
