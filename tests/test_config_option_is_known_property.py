"""Property tests locking the pure ``config._option_is_known`` helper.

``ethscan.config._option_is_known`` checks whether a config option key is
accepted by a command. The documented config key ``format`` is remapped to the
working ``fmt`` Click dest (see ``_normalize_format_key``), so it counts as
known when ``fmt`` is accepted.

The helper is only ever exercised indirectly through ``validate_config``
(there is no ``test_*`` module that names it and no ``*_property.py`` /
``oracle_verify_*`` counterpart), so a regression in the ``format``→``fmt``
remap logic would slip past the existing suite.

These tests use an *independent* from-scratch oracle that re-derives the
expected result directly from the documented contract and never calls
``_option_is_known``. Thousands of generated inputs are asserted to agree
exactly, and targeted cases pin the ``format`` special-case guarantees.
"""

from __future__ import annotations

import random

from ethscan.config import _option_is_known

_PROPERTY_SEED = 20261202


def _oracle(key: str, options: set[str]) -> bool:
    """Re-derive the known check from the contract (never calls the real helper)."""
    return key in options or (key == "format" and "fmt" in options)


def _assert_matches_oracle(key: str, options: set[str]) -> bool:
    expected = _oracle(key, options)
    got = _option_is_known(key, options)
    assert got == expected, f"key={key!r}, options={options!r}: expected {expected}, got {got}"
    return got


def test_known_key_in_options() -> None:
    options = {"timeout", "workers", "ports"}
    assert _option_is_known("timeout", options) is True
    assert _option_is_known("workers", options) is True
    assert _option_is_known("ports", options) is True


def test_unknown_key_not_in_options() -> None:
    options = {"timeout", "workers", "ports"}
    assert _option_is_known("unknown", options) is False
    assert _option_is_known("timeot", options) is False
    assert _option_is_known("workr", options) is False


def test_format_remapped_when_fmt_in_options() -> None:
    options = {"fmt", "timeout"}
    assert _option_is_known("format", options) is True


def test_format_not_known_when_fmt_not_in_options() -> None:
    options = {"timeout", "workers"}
    assert _option_is_known("format", options) is False


def test_fmt_key_directly_known() -> None:
    options = {"fmt", "timeout"}
    assert _option_is_known("fmt", options) is True


def test_empty_options_returns_false() -> None:
    options: set[str] = set()
    assert _option_is_known("timeout", options) is False
    assert _option_is_known("format", options) is False
    assert _option_is_known("fmt", options) is False


def test_case_sensitive() -> None:
    options = {"timeout", "FORMAT"}
    assert _option_is_known("timeout", options) is True
    assert _option_is_known("TIMEOUT", options) is False
    assert _option_is_known("format", options) is False  # "format" needs "fmt", not "FORMAT"


def test_format_special_case_requires_lowercase_fmt() -> None:
    options = {"FMT", "timeout"}  # uppercase FMT does not count
    assert _option_is_known("format", options) is False

    options = {"fmt", "timeout"}  # lowercase fmt counts
    assert _option_is_known("format", options) is True


def test_unicode_and_special_keys() -> None:
    options = {"timeout", "pört", "wo🚀rkers", "fmt"}
    assert _option_is_known("pört", options) is True
    assert _option_is_known("wo🚀rkers", options) is True
    assert _option_is_known("format", options) is True  # fmt is present
    assert _option_is_known("pørt", options) is False


def test_key_with_whitespace() -> None:
    options = {" timeout", "timeout "}
    assert _option_is_known(" timeout", options) is True
    assert _option_is_known("timeout ", options) is True
    assert _option_is_known("timeout", options) is False  # exact match required


def test_empty_string_key() -> None:
    options = {"", "timeout"}
    assert _option_is_known("", options) is True
    assert _option_is_known("format", options) is False  # fmt not in options


def test_matches_oracle_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED)
    # Build a pool of option sets and keys to test against the oracle.
    all_keys = [
        "timeout", "workers", "ports", "profile", "format", "fmt", "target",
        "server", "resolver", "wordlist", "recursive", "max-depth", "ttl",
        "count", "tcp-port", "checks", "types", "ns", "community", "version",
        "algorithm", "salt", "pepper", "iterations", "min-length", "sort",
        "sort-desc", "sort-asc", "open-only", "service-detect", "contains",
        "diff", "no-merge", "max-depth", "probes", "region", "users",
        "pass-file", "user-file", "no-anonymous-check", "no-starttls-check",
        "no-relay-check", "no-monlist-check", "smb2", "ldap-version",
        "severity", "min-severity", "services-file", "tls-file", "ssl-file",
        "banners-file", "trace-port", "trace-max-hops", "trace-probes-per-hop",
        "geo-api-url", "whois-server", "whois-port", "no-geo-cache",
        "no-geo-offline-fallback", "no-cache", "no-offline-fallback",
        "api-url", "input-file", "output-format", "out",
    ]
    for _ in range(4000):
        options = set(rng.sample(all_keys, rng.randint(0, 20)))
        key = rng.choice(all_keys + ["unknown", "timeot", "workr", "FORMAT", "FMT", ""])
        _assert_matches_oracle(key, options)


def test_exhaustive_small_key_alphabet() -> None:
    # Every combination of {format, fmt, timeout} options x a set of test keys.
    option_sets: list[set[str]] = [
        set(),
        {"timeout"},
        {"fmt"},
        {"format"},  # format as a known option (not the remapped key)
        {"timeout", "fmt"},
        {"timeout", "format"},
        {"fmt", "format"},
        {"timeout", "fmt", "format"},
    ]
    test_keys = ["timeout", "format", "fmt", "unknown", "FORMAT", "FMT", ""]
    for options in option_sets:
        for key in test_keys:
            _assert_matches_oracle(key, options)


def test_never_raises_for_hostile_input() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    # Only test valid types (str key, set[str] options) with hostile values
    # The function signature requires str and set[str]; other types are not
    # part of the contract and may raise.
    all_keys = [
        "timeout", "workers", "ports", "format", "fmt", "unknown",
        "", "FORMAT", "FMT", "pört", "wo🚀rkers", " timeout", "timeout ",
        "timeot", "workr", "pørt", "\n", "\t", "🚀",
    ]
    all_options: list[set[str]] = [
        set(),
        {"timeout"},
        {"fmt"},
        {"format"},
        {"timeout", "fmt"},
        {"timeout", "fmt", "format"},
        {"FMT", "FORMAT"},
        {"pört", "wo🚀rkers"},
        {" timeout", "timeout "},
        {"", "timeout"},
    ]
    for _ in range(3000):
        key = rng.choice(all_keys)
        options = rng.choice(all_options)
        # Should never raise for valid str/set[str] inputs
        _option_is_known(key, options)


def test_return_type_is_bool() -> None:
    options = {"timeout", "fmt"}
    assert isinstance(_option_is_known("timeout", options), bool)
    assert isinstance(_option_is_known("format", options), bool)
    assert isinstance(_option_is_known("unknown", options), bool)


def test_short_circuit_when_key_in_options() -> None:
    # If key is directly in options, the format check should not matter.
    options = {"format"}  # "fmt" NOT in options
    assert _option_is_known("format", options) is True  # direct match wins
    assert _option_is_known("unknown", options) is False
