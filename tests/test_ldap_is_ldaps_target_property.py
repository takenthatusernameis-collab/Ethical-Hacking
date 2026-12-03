"""Property tests locking ``ldap._is_ldaps_target``.

``_is_ldaps_target(target)`` is a pure boolean classifier backing
``run_ldap`` (ldap.py:579): it returns ``True`` exactly when the target
explicitly requests LDAPS, i.e. the scheme before ``://`` (stripped,
lower-cased) equals ``ldaps``. The existing ``test_ldap*`` tests only cover a
couple of fixed ``ldaps://`` URLs (test_ldap.py:157-164, test_ldap.py:760),
so a regression in scheme parsing (case handling, whitespace, missing
``://``, non-``ldaps`` schemes) would still pass them.

These tests use an *independent* oracle that never calls ``_is_ldaps_target``:
it re-implements the documented contract from scratch (split on ``://``,
strip, lower, compare to ``ldaps``, require the separator to be present).
"""

from __future__ import annotations

import random

from ethscan.ldap import _is_ldaps_target

_PROPERTY_SEED = 20261130


def _oracle_is_ldaps_target(target: object) -> bool:
    """Independent re-implementation of the documented contract."""
    if target is None or not isinstance(target, str):
        return False
    if "://" not in target:
        return False
    scheme = target.split("://", 1)[0].strip().lower()
    return scheme == "ldaps"


_SPEC_VECTORS: tuple[tuple[object, bool], ...] = (
    # Positive: exact ldaps scheme, case variants, surrounding whitespace.
    ("ldaps://192.168.1.100", True),
    ("ldaps://192.168.1.100:636", True),
    ("LDAPS://192.168.1.100", True),
    ("LdApS://example.com", True),
    (" ldaps://example.com ", True),
    ("ldaps ://example.com", True),
    ("ldaps://", True),
    # Negative: missing separator, non-ldaps schemes, empty/None, lookalikes.
    ("", False),
    (None, False),
    ("ldap://192.168.1.100", False),
    ("ldap://192.168.1.100:389", False),
    ("ldaps", False),
    ("ldaps:example.com", False),
    ("ldaps extra://example.com", False),
    (" http://example.com", False),
    ("ldap s://example.com", False),
    ("ftp://example.com", False),
    ("ldaps://example.com extra", True),  # scheme part is still ldaps
)


def test_is_ldaps_target_spec_vectors() -> None:
    for target, expected in _SPEC_VECTORS:
        assert _is_ldaps_target(target) is expected


def test_is_ldaps_target_bool_type_guarantee() -> None:
    for target, _ in _SPEC_VECTORS:
        result = _is_ldaps_target(target)
        assert isinstance(result, bool)


def test_is_ldaps_target_agrees_with_oracle_on_spec() -> None:
    for target, _ in _SPEC_VECTORS:
        assert _is_ldaps_target(target) == _oracle_is_ldaps_target(target)


def test_is_ldaps_target_deterministic() -> None:
    targets = [
        "ldaps://example.com",
        "LDAPS://example.com",
        "ldap://example.com",
        "",
        None,
        " ldaps://x ",
        "ldaps://x:636",
        "ldaps extra://x",
    ]
    for target in targets:
        first = _is_ldaps_target(target)
        second = _is_ldaps_target(target)
        assert first is second


def test_is_ldaps_target_never_raises_on_hostile_input() -> None:
    hostile: tuple[object, ...] = (
        None,
        "",
        "ldaps://example.com",
        "ldap://example.com",
        "ldaps",
        "ldaps://",
        "://example.com",
        "ldaps://example.com:636",
        "LDAPS://EXAMPLE.COM",
        " ldaps://example.com ",
        "ldaps extra://example.com",
        "ldaps://example.com" * 1000,
        "\x00ldaps://example.com",
        "ldaps://example.com\x00",
        "ldaps://" + "a" * 10000,
        bytes(range(256)).decode("latin-1"),
        "ldaps://" + "é" * 100,
        "ldaps://" + "\ud800" * 50,
        123,
        3.14,
        True,
        [],
        {},
    )
    for target in hostile:
        result = _is_ldaps_target(target)
        assert isinstance(result, bool)


def test_is_ldaps_target_fuzz_vs_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    schemes = [
        "ldaps", "LDAPS", "LdApS", "ldap", "LDAP", "http", "https", "ftp",
        "ldaps ", " ldaps", " ldaps ", "ldaps extra", "ldap s", "ldaps://",
        "", "ldaps", "LDAPS",
    ]
    hosts = [
        "example.com", "192.168.1.100", "localhost", "evil.example.com",
        "", "a" * 100, "host:636", "host:389",
    ]
    for _ in range(4000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(["", ":636", ":389", ":12345"])
        use_separator = rng.random() < 0.9
        if use_separator:
            target = f"{scheme}://{host}{port}"
        else:
            target = f"{scheme}{host}{port}"
        # Occasionally inject hostile prefixes/suffixes.
        if rng.random() < 0.1:
            target = rng.choice([" ", "\x00", "\t", "  "]) + target
        if rng.random() < 0.1:
            target = target + rng.choice([" ", "\x00", "\t", "  "])
        assert _is_ldaps_target(target) == _oracle_is_ldaps_target(target)
