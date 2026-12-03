"""Property tests for ethscan.cidr._is_ipv4.

The helper ``_is_ipv4`` (cidr.py:90) is a pure predicate: given an ``ipaddress``
network object, it returns ``True`` iff the network is IPv4. It backs
``_format_network_info`` and ``run_cidr`` (which both branch on address family)
but had ZERO direct test references in the test suite.

This property test uses an independent from-scratch oracle (never calls the
production helper) to lock the exact contract:

- Spec vectors: IPv4 -> True, IPv6 -> False
- ``bool`` type guarantee (never returns truthy/falsy non-bool)
- Agreement with ``network.version == 4`` (the stdlib ground truth)
"""

from __future__ import annotations

import ipaddress
import random
from typing import Any, cast

import pytest

from ethscan.cidr import _is_ipv4


# ──────────────────────────────────────────────────────────────────────────────
# Independent oracle (never calls _is_ipv4)
# ──────────────────────────────────────────────────────────────────────────────

def _oracle_is_ipv4(network: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    """Ground truth: IPv4 iff version == 4."""
    return network.version == 4


# ──────────────────────────────────────────────────────────────────────────────
# Spec vectors (curated)
# ──────────────────────────────────────────────────────────────────────────────

SPEC_IPV4: list[tuple[str, bool]] = [
    ("0.0.0.0/0", True),
    ("10.0.0.0/8", True),
    ("172.16.0.0/12", True),
    ("192.168.0.0/16", True),
    ("192.168.1.0/24", True),
    ("192.168.1.1/24", True),  # host bits set (strict=False ok)
    ("127.0.0.1/32", True),
    ("255.255.255.255/32", True),
    ("8.8.8.8/32", True),
    ("10.0.0.0/1", True),
    ("10.0.0.0/31", True),
    ("10.0.0.0/30", True),
]

SPEC_IPV6: list[tuple[str, bool]] = [
    ("::/0", False),
    ("::1/128", False),
    ("2001:db8::/32", False),
    ("2001:db8::1/128", False),
    ("fe80::/10", False),
    ("ff00::/8", False),
    ("2001:db8:85a3::8a2e:370:7334/64", False),
]


# ──────────────────────────────────────────────────────────────────────────────
# Spec vector tests
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cidr,expected", SPEC_IPV4 + SPEC_IPV6)
def test_is_ipv4_spec(cidr: str, expected: bool) -> None:
    network = ipaddress.ip_network(cidr, strict=False)
    assert _is_ipv4(network) is expected
    assert _is_ipv4(network) == _oracle_is_ipv4(network)


def test_is_ipv4_returns_bool() -> None:
    """_is_ipv4 must return exactly ``bool`` (never int, truthy non-bool, etc.)."""
    for cidr, _ in SPEC_IPV4 + SPEC_IPV6:
        network = ipaddress.ip_network(cidr, strict=False)
        assert type(_is_ipv4(network)) is bool


# ──────────────────────────────────────────────────────────────────────────────
# Fuzz: 4000 seeded cases vs oracle
# ──────────────────────────────────────────────────────────────────────────────

def _random_network(rng: random.Random, version: int) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    if version == 4:
        prefixlen = rng.randint(0, 32)
        octets = [str(rng.randint(0, 255)) for _ in range(4)]
        text = f"{'.'.join(octets)}/{prefixlen}"
    else:
        prefixlen = rng.randint(0, 128)
        parts = ["".join(rng.choice("0123456789abcdef") for _ in range(rng.randint(1, 4))) for _ in range(8)]
        text = f"{':'.join(parts)}/{prefixlen}"
    return ipaddress.ip_network(text, strict=False)


def test_is_ipv4_fuzz_matches_oracle() -> None:
    """4000 seeded networks: _is_ipv4 must equal network.version == 4."""
    rng = random.Random(20261203)
    for _ in range(4000):
        version = rng.choice([4, 6])
        network = _random_network(rng, version)
        assert _is_ipv4(network) is _oracle_is_ipv4(network)
        assert _is_ipv4(network) == (network.version == 4)
