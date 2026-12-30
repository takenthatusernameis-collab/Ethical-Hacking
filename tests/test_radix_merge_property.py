"""Property tests locking the ``radix`` network-merge primitives.

``_is_ipv4`` reports whether a network is IPv4 and ``_merge_once`` runs a
single left-to-right merge pass that collapses overlapping and adjacent
(supernettable) networks. ``_merge_networks`` repeats ``_merge_once`` until the
set settles, so ``_merge_once`` is the load-bearing building block of the whole
radix-tree aggregation: a regression that, for example, merged across address
families, dropped a disjoint network, or failed to collapse a supernettable
pair would corrupt every aggregate range drawn from it.

The existing ``test_radix*`` tests exercise ``parse_cidrs`` / ``_merge_networks``
/ the formatter end to end, but they never call ``_is_ipv4`` or ``_merge_once``
directly, so a regression in the exact single-pass contract (for example
collapsing the docstring's three-network example in one pass, which would hide
the multi-pass loop in ``_merge_networks``) could still pass them. These tests
use an *independent* oracle built on the stdlib ``ipaddress.collapse_addresses``
(never the production helpers) plus a seeded fuzz and a never-raise sweep.
"""

from __future__ import annotations

import ipaddress
import random

import pytest

from ethscan.radix import _is_ipv4, _merge_once

_PROPERTY_SEED = 20261202


# ---------------------------------------------------------------------------
# Independent oracle: the canonical minimal merge, per address family.
# ---------------------------------------------------------------------------

def _oracle_collapse(
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Independent oracle: stdlib collapse per version, sorted by (ver, addr)."""
    result: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    v4 = [n for n in networks if isinstance(n, ipaddress.IPv4Network)]
    if v4:
        result.extend(ipaddress.collapse_addresses(v4))
    v6 = [n for n in networks if isinstance(n, ipaddress.IPv6Network)]
    if v6:
        result.extend(ipaddress.collapse_addresses(v6))
    return sorted(result, key=lambda n: (n.version, n.network_address))


def _drive_to_fixpoint(
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Apply ``_merge_once`` (the unit under test) until the set stops changing."""
    current = _merge_once(networks)
    for _ in range(1000):
        following = _merge_once(current)
        if [str(n) for n in following] == [str(n) for n in current]:
            return current
        current = following
    raise AssertionError("_merge_once did not reach a fixpoint within 1000 passes")


def _parse(*cidrs: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    return [ipaddress.ip_network(c) for c in cidrs]


def _strings(networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network]) -> list[str]:
    return [str(n) for n in networks]


# ---------------------------------------------------------------------------
# Spec vectors: _is_ipv4
# ---------------------------------------------------------------------------

_IS_IPV4_SPEC: list[tuple[str, bool]] = [
    ("10.0.0.0/8", True),
    ("0.0.0.0/0", True),
    ("255.255.255.255/32", True),
    ("2001:db8::/32", False),
    ("::/0", False),
    ("fe80::1/128", False),
]


@pytest.mark.parametrize(("cidr", "expected"), _IS_IPV4_SPEC)
def test_is_ipv4_spec(cidr: str, expected: bool) -> None:
    network = ipaddress.ip_network(cidr)
    assert _is_ipv4(network) is expected
    assert _is_ipv4(network) == (network.version == 4)


def test_is_ipv4_returns_bool() -> None:
    for cidr, _ in _IS_IPV4_SPEC:
        assert type(_is_ipv4(ipaddress.ip_network(cidr))) is bool


# ---------------------------------------------------------------------------
# Spec vectors: _merge_once (single left-to-right pass)
# ---------------------------------------------------------------------------

_MERGE_ONCE_SPEC: list[tuple[tuple[str, ...], list[str]]] = [
    ((), []),
    (("10.0.0.0/24",), ["10.0.0.0/24"]),
    (("10.0.0.0/24", "10.0.0.0/16"), ["10.0.0.0/16"]),
    (("10.0.0.0/24", "10.0.1.0/24"), ["10.0.0.0/23"]),
    (("10.0.0.0/24", "192.168.0.0/24"), ["10.0.0.0/24", "192.168.0.0/24"]),
    (("10.0.0.0/24", "10.0.0.0/24"), ["10.0.0.0/24"]),
    (("10.0.0.0/24", "2001:db8::/32"), ["10.0.0.0/24", "2001:db8::/32"]),
    (
        ("10.0.0.0/25", "10.0.0.128/26", "10.0.0.192/26"),
        ["10.0.0.0/25", "10.0.0.128/25"],
    ),
    (("10.0.0.0/24", "10.0.2.0/24"), ["10.0.0.0/24", "10.0.2.0/24"]),
]


@pytest.mark.parametrize(("cidrs", "expected"), _MERGE_ONCE_SPEC)
def test_merge_once_spec(cidrs: tuple[str, ...], expected: list[str]) -> None:
    result = _merge_once(_parse(*cidrs))
    assert _strings(result) == expected


def test_merge_once_single_pass_is_not_full_merge() -> None:
    # The docstring's canonical multi-pass example: one pass must leave two
    # networks; only the repeated loop in ``_merge_networks`` reaches /24.
    once = _merge_once(_parse("10.0.0.0/25", "10.0.0.128/26", "10.0.0.192/26"))
    assert _strings(once) == ["10.0.0.0/25", "10.0.0.128/25"]
    assert _strings(_drive_to_fixpoint(_parse("10.0.0.0/25", "10.0.0.128/26", "10.0.0.192/26"))) == [
        "10.0.0.0/24"
    ]


# ---------------------------------------------------------------------------
# Structural guarantees of a single pass
# ---------------------------------------------------------------------------

def test_merge_once_returns_list_of_networks() -> None:
    result = _merge_once(_parse("10.0.0.0/24", "2001:db8::/32", "10.0.1.0/24"))
    assert type(result) is list
    for network in result:
        assert isinstance(network, (ipaddress.IPv4Network, ipaddress.IPv6Network))


def test_merge_once_count_never_increases() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        networks = _random_networks(rng)
        assert len(_merge_once(networks)) <= len(networks)


def test_merge_once_output_is_sorted_by_version_then_address() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        networks = _random_networks(rng)
        result = _merge_once(networks)
        assert result == sorted(result, key=lambda n: (n.version, n.network_address))


def test_merge_once_output_has_no_duplicate_networks() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(2000):
        networks = _random_networks(rng)
        rendered = _strings(_merge_once(networks))
        assert len(rendered) == len(set(rendered))


def test_merge_once_does_not_mutate_input() -> None:
    networks = _parse("10.0.0.0/24", "10.0.1.0/24", "2001:db8::/32")
    snapshot = _strings(networks)
    _merge_once(networks)
    assert _strings(networks) == snapshot


# ---------------------------------------------------------------------------
# Fixpoint (repeated _merge_once) equals the independent collapse oracle
# ---------------------------------------------------------------------------

def test_merge_once_fixpoint_equals_collapse_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(4000):
        networks = _random_networks(rng)
        fixpoint = _drive_to_fixpoint(networks)
        oracle = _oracle_collapse(networks)
        assert _strings(fixpoint) == _strings(oracle)


def test_merge_once_fixpoint_is_non_overlapping() -> None:
    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(2000):
        networks = _random_networks(rng)
        fixpoint = _drive_to_fixpoint(networks)
        for i in range(len(fixpoint)):
            for j in range(i + 1, len(fixpoint)):
                assert not fixpoint[i].overlaps(fixpoint[j])


def test_merge_once_idempotent_at_fixpoint() -> None:
    rng = random.Random(_PROPERTY_SEED + 5)
    for _ in range(2000):
        networks = _random_networks(rng)
        fixpoint = _drive_to_fixpoint(networks)
        again = _merge_once(fixpoint)
        assert _strings(again) == _strings(fixpoint)


# ---------------------------------------------------------------------------
# Seeded hostile-shape fuzz + never-raise sweep
# ---------------------------------------------------------------------------

def _random_networks(rng: random.Random) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    count = rng.randint(0, 6)
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for _ in range(count):
        if rng.random() < 0.5:
            address = rng.randint(0, 2**32 - 1)
            prefix = rng.randint(8, 32)
            networks.append(ipaddress.ip_network((address, prefix), strict=False))
        else:
            address = rng.randint(0, 2**128 - 1)
            prefix = rng.randint(16, 128)
            networks.append(ipaddress.ip_network((address, prefix), strict=False))
    return networks


def test_merge_once_never_raises_on_arbitrary_shapes() -> None:
    rng = random.Random(_PROPERTY_SEED + 6)
    for _ in range(3000):
        networks = _random_networks(rng)
        result = _merge_once(networks)
        assert type(result) is list
        for network in result:
            assert isinstance(network, (ipaddress.IPv4Network, ipaddress.IPv6Network))
        # The exact operations the callers perform must not raise.
        _strings(result)


def test_merge_once_handles_nested_and_adjacent_v6() -> None:
    nested = _merge_once(_parse("2001:db8::/32", "2001:db8:1::/48"))
    assert _strings(nested) == ["2001:db8::/32"]
    adjacent = _merge_once(_parse("2001:db8::/33", "2001:db8:8000::/33"))
    assert _strings(adjacent) == ["2001:db8::/32"]


def test_merge_once_mixed_family_never_collapses_across_versions() -> None:
    result = _merge_once(_parse("10.0.0.0/24", "10.0.1.0/24", "2001:db8::/32"))
    assert _strings(result) == ["10.0.0.0/23", "2001:db8::/32"]
    assert _is_ipv4(result[0]) is True
    assert _is_ipv4(result[1]) is False