"""Property tests for :func:`ethscan.trace._extract_hop_ips`.

The helper feeds the recursive-traceroute sections of the JSON/Markdown/CSV
reports. Its docstring pins three correctness invariants that the example tests
in ``test_trace.py`` only spot-check:

* unique hop IPs are returned in **first-seen insertion order** (a ``set``
  would make output depend on ``PYTHONHASHSEED`` and break reproducibility);
* the destination hop (``reached_destination`` truthy) is excluded;
* non-string / empty ``ip`` values are ignored.

A regression in the ordering, the de-duplication, or the destination filter
would pass the fixed examples; these seeded property tests lock the full
contract against an independent local oracle.
"""
from __future__ import annotations

import random

from ethscan import trace

_SEED = 20261130
_IP_POOL = ["1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4", "::1", "10.0.0.1", ""]


def _oracle(hops: list[dict[str, object]]) -> list[str]:
    """Independent first-seen-order de-dup excluding the destination hop."""
    ips: list[str] = []
    seen: set[str] = set()
    for hop in hops:
        ip = hop.get("ip")
        if isinstance(ip, str) and ip and not hop.get("reached_destination", False):
            if ip not in seen:
                seen.add(ip)
                ips.append(ip)
    return ips


def _random_hops(rng: random.Random) -> list[dict[str, object]]:
    hops: list[dict[str, object]] = []
    for _ in range(rng.randint(0, 14)):
        hop: dict[str, object] = {}
        if rng.random() < 0.8:
            hop["ip"] = rng.choice(_IP_POOL + [None, 123, 4.5, True])
        if rng.random() < 0.4:
            hop["reached_destination"] = rng.choice([True, False, None, 0, 1, ""])
        hops.append(hop)
    return hops


def test_extract_hop_ips_matches_oracle_random() -> None:
    rng = random.Random(_SEED)
    for _ in range(5000):
        hops = _random_hops(rng)
        assert trace._extract_hop_ips(hops) == _oracle(hops)


def test_extract_hop_ips_preserves_first_seen_order() -> None:
    hops = [
        {"ip": "3.3.3.3", "reached_destination": False},
        {"ip": "1.1.1.1", "reached_destination": False},
        {"ip": "3.3.3.3", "reached_destination": False},
        {"ip": "2.2.2.2", "reached_destination": False},
        {"ip": "1.1.1.1", "reached_destination": False},
    ]
    assert trace._extract_hop_ips(hops) == ["3.3.3.3", "1.1.1.1", "2.2.2.2"]


def test_extract_hop_ips_excludes_destination() -> None:
    hops = [
        {"ip": "1.1.1.1", "reached_destination": False},
        {"ip": "9.9.9.9", "reached_destination": True},
        {"ip": "2.2.2.2", "reached_destination": False},
    ]
    assert trace._extract_hop_ips(hops) == ["1.1.1.1", "2.2.2.2"]


def test_extract_hop_ips_ignores_non_string_and_empty() -> None:
    hops: list[dict[str, object]] = [
        {"ip": None},
        {"ip": ""},
        {"ip": 123},
        {"ip": 4.5},
        {"ip": True},
        {},
        {"ip": "5.5.5.5", "reached_destination": False},
    ]
    assert trace._extract_hop_ips(hops) == ["5.5.5.5"]


def test_extract_hop_ips_empty_input() -> None:
    assert trace._extract_hop_ips([]) == []


def test_extract_hop_ips_order_is_deterministic_across_runs() -> None:
    hops = [
        {"ip": "b.example", "reached_destination": False},
        {"ip": "a.example", "reached_destination": False},
        {"ip": "c.example", "reached_destination": False},
        {"ip": "a.example", "reached_destination": False},
    ]
    first = trace._extract_hop_ips(hops)
    for _ in range(100):
        assert trace._extract_hop_ips(hops) == first
    assert first == ["b.example", "a.example", "c.example"]