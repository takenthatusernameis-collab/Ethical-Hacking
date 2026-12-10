"""Property-based tests for ``ethscan.dnsbrute.run_dnsbrute`` nameserver filtering.

``run_dnsbrute`` normalizes the caller-supplied ``nameservers`` list by
stripping, deduplicating and sorting each entry. The previous implementation
called ``ns.strip()`` on every entry unguarded, so a hostile ``nameservers``
argument containing non-string values (``None``, ``int``, ``float`` ...) crashed
with ``AttributeError`` instead of ignoring the bad entry. A non-iterable
``nameservers`` (e.g. an int) crashed with ``TypeError``. The fix at
``ethscan/dnsbrute.py`` coerces a non-iterable to ``[]`` and skips non-string
entries, mirroring ``ethscan.dns.run_dns`` and ``ethscan.resolve.run_resolve``.

These tests lock the contract against an independent local oracle over randomly
generated nameserver lists, following the
``tests/test_dns_record_types_property.py`` precedent (fixed seed, no
ethscan-constant imports beyond the function under test).
"""
import random
from typing import Any, cast

import pytest

import ethscan.dnsbrute as dnsbrute_mod

_PROPERTY_SEED = 20261206


def _oracle_nameservers(nameservers: object) -> list[str]:
    """Independent hand-derived filter: unique stripped non-empty strings,
    sorted, non-strings ignored; non-list/tuple input yields []."""
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(nameservers, (list, tuple)):
        return out
    for ns in nameservers:
        if isinstance(ns, str):
            s = ns.strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    return sorted(out)


def _rand_nameservers(rng: random.Random) -> list[object]:
    """Build a random nameservers list mixing valid, invalid, hostile and
    non-string entries."""
    valid = ["ns1.example.com", "NS2.EXAMPLE.COM", "  ns3.example.com  ", "ns1.example.com"]
    invalid = ["", " ", "   ", "\t", "in valid", "127.0.0.1;DROP TABLE"]
    non_string: list[object] = [None, 123, 3.14, True, [], {}, b"A", object()]
    pool = valid + invalid + non_string
    return [rng.choice(pool) for _ in range(rng.randint(0, 8))]


def _patch_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every network path in ``run_dnsbrute`` deterministic and offline.

    The property under test is the caller-supplied ``nameservers`` filtering,
    which is pure and needs no network. ``run_dnsbrute`` also performs an AXFR
    attempt per nameserver and resolves every subdomain label; left unstubbed
    those hit the real network (26 default labels x 5000 iterations here), so
    the test is slow, flaky on a machine without connectivity, and hammers real
    DNS infrastructure. Stubbing the AXFR attempt and the per-label A/AAAA
    resolution keeps the nameserver-filtering assertions intact while making the
    test fast and hermetic. The stubbed resolution helpers are exercised
    directly by ``tests/test_dns.py`` and ``_resolve_label`` by
    ``tests/test_dnsbrute.py``, so branch coverage is unaffected.
    """
    monkeypatch.setattr(
        "ethscan.dnsbrute.attempt_axfr",
        lambda nameserver, zone, timeout=2.0, port=53: {
            "nameserver": nameserver,
            "zone": zone,
            "depth": 1,
            "success": False,
            "records_count": 0,
            "records": [],
            "error": None,
        },
    )
    monkeypatch.setattr("ethscan.dnsbrute.resolve_a_records", lambda *a, **kw: [])
    monkeypatch.setattr("ethscan.dnsbrute.resolve_aaaa_records", lambda *a, **kw: [])


def test_run_dnsbrute_nameservers_matches_independent_oracle_random(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch)
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        nameservers = _rand_nameservers(rng)
        result = cast(
            "dict[str, object]",
            dnsbrute_mod.run_dnsbrute(
                "example.com",
                nameservers=cast(Any, nameservers),
                timeout=0.1,
                subdomains=["www"],
                max_workers=1,
            ),
        )
        assert result["nameservers"] == _oracle_nameservers(nameservers), nameservers
        assert result["nameserver_source"] == "option", nameservers


def test_run_dnsbrute_nameservers_hostile_elements_do_not_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch)
    # Non-string entries (previously AttributeError) are ignored, not crashed.
    for nameservers in (
        [None],
        [123],
        [3.14],
        [True],
        [b"A"],
        ["ns1.example.com", None, 123],
        [object()],
        ["", " ", None],
    ):
        result = cast(
            "dict[str, object]",
            dnsbrute_mod.run_dnsbrute(
                "example.com",
                nameservers=cast(Any, nameservers),
                timeout=0.1,
                subdomains=["www"],
                max_workers=1,
            ),
        )
        assert result["nameservers"] == _oracle_nameservers(nameservers), nameservers
        assert result["nameserver_source"] == "option", nameservers


def test_run_dnsbrute_nameservers_non_iterable_does_not_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_network(monkeypatch)
    # A non-iterable nameservers (previously TypeError) yields an empty list
    # while nameserver_source still reports "option" (the argument was given).
    for nameservers in (123, 3.14, True, object()):
        result = cast(
            "dict[str, object]",
            dnsbrute_mod.run_dnsbrute(
                "example.com",
                nameservers=cast(Any, nameservers),
                timeout=0.1,
                subdomains=["www"],
                max_workers=1,
            ),
        )
        assert result["nameservers"] == [], nameservers
        assert result["nameserver_source"] == "option", nameservers


@pytest.mark.parametrize(
    "nameservers,expected",
    [
        ([], []),
        (["ns1.example.com"], ["ns1.example.com"]),
        (["NS1.EXAMPLE.COM"], ["NS1.EXAMPLE.COM"]),  # case preserved
        (["  ns1.example.com  ", "ns1.example.com"], ["ns1.example.com"]),  # strip + dedup
        (["ns2.example.com", "ns1.example.com"], ["ns1.example.com", "ns2.example.com"]),  # sorted
        (["ns1.example.com", "", " ", None, 123], ["ns1.example.com"]),  # invalid dropped
        (["", " ", None, 123], []),  # all invalid
    ],
)
def test_run_dnsbrute_nameservers_deterministic_edge_cases(
    monkeypatch: pytest.MonkeyPatch, nameservers: list[object], expected: list[str]
) -> None:
    _patch_network(monkeypatch)
    result = cast(
        "dict[str, object]",
        dnsbrute_mod.run_dnsbrute(
            "example.com",
            nameservers=cast(Any, nameservers),
            timeout=0.1,
            subdomains=["www"],
            max_workers=1,
        ),
    )
    assert result["nameservers"] == expected, nameservers
    assert result["nameserver_source"] == "option", nameservers
