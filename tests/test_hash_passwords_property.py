"""Property-based tests for ``ethscan.hash.run_hash`` password normalization.

``run_hash`` normalizes the caller-supplied ``passwords`` list through
``_normalize_passwords`` which calls ``pwd.strip()`` on every entry. The previous
implementation did this unguarded, so a hostile ``passwords`` argument carrying
non-string values (``None``, ``int``, ``float`` ...) crashed with
``AttributeError`` and a non-iterable value (e.g. ``123``) crashed with
``TypeError`` instead of ignoring the bad entry. This is the same defect class
fixed for ``ethscan.dns.run_dns`` / ``ethscan.resolve.run_resolve`` (see
``tests/test_dns_record_types_property.py`` /
``tests/test_resolve_record_types_property.py``).

These tests lock the contract against an independent local oracle over randomly
generated password lists, following that precedent (fixed seed, no
ethscan-constant imports beyond the function under test).
"""
import random
from typing import Any, cast

import pytest

from ethscan.hash import run_hash

_PROPERTY_SEED = 20261206


def _oracle_valid_passwords(passwords: object) -> list[str]:
    """Independent hand-derived filter: stripped non-empty strings, in order;
    non-strings and non-iterables ignored."""
    if not isinstance(passwords, (list, tuple)):
        return []
    out: list[str] = []
    for p in passwords:
        if isinstance(p, str):
            s = p.strip()
            if s:
                out.append(s)
    return out


def _rand_passwords(rng: random.Random) -> list[object]:
    """Build a random passwords list mixing valid, empty/whitespace, hostile and
    non-string entries."""
    valid = ["password", "123456", "  spaced  ", "p@ss", "x"]
    empty = ["", " ", "   ", "\t", "\n"]
    non_string: list[object] = [None, 123, 3.14, True, [], {}, b"A", object()]
    pool = valid + empty + non_string
    return [rng.choice(pool) for _ in range(rng.randint(0, 8))]


def test_run_hash_passwords_matches_independent_oracle_random() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        passwords = _rand_passwords(rng)
        result = run_hash(cast(Any, passwords), "md5")
        expected = _oracle_valid_passwords(passwords)
        assert [entry["password"] for entry in result["results"]] == expected, passwords
        assert result["passwords_hashed"] == len(expected), passwords
        assert result["algorithm"] == "md5"
        for entry in result["results"]:
            assert entry["hash"] is not None
            assert entry["error"] is None


def test_run_hash_passwords_hostile_elements_do_not_crash() -> None:
    # Non-string entries (previously AttributeError) are ignored, not crashed.
    for passwords in ([None], [123], [3.14], [True], [b"A"], ["ok", None, 123], [object()]):
        result = run_hash(cast(Any, passwords), "md5")
        assert [entry["password"] for entry in result["results"]] == _oracle_valid_passwords(passwords)


def test_run_hash_passwords_non_iterable_does_not_crash() -> None:
    # A non-iterable passwords (previously TypeError) yields no hashed entries.
    for passwords in (123, 3.14, True, object(), None):
        result = run_hash(cast(Any, passwords), "md5")
        assert result["results"] == []
        assert result["passwords_hashed"] == 0


@pytest.mark.parametrize(
    "passwords,expected",
    [
        ([], []),
        (["password"], ["password"]),
        (["  password  "], ["password"]),  # stripped
        (["", " ", "\t"], []),  # empty/whitespace dropped
        (["a", "a", "b"], ["a", "a", "b"]),  # order preserved, no dedup
        (["ok", None, 123, "  "], ["ok"]),  # hostile/empty dropped
        ("abc", []),  # a bare string is not a valid list -> ignored
    ],
)
def test_run_hash_passwords_deterministic_edge_cases(
    passwords: object, expected: list[str]
) -> None:
    result = run_hash(cast(Any, passwords), "md5")
    assert [entry["password"] for entry in result["results"]] == expected, passwords
    assert result["passwords_hashed"] == len(expected)