"""Property-based tests for ``ethscan.dns.run_dns`` record-type filtering.

``run_dns`` filters the caller-supplied ``record_types`` to the supported set
(``A``, ``AAAA``, ``MX``, ``NS``, ``TXT``, ``CNAME``, ``SOA``), uppercasing and
preserving input order. The previous implementation called ``rtype.upper()`` on
every entry unguarded, so a hostile ``record_types`` argument containing
non-string values (``None``, ``int``, ``float`` ...) crashed with
``AttributeError`` instead of ignoring the bad entry like invalid string types
(e.g. ``"INVALID"``) already are. The fix at ``ethscan/dns.py`` skips non-string
entries.

The existing ``test_run_dns_unknown_types_ignored`` only pins this contract with
a handful of fixed examples, so a regression on an untested input shape (a
non-string element, mixed case, duplicates, whitespace, an empty list) could
slip through. These tests lock the contract against an independent local oracle
over randomly generated record-type lists, following the
``tests/test_validate_port_spec_parity_property.py`` precedent (fixed seed, no
ethscan-constant imports beyond the function under test).
"""
import random
from typing import Any, cast

import pytest

from ethscan.dns import run_dns

_SUPPORTED = {"A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"}
_PROPERTY_SEED = 20261130


def _oracle_valid_types(types: object) -> list[str]:
    """Independent hand-derived filter: unique supported types, uppercased,
    in order of first appearance; non-strings ignored."""
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(types, (list, tuple, set)):
        return out
    for t in types:
        if isinstance(t, str):
            u = t.upper()
            if u in _SUPPORTED and u not in seen:
                seen.add(u)
                out.append(u)
    return out


def _rand_types(rng: random.Random) -> list[object]:
    """Build a random record_types list mixing valid, invalid, hostile and
    non-string entries."""
    valid = ["A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"]
    invalid = ["INVALID", "PTR", "SRV", "CNAMEE", "AAAAA", "", " ", "a ", " A", "123", "A;DROP"]
    non_string: list[object] = [None, 123, 3.14, True, [], {}, b"A", object()]
    pool = valid + invalid + non_string
    return [rng.choice(pool) for _ in range(rng.randint(0, 8))]


def _patch_resolvers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make resolution deterministic and network-free."""
    monkeypatch.setattr("ethscan.dns.resolve_a_records", lambda domain, timeout=2.0: ["1.2.3.4"])
    monkeypatch.setattr(
        "ethscan.dns.resolve_aaaa_records", lambda domain, timeout=2.0: ["::1"]
    )
    monkeypatch.setattr(
        "ethscan.dns.resolve_with_dnspython", lambda domain, rtype, timeout=2.0: []
    )


def test_run_dns_record_types_matches_independent_oracle_random(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_resolvers(monkeypatch)
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        types = _rand_types(rng)
        results = cast(
            "dict[str, object]",
            run_dns("example.com", record_types=cast(Any, types), timeout=0.1, workers=1),
        )
        records = cast("dict[str, object]", results["records"])
        assert list(records.keys()) == _oracle_valid_types(types), types
        assert results["record_types_queried"] == types, types
        assert results["domain"] == "example.com"
        for values in records.values():
            assert isinstance(values, list)


def test_run_dns_record_types_hostile_elements_do_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_resolvers(monkeypatch)
    # Non-string entries (previously AttributeError) are ignored, not crashed.
    for types in ([None], [123], [3.14], [True], [b"A"], ["A", None, 123], [object()]):
        results = cast(
            "dict[str, object]",
            run_dns("example.com", record_types=cast(Any, types), timeout=0.1, workers=1),
        )
        records = cast("dict[str, object]", results["records"])
        assert list(records.keys()) == _oracle_valid_types(types)


def test_run_dns_record_types_non_iterable_does_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_resolvers(monkeypatch)
    # A non-iterable record_types (previously TypeError) yields no valid types,
    # while record_types_queried still echoes the raw value.
    for types in (123, 3.14, True, object()):
        results = cast(
            "dict[str, object]",
            run_dns("example.com", record_types=cast(Any, types), timeout=0.1, workers=1),
        )
        records = cast("dict[str, object]", results["records"])
        assert list(records.keys()) == []
        assert results["record_types_queried"] == types


@pytest.mark.parametrize(
    "types,expected_keys",
    [
        ([], []),
        (["A"], ["A"]),
        (["a"], ["A"]),  # case folded
        (["MX", "ns", "Txt"], ["MX", "NS", "TXT"]),  # mixed case
        (["A", "a", "A"], ["A"]),  # dedup, first appearance wins
        (["A", "INVALID", "MX"], ["A", "MX"]),  # invalid dropped
        (["", " ", None, 123], []),  # empty/whitespace/non-string dropped
        (["INVALID", "PTR", "SRV"], []),  # all invalid
    ],
)
def test_run_dns_record_types_deterministic_edge_cases(
    monkeypatch: pytest.MonkeyPatch, types: list[object], expected_keys: list[str]
) -> None:
    _patch_resolvers(monkeypatch)
    results = cast(
        "dict[str, object]",
        run_dns("example.com", record_types=cast(Any, types), timeout=0.1, workers=1),
    )
    records = cast("dict[str, object]", results["records"])
    assert list(records.keys()) == expected_keys, types
    assert results["record_types_queried"] == types
