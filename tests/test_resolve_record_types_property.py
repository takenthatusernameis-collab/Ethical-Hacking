"""Property-based tests for ``ethscan.resolve.run_resolve`` record-type filtering.

``run_resolve`` iterates the caller-supplied ``record_types`` and calls
``rtype.upper()`` on every entry. The previous implementation did this unguarded,
so a hostile ``record_types`` argument containing non-string values (``None``,
``int``, ``float`` ...) crashed with ``AttributeError`` and a non-iterable value
(e.g. ``123``) crashed with ``TypeError`` instead of ignoring the bad entry like
invalid string types (e.g. ``"INVALID"``) already are. This is the same defect
class fixed for ``ethscan.dns.run_dns`` (see
``tests/test_dns_record_types_property.py``); ``run_resolve`` was missed.

These tests lock the contract against an independent local oracle over randomly
generated record-type lists, following the
``tests/test_dns_record_types_property.py`` precedent (fixed seed, no
ethscan-constant imports beyond the function under test).
"""
import random
from typing import Any, cast

import pytest

from ethscan.resolve import run_resolve

# For a domain target, PTR is skipped and unknown types are only added when
# dnspython returns values; the resolvers are patched to return values for the
# three forward types and [] for dnspython, so the queried/added keys are the
# unique A/AAAA/CNAME entries in order of first appearance.
_DOMAIN_SUPPORTED = {"A", "AAAA", "CNAME"}
_PROPERTY_SEED = 20261206


def _oracle_valid_types(types: object) -> list[str]:
    """Independent hand-derived filter: unique supported forward types,
    uppercased, in order of first appearance; non-strings ignored."""
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(types, (list, tuple, set)):
        return out
    for t in types:
        if isinstance(t, str):
            u = t.upper()
            if u in _DOMAIN_SUPPORTED and u not in seen:
                seen.add(u)
                out.append(u)
    return out


def _rand_types(rng: random.Random) -> list[object]:
    """Build a random record_types list mixing valid, invalid, hostile and
    non-string entries."""
    valid = ["A", "AAAA", "CNAME", "PTR"]
    invalid = ["INVALID", "MX", "SRV", "CNAMEE", "AAAAA", "", " ", "a ", " A", "123", "A;DROP"]
    non_string: list[object] = [None, 123, 3.14, True, [], {}, b"A", object()]
    pool = valid + invalid + non_string
    return [rng.choice(pool) for _ in range(rng.randint(0, 8))]


def _patch_resolvers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make resolution deterministic and network-free."""
    monkeypatch.setattr("ethscan.resolve.resolve_a_records", lambda domain, timeout=2.0: ["1.2.3.4"])
    monkeypatch.setattr("ethscan.resolve.resolve_aaaa_records", lambda domain, timeout=2.0: ["::1"])
    monkeypatch.setattr(
        "ethscan.resolve.resolve_cname_records",
        lambda domain, timeout=2.0, server=None: ["cname.example.com"],
    )
    monkeypatch.setattr(
        "ethscan.resolve.resolve_ptr_records",
        lambda ip, timeout=2.0, server=None: ["ptr.example.com"],
    )
    monkeypatch.setattr(
        "ethscan.resolve.resolve_with_dnspython",
        lambda domain, rtype, timeout=2.0, server=None: [],
    )


def test_run_resolve_record_types_matches_independent_oracle_random(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_resolvers(monkeypatch)
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        types = _rand_types(rng)
        result = run_resolve("example.com", record_types=cast(Any, types), timeout=0.1)
        records = result["records"]
        assert list(records.keys()) == _oracle_valid_types(types), types
        assert result["record_types_queried"] == types, types
        assert result["normalized"] == "example.com"
        assert result["is_ip"] is False
        for values in records.values():
            assert isinstance(values, list)


def test_run_resolve_record_types_hostile_elements_do_not_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_resolvers(monkeypatch)
    # Non-string entries (previously AttributeError) are ignored, not crashed.
    for types in ([None], [123], [3.14], [True], [b"A"], ["A", None, 123], [object()]):
        result = run_resolve("example.com", record_types=cast(Any, types), timeout=0.1)
        assert list(result["records"].keys()) == _oracle_valid_types(types)


def test_run_resolve_record_types_non_iterable_does_not_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_resolvers(monkeypatch)
    # A non-iterable record_types (previously TypeError) yields no queried types.
    for types in (123, 3.14, True, object()):
        result = run_resolve("example.com", record_types=cast(Any, types), timeout=0.1)
        assert list(result["records"].keys()) == []
        assert result["record_types_queried"] == []


@pytest.mark.parametrize(
    "types,expected_keys",
    [
        ([], []),
        (["A"], ["A"]),
        (["a"], ["A"]),  # case folded
        (["A", "ns", "Cname"], ["A", "CNAME"]),  # mixed case, NS skipped for domain
        (["A", "a", "A"], ["A"]),  # dedup, first appearance wins
        (["A", "INVALID", "CNAME"], ["A", "CNAME"]),  # invalid dropped
        (["", " ", None, 123], []),  # empty/whitespace/non-string dropped
        (["PTR", "MX", "SRV"], []),  # PTR skipped for domain; others unknown/unsupported
    ],
)
def test_run_resolve_record_types_deterministic_edge_cases(
    monkeypatch: pytest.MonkeyPatch, types: list[object], expected_keys: list[str]
) -> None:
    _patch_resolvers(monkeypatch)
    result = run_resolve("example.com", record_types=cast(Any, types), timeout=0.1)
    assert list(result["records"].keys()) == expected_keys, types
    assert result["record_types_queried"] == types