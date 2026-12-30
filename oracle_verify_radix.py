#!/usr/bin/env python3
"""Independent oracle verification for ethscan.radix pure helpers.

The oracles here are *independent* of the implementation under test:

- ``_merge_networks`` is checked against ``ipaddress.collapse_addresses`` over
  a randomized matrix of IPv4/IPv6 networks including overlapping, adjacent,
  contained, and disjoint cases.
- ``_subtract_networks`` is checked against a manual set-difference oracle
  using ``ipaddress`` primitives over a hostile matrix.
- ``_common_prefix_length`` / ``_common_prefix_of_pair`` are checked against
  a from-scratch bitwise oracle.
- ``_build_radix_node`` structure invariants are verified (no crash, valid
  prefix/children relationships).
- ``_format_network_info`` fields are checked against direct ``ipaddress``
  attribute access.
- ``_contains_ip`` / ``_contains_in_merged`` are checked against ``ipaddress``
  membership.

Only the standard library is used (``ipaddress``, ``random``).
"""

from __future__ import annotations

import ipaddress
import random
import sys
from typing import Any, Sequence, cast

from ethscan.radix import (
    _merge_networks,
    _subtract_networks,
    _common_prefix_length,
    _common_prefix_of_pair,
    _nth_bit,
    _build_radix_node,
    _format_network_info,
    _contains_ip,
    _contains_in_merged,
    _collapse_v4_networks,
    _collapse_v6_networks,
)


# ---- Oracle implementations -------------------------------------------------

def oracle_merge_networks(
    networks: Sequence[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Oracle: use ipaddress.collapse_addresses to merge networks."""
    # collapse_addresses requires homogeneous network types; we only call
    # with single-version lists, so this is safe.
    return list(ipaddress.collapse_addresses(networks))  # type: ignore[type-var]


def oracle_subtract_networks(
    minuend: Sequence[ipaddress.IPv4Network | ipaddress.IPv6Network],
    subtrahend: Sequence[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Oracle: manual set difference using ipaddress primitives."""
    if not minuend:
        return []
    if not subtrahend:
        return sorted(minuend, key=lambda n: n.network_address)

    result: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for m_net in sorted(minuend, key=lambda n: n.network_address):
        remaining = [m_net]
        for s_net in sorted(subtrahend, key=lambda n: n.network_address):
            if m_net.version != s_net.version:
                continue
            if not m_net.overlaps(s_net):
                continue
            new_remaining: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
            for r_net in remaining:
                if not r_net.overlaps(s_net):
                    new_remaining.append(r_net)
                    continue
                try:
                    if r_net.version == 4:
                        diffs: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = list(
                            cast(ipaddress.IPv4Network, r_net).address_exclude(
                                cast(ipaddress.IPv4Network, s_net)
                            )
                        )
                    else:
                        diffs = list(
                            cast(ipaddress.IPv6Network, r_net).address_exclude(
                                cast(ipaddress.IPv6Network, s_net)
                            )
                        )
                except (ValueError, TypeError):
                    diffs = []
                if diffs:
                    new_remaining.extend(diffs)
            remaining = new_remaining
            if not remaining:
                break
        result.extend(remaining)
    return sorted(result, key=lambda n: n.network_address)


def oracle_common_prefix_length(networks: Sequence[ipaddress.IPv4Network | ipaddress.IPv6Network]) -> int:
    """Oracle: from-scratch bitwise common prefix length."""
    if not networks:
        return 0
    if len(networks) == 1:
        return networks[0].prefixlen
    ref = networks[0]
    is_v4 = ref.version == 4
    max_bits = 32 if is_v4 else 128
    ref_int = int(ref.network_address)
    for bit in range(max_bits):
        ref_bit = (ref_int >> (max_bits - 1 - bit)) & 1
        for net in networks[1:]:
            if net.version != ref.version:
                return 0
            net_bit = (int(net.network_address) >> (max_bits - 1 - bit)) & 1
            if net_bit != ref_bit:
                return bit
    return min(n.prefixlen for n in networks)


def oracle_common_prefix_of_pair(
    start: ipaddress._IPAddressBase,
    end: ipaddress._IPAddressBase,
    is_v4: bool,
) -> int:
    """Oracle: prefix length covering range from start to end."""
    max_bits = 32 if is_v4 else 128
    span = int(end) ^ int(start)  # type: ignore[call-overload]
    return max(0, max_bits - span.bit_length())


def oracle_nth_bit(addr: ipaddress._IPAddressBase, bit_index: int, is_v4: bool) -> int:
    """Oracle: value of bit at index (MSB=0)."""
    max_bits = 32 if is_v4 else 128
    if bit_index >= max_bits:
        return 0
    return (int(addr) >> (max_bits - 1 - bit_index)) & 1  # type: ignore[call-overload]


def oracle_format_network_info(network: ipaddress.IPv4Network | ipaddress.IPv6Network) -> dict[str, object]:
    """Oracle: build network info dict using direct ipaddress attributes."""
    is_v4 = network.version == 4
    if is_v4:
        netmask = str(network.netmask)
        broadcast = str(network.broadcast_address) if network.broadcast_address else None
        wildcard = str(network.hostmask)
    else:
        netmask = str(network.netmask)
        broadcast = None
        wildcard = str(network.hostmask)

    if network.num_addresses == 1:
        usable_hosts = 1
    elif network.num_addresses == 2:
        if is_v4:
            usable_hosts = 2
        else:
            usable_hosts = 1
    elif is_v4:
        usable_hosts = network.num_addresses - 2
    else:
        usable_hosts = network.num_addresses - 1

    if network.num_addresses > 2:
        first_host = str(network[1])
        last_host = str(network[-2] if is_v4 else network[-1])
    elif network.num_addresses == 2:
        if is_v4:
            first_host = str(network[0])
            last_host = str(network[1])
        else:
            first_host = str(network[1])
            last_host = str(network[1])
    else:
        first_host = str(network.network_address)
        last_host = str(network.network_address)

    return {
        "network_address": str(network.network_address),
        "netmask": netmask,
        "broadcast_address": broadcast,
        "wildcard_mask": wildcard,
        "first_host": first_host,
        "last_host": last_host,
        "usable_host_count": usable_hosts,
        "total_addresses": network.num_addresses,
        "prefixlen": network.prefixlen,
    }


def oracle_contains_ip(network: ipaddress.IPv4Network | ipaddress.IPv6Network, ip: str) -> bool:
    """Oracle: check IP membership using ipaddress."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr in network


def oracle_contains_in_merged(
    merged: Sequence[ipaddress.IPv4Network | ipaddress.IPv6Network], ip: str
) -> tuple[bool, str | None]:
    """Oracle: check IP membership in merged networks."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False, None
    for net in sorted(merged, key=lambda n: n.network_address):
        if addr in net:
            return True, str(net)
    return False, None


# ---- Test matrix generators -------------------------------------------------

def random_network(v4: bool = True) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    """Generate a random IPv4 or IPv6 network."""
    if v4:
        addr_int = random.randint(0, 2**32 - 1)
        prefix = random.randint(0, 32)
        addr = ipaddress.IPv4Address(addr_int)
        return ipaddress.ip_network(f"{addr}/{prefix}", strict=False)
    else:
        # Generate random IPv6 address as 128-bit integer, then format properly
        addr_int = random.randint(0, 2**128 - 1)
        prefix = random.randint(0, 128)
        # Convert to IPv6 address string
        addr6 = ipaddress.IPv6Address(addr_int)
        return ipaddress.ip_network(f"{addr6}/{prefix}", strict=False)


def generate_hostile_network_matrix() -> list[list[ipaddress.IPv4Network | ipaddress.IPv6Network]]:
    """Generate a hostile matrix of network lists for testing."""
    cases: list[list[ipaddress.IPv4Network | ipaddress.IPv6Network]] = []

    # Empty and single
    cases.append([])
    cases.append([ipaddress.ip_network("10.0.0.0/8")])
    cases.append([ipaddress.ip_network("2001:db8::/32")])

    # Overlapping
    cases.append([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("10.0.0.0/16"),
        ipaddress.ip_network("10.0.1.0/24"),
    ])

    # Adjacent / supernettable
    cases.append([
        ipaddress.ip_network("10.0.0.0/25"),
        ipaddress.ip_network("10.0.0.128/25"),
    ])
    cases.append([
        ipaddress.ip_network("10.0.0.0/24"),
        ipaddress.ip_network("10.0.1.0/24"),
        ipaddress.ip_network("10.0.2.0/24"),
        ipaddress.ip_network("10.0.3.0/24"),
    ])

    # Disjoint
    cases.append([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("172.16.0.0/12"),
    ])

    # Contained
    cases.append([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("10.0.0.0/16"),
        ipaddress.ip_network("10.0.0.0/24"),
    ])

    # IPv6 overlapping
    cases.append([
        ipaddress.ip_network("2001:db8::/32"),
        ipaddress.ip_network("2001:db8:1::/48"),
        ipaddress.ip_network("2001:db8:1:1::/64"),
    ])

    # IPv6 adjacent
    cases.append([
        ipaddress.ip_network("2001:db8::/64"),
        ipaddress.ip_network("2001:db8:0:1::/64"),
    ])

    # Host prefix lengths
    cases.append([
        ipaddress.ip_network("10.0.0.1/32"),
        ipaddress.ip_network("10.0.0.2/32"),
    ])
    cases.append([
        ipaddress.ip_network("2001:db8::1/128"),
        ipaddress.ip_network("2001:db8::2/128"),
    ])

    # Large prefix (small networks)
    cases.append([
        ipaddress.ip_network("10.0.0.0/30"),
        ipaddress.ip_network("10.0.0.4/30"),
    ])

    # IPv4 /31 (RFC 3021 point-to-point)
    cases.append([
        ipaddress.ip_network("10.0.0.0/31"),
        ipaddress.ip_network("10.0.0.2/31"),
    ])

    # IPv6 /127
    cases.append([
        ipaddress.ip_network("2001:db8::/127"),
        ipaddress.ip_network("2001:db8::2/127"),
    ])

    # Randomized matrix
    for _ in range(200):
        count = random.randint(1, 10)
        v4 = random.choice([True, False])
        nets = [random_network(v4) for _ in range(count)]
        cases.append(nets)

    # Mixed version randomized (for robustness) - REMOVED: parse_cidrs rejects these
    # for _ in range(50):
    #     count = random.randint(2, 8)
    #     nets = []
    #     for _ in range(count):
    #         nets.append(random_network(random.choice([True, False])))
    #     cases.append(nets)

    return cases


def generate_subtract_matrix() -> list[tuple[list[ipaddress.IPv4Network | ipaddress.IPv6Network], list[ipaddress.IPv4Network | ipaddress.IPv6Network]]]:
    """Generate (minuend, subtrahend) pairs for subtraction testing."""
    cases: list[tuple[list[ipaddress.IPv4Network | ipaddress.IPv6Network], list[ipaddress.IPv4Network | ipaddress.IPv6Network]]] = []

    # Empty cases
    cases.append(([], []))
    cases.append(([ipaddress.ip_network("10.0.0.0/8")], []))
    cases.append(([], [ipaddress.ip_network("10.0.0.0/8")]))

    # Subtract contained
    cases.append((
        [ipaddress.ip_network("10.0.0.0/8")],
        [ipaddress.ip_network("10.0.0.0/16")],
    ))

    # Subtract overlapping
    cases.append((
        [ipaddress.ip_network("10.0.0.0/16")],
        [ipaddress.ip_network("10.0.0.0/24")],
    ))

    # Subtract adjacent (no overlap)
    cases.append((
        [ipaddress.ip_network("10.0.0.0/24")],
        [ipaddress.ip_network("10.0.1.0/24")],
    ))

    # Subtract larger (full cover)
    cases.append((
        [ipaddress.ip_network("10.0.0.0/24")],
        [ipaddress.ip_network("10.0.0.0/16")],
    ))

    # Multiple minuend, multiple subtrahend
    cases.append((
        [ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("192.168.0.0/16")],
        [ipaddress.ip_network("10.0.0.0/16"), ipaddress.ip_network("192.168.1.0/24")],
    ))

    # IPv6 subtract
    cases.append((
        [ipaddress.ip_network("2001:db8::/32")],
        [ipaddress.ip_network("2001:db8:1::/48")],
    ))

    # Exact match
    cases.append((
        [ipaddress.ip_network("10.0.0.0/8")],
        [ipaddress.ip_network("10.0.0.0/8")],
    ))

    # Disjoint
    cases.append((
        [ipaddress.ip_network("10.0.0.0/8")],
        [ipaddress.ip_network("192.168.0.0/16")],
    ))

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        m_count = random.randint(1, 5)
        s_count = random.randint(1, 5)
        minuend = [random_network(v4) for _ in range(m_count)]
        subtrahend = [random_network(v4) for _ in range(s_count)]
        cases.append((minuend, subtrahend))

    return cases


def generate_prefix_cases() -> list[list[ipaddress.IPv4Network | ipaddress.IPv6Network]]:
    """Generate network lists for common prefix testing."""
    cases: list[list[ipaddress.IPv4Network | ipaddress.IPv6Network]] = []

    cases.append([])
    cases.append([ipaddress.ip_network("10.0.0.0/8")])
    cases.append([ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("10.0.0.0/16")])
    cases.append([ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("192.168.0.0/16")])
    cases.append([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("10.0.1.0/24"),
        ipaddress.ip_network("10.0.2.0/24"),
    ])
    cases.append([
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("192.168.1.0/24"),
        ipaddress.ip_network("192.168.2.0/24"),
    ])
    cases.append([
        ipaddress.ip_network("2001:db8::/32"),
        ipaddress.ip_network("2001:db8:1::/48"),
        ipaddress.ip_network("2001:db8:2::/48"),
    ])

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        count = random.randint(1, 8)
        nets = [random_network(v4) for _ in range(count)]
        cases.append(nets)

    return cases


def generate_pair_prefix_cases() -> list[tuple[ipaddress._IPAddressBase, ipaddress._IPAddressBase, bool]]:
    """Generate (start, end, is_v4) for pair prefix testing."""
    cases: list[tuple[ipaddress._IPAddressBase, ipaddress._IPAddressBase, bool]] = []

    # IPv4
    cases.append((ipaddress.ip_address("10.0.0.0"), ipaddress.ip_address("10.0.0.255"), True))
    cases.append((ipaddress.ip_address("10.0.0.1"), ipaddress.ip_address("10.0.0.2"), True))
    cases.append((ipaddress.ip_address("192.168.0.0"), ipaddress.ip_address("192.168.255.255"), True))
    cases.append((ipaddress.ip_address("0.0.0.0"), ipaddress.ip_address("255.255.255.255"), True))

    # IPv6
    cases.append((ipaddress.ip_address("2001:db8::"), ipaddress.ip_address("2001:db8::ffff:ffff:ffff:ffff"), False))
    cases.append((ipaddress.ip_address("::"), ipaddress.ip_address("ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"), False))

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        if v4:
            start = random.randint(0, 2**32 - 1)
            end = random.randint(start, 2**32 - 1)
        else:
            start = random.randint(0, 2**128 - 1)
            end = random.randint(start, 2**128 - 1)
        cases.append((
            ipaddress.ip_address(start) if v4 else ipaddress.ip_address(start),
            ipaddress.ip_address(end) if v4 else ipaddress.ip_address(end),
            v4,
        ))

    return cases


def generate_nth_bit_cases() -> list[tuple[ipaddress._IPAddressBase, int, bool]]:
    """Generate (addr, bit_index, is_v4) for nth_bit testing."""
    cases: list[tuple[ipaddress._IPAddressBase, int, bool]] = []

    # Known values
    cases.append((ipaddress.ip_address("10.0.0.1"), 0, True))   # MSB of 10 = 0
    cases.append((ipaddress.ip_address("10.0.0.1"), 3, True))   # bit 3 of 10 = 1 (10 = 00001010)
    cases.append((ipaddress.ip_address("255.255.255.255"), 0, True))
    cases.append((ipaddress.ip_address("0.0.0.0"), 0, True))
    cases.append((ipaddress.ip_address("::1"), 0, False))
    cases.append((ipaddress.ip_address("ffff::"), 0, False))

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        if v4:
            addr = ipaddress.ip_address(random.randint(0, 2**32 - 1))
            bit_index = random.randint(0, 33)  # include out-of-range
        else:
            addr = ipaddress.ip_address(random.randint(0, 2**128 - 1))
            bit_index = random.randint(0, 129)
        cases.append((addr, bit_index, v4))

    return cases


def generate_network_info_cases() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Generate networks for format_network_info testing."""
    cases: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []

    # IPv4
    cases.append(ipaddress.ip_network("10.0.0.0/8"))
    cases.append(ipaddress.ip_network("192.168.1.0/24"))
    cases.append(ipaddress.ip_network("10.0.0.1/32"))
    cases.append(ipaddress.ip_network("10.0.0.0/31"))  # RFC 3021
    cases.append(ipaddress.ip_network("10.0.0.0/30"))
    cases.append(ipaddress.ip_network("0.0.0.0/0"))

    # IPv6
    cases.append(ipaddress.ip_network("2001:db8::/32"))
    cases.append(ipaddress.ip_network("2001:db8::1/128"))
    cases.append(ipaddress.ip_network("2001:db8::/127"))
    cases.append(ipaddress.ip_network("2001:db8::/64"))
    cases.append(ipaddress.ip_network("::/0"))

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        cases.append(random_network(v4))

    return cases


def generate_contains_cases() -> list[tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, str]]:
    """Generate (network, ip_str) for contains testing."""
    cases: list[tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, str]] = []

    # IPv4
    cases.append((ipaddress.ip_network("10.0.0.0/8"), "10.0.0.1"))
    cases.append((ipaddress.ip_network("10.0.0.0/8"), "192.168.1.1"))
    cases.append((ipaddress.ip_network("192.168.1.0/24"), "192.168.1.100"))
    cases.append((ipaddress.ip_network("10.0.0.0/31"), "10.0.0.0"))
    cases.append((ipaddress.ip_network("10.0.0.0/31"), "10.0.0.1"))
    cases.append((ipaddress.ip_network("10.0.0.0/31"), "10.0.0.2"))

    # IPv6
    cases.append((ipaddress.ip_network("2001:db8::/32"), "2001:db8::1"))
    cases.append((ipaddress.ip_network("2001:db8::/32"), "2001:db9::1"))
    cases.append((ipaddress.ip_network("::1/128"), "::1"))
    cases.append((ipaddress.ip_network("::1/128"), "::2"))

    # Invalid IPs
    cases.append((ipaddress.ip_network("10.0.0.0/8"), "not-an-ip"))
    cases.append((ipaddress.ip_network("10.0.0.0/8"), ""))
    cases.append((ipaddress.ip_network("10.0.0.0/8"), "999.999.999.999"))

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        net = random_network(v4)
        if v4:
            ip = str(ipaddress.ip_address(random.randint(0, 2**32 - 1)))
        else:
            ip = str(ipaddress.ip_address(random.randint(0, 2**128 - 1)))
        cases.append((net, ip))

    return cases


def generate_merged_contains_cases() -> list[tuple[list[ipaddress.IPv4Network | ipaddress.IPv6Network], str]]:
    """Generate (merged_networks, ip_str) for contains_in_merged testing."""
    cases: list[tuple[list[ipaddress.IPv4Network | ipaddress.IPv6Network], str]] = []

    cases.append(([ipaddress.ip_network("10.0.0.0/8")], "10.0.0.1"))
    cases.append(([ipaddress.ip_network("10.0.0.0/8")], "192.168.1.1"))
    cases.append(([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("192.168.0.0/16"),
    ], "192.168.1.1"))
    cases.append(([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("192.168.0.0/16"),
    ], "10.0.0.1"))
    cases.append(([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("192.168.0.0/16"),
    ], "172.16.1.1"))

    # IPv6
    cases.append(([ipaddress.ip_network("2001:db8::/32")], "2001:db8::1"))
    cases.append(([
        ipaddress.ip_network("2001:db8::/32"),
        ipaddress.ip_network("2001:db9::/32"),
    ], "2001:db9::1"))

    # Empty merged
    cases.append(([], "10.0.0.1"))

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        count = random.randint(1, 5)
        merged = [random_network(v4) for _ in range(count)]
        if v4:
            ip = str(ipaddress.ip_address(random.randint(0, 2**32 - 1)))
        else:
            ip = str(ipaddress.ip_address(random.randint(0, 2**128 - 1)))
        cases.append((merged, ip))

    return cases


def generate_radix_build_cases() -> list[list[ipaddress.IPv4Network | ipaddress.IPv6Network]]:
    """Generate network lists for _build_radix_node testing."""
    cases: list[list[ipaddress.IPv4Network | ipaddress.IPv6Network]] = []

    cases.append([])
    cases.append([ipaddress.ip_network("10.0.0.0/8")])
    cases.append([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("192.168.0.0/16"),
    ])
    cases.append([
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("10.0.1.0/24"),
        ipaddress.ip_network("10.0.2.0/24"),
    ])
    cases.append([
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("192.168.1.0/24"),
        ipaddress.ip_network("192.168.2.0/24"),
        ipaddress.ip_network("192.168.3.0/24"),
    ])
    cases.append([
        ipaddress.ip_network("2001:db8::/32"),
        ipaddress.ip_network("2001:db8:1::/48"),
        ipaddress.ip_network("2001:db8:2::/48"),
    ])

    # Randomized
    for _ in range(200):
        v4 = random.choice([True, False])
        count = random.randint(1, 12)
        nets = [random_network(v4) for _ in range(count)]
        cases.append(nets)

    return cases


# ---- Verification functions -------------------------------------------------

def verify_merge_networks() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for networks in generate_hostile_network_matrix():
        try:
            ours = _merge_networks(networks)
            oracle = oracle_merge_networks(networks)
            ours_str = [str(n) for n in ours]
            oracle_str = [str(n) for n in oracle]
            if ours_str != oracle_str:
                mismatches.append((
                    f"merge_networks({[str(n) for n in networks]})",
                    str(ours_str),
                    str(oracle_str),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"merge_networks({[str(n) for n in networks]})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_subtract_networks() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for minuend, subtrahend in generate_subtract_matrix():
        try:
            ours = _subtract_networks(minuend, subtrahend)
            oracle = oracle_subtract_networks(minuend, subtrahend)
            ours_str = [str(n) for n in ours]
            oracle_str = [str(n) for n in oracle]
            if ours_str != oracle_str:
                mismatches.append((
                    f"subtract_networks(minuend={ [str(n) for n in minuend] }, subtrahend={ [str(n) for n in subtrahend] })",
                    str(ours_str),
                    str(oracle_str),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"subtract_networks(minuend={ [str(n) for n in minuend] }, subtrahend={ [str(n) for n in subtrahend] })",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_common_prefix_length() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for networks in generate_prefix_cases():
        try:
            ours = _common_prefix_length(networks)
            oracle = oracle_common_prefix_length(networks)
            if ours != oracle:
                mismatches.append((
                    f"common_prefix_length({[str(n) for n in networks]})",
                    str(ours),
                    str(oracle),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"common_prefix_length({[str(n) for n in networks]})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_common_prefix_of_pair() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for start, end, is_v4 in generate_pair_prefix_cases():
        try:
            ours = _common_prefix_of_pair(start, end, is_v4)
            oracle = oracle_common_prefix_of_pair(start, end, is_v4)
            if ours != oracle:
                mismatches.append((
                    f"common_prefix_of_pair({start}, {end}, is_v4={is_v4})",
                    str(ours),
                    str(oracle),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"common_prefix_of_pair({start}, {end}, is_v4={is_v4})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_nth_bit() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for addr, bit_index, is_v4 in generate_nth_bit_cases():
        try:
            ours = _nth_bit(addr, bit_index, is_v4)
            oracle = oracle_nth_bit(addr, bit_index, is_v4)
            if ours != oracle:
                mismatches.append((
                    f"nth_bit({addr}, {bit_index}, is_v4={is_v4})",
                    str(ours),
                    str(oracle),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"nth_bit({addr}, {bit_index}, is_v4={is_v4})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_format_network_info() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for network in generate_network_info_cases():
        try:
            ours = _format_network_info(network)
            oracle = oracle_format_network_info(network)
            # Compare field by field
            for key in oracle:
                if ours.get(key) != oracle[key]:
                    mismatches.append((
                        f"format_network_info({network})[{key}]",
                        str(ours.get(key)),
                        str(oracle[key]),
                    ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"format_network_info({network})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_contains_ip() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for network, ip in generate_contains_cases():
        try:
            ours = _contains_ip(network, ip)
            oracle = oracle_contains_ip(network, ip)
            if ours != oracle:
                mismatches.append((
                    f"contains_ip({network}, {ip!r})",
                    str(ours),
                    str(oracle),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"contains_ip({network}, {ip!r})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_contains_in_merged() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for merged, ip in generate_merged_contains_cases():
        try:
            ours = _contains_in_merged(merged, ip)
            oracle = oracle_contains_in_merged(merged, ip)
            if ours != oracle:
                mismatches.append((
                    f"contains_in_merged({[str(n) for n in merged]}, {ip!r})",
                    str(ours),
                    str(oracle),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"contains_in_merged({[str(n) for n in merged]}, {ip!r})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))
    return mismatches


def verify_build_radix_node() -> list[tuple[str, str, str]]:
    """Verify _build_radix_node structural invariants (no oracle, just no-crash + invariants)."""
    mismatches: list[tuple[str, str, str]] = []
    for networks in generate_radix_build_cases():
        try:
            root = _build_radix_node(networks)
            if root is None:
                if networks:
                    mismatches.append((
                        f"build_radix_node({[str(n) for n in networks]})",
                        "None",
                        "expected dict for non-empty input",
                    ))
                continue
            # Verify required keys
            required_keys = {"prefix", "start_address", "end_address", "total_addresses", "networks", "children", "depth"}
            missing = required_keys - set(root.keys())
            if missing:
                mismatches.append((
                    f"build_radix_node({[str(n) for n in networks]})",
                    f"missing keys: {missing}",
                    "all required keys present",
                ))
            # Verify prefix is valid CIDR
            try:
                ipaddress.ip_network(root["prefix"], strict=False)  # type: ignore[arg-type]
            except Exception:  # noqa: BLE001
                mismatches.append((
                    f"build_radix_node({[str(n) for n in networks]})",
                    f"invalid prefix: {root['prefix']}",
                    "valid CIDR prefix",
                ))
            # Verify start/end are valid addresses
            try:
                ipaddress.ip_address(root["start_address"])  # type: ignore[arg-type]
                ipaddress.ip_address(root["end_address"])  # type: ignore[arg-type]
            except Exception:  # noqa: BLE001
                mismatches.append((
                    f"build_radix_node({[str(n) for n in networks]})",
                    f"invalid start/end: {root['start_address']} / {root['end_address']}",
                    "valid IP addresses",
                ))
            # Verify total_addresses is positive int
            if not isinstance(root["total_addresses"], int) or root["total_addresses"] <= 0:
                mismatches.append((
                    f"build_radix_node({[str(n) for n in networks]})",
                    f"invalid total_addresses: {root['total_addresses']}",
                    "positive int",
                ))
            # Verify networks list
            if not isinstance(root["networks"], list):
                mismatches.append((
                    f"build_radix_node({[str(n) for n in networks]})",
                    f"networks not a list: {type(root['networks'])}",
                    "list of CIDR strings",
                ))
            # Verify children structure
            children = root["children"]
            if not isinstance(children, list):
                mismatches.append((
                    f"build_radix_node({[str(n) for n in networks]})",
                    f"children not a list: {type(children)}",
                    "list",
                ))
            else:
                for child in children:
                    if not isinstance(child, dict):
                        mismatches.append((
                            f"build_radix_node({[str(n) for n in networks]})",
                            f"child not a dict: {type(child)}",
                            "dict",
                        ))
                    elif "side" not in child or "node" not in child:
                        mismatches.append((
                            f"build_radix_node({[str(n) for n in networks]})",
                            f"child missing side/node: {child}",
                            "child with side and node",
                        ))
                    elif child["node"] is not None:
                        # Recursively validate child node
                        child_mismatches = _validate_radix_node_recursive(child["node"])
                        for m in child_mismatches:
                            mismatches.append((
                                f"build_radix_node({[str(n) for n in networks]}) child {child['side']}",
                                m[0],
                                m[1],
                            ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"build_radix_node({[str(n) for n in networks]})",
                f"EXCEPTION: {e}",
                "no exception",
            ))
    return mismatches


def _validate_radix_node_recursive(node: dict[str, Any]) -> list[tuple[str, str]]:
    """Recursively validate radix node structure. Returns list of (got, expected)."""
    mismatches = []
    required_keys = {"prefix", "start_address", "end_address", "total_addresses", "networks", "children", "depth"}
    missing = required_keys - set(node.keys())
    if missing:
        mismatches.append((f"missing keys: {missing}", "all required keys present"))
    try:
        ipaddress.ip_network(node["prefix"], strict=False)
    except Exception:  # noqa: BLE001
        mismatches.append((f"invalid prefix: {node['prefix']}", "valid CIDR prefix"))
    try:
        ipaddress.ip_address(node["start_address"])
        ipaddress.ip_address(node["end_address"])
    except Exception:  # noqa: BLE001
        mismatches.append((f"invalid start/end: {node['start_address']} / {node['end_address']}", "valid IP addresses"))
    if not isinstance(node["total_addresses"], int) or node["total_addresses"] <= 0:
        mismatches.append((f"invalid total_addresses: {node['total_addresses']}", "positive int"))
    if not isinstance(node["networks"], list):
        mismatches.append((f"networks not a list: {type(node['networks'])}", "list of CIDR strings"))
    children = node["children"]
    if not isinstance(children, list):
        mismatches.append((f"children not a list: {type(children)}", "list"))
    else:
        for child in children:
            if not isinstance(child, dict):
                mismatches.append((f"child not a dict: {type(child)}", "dict"))
            elif "side" not in child or "node" not in child:
                mismatches.append((f"child missing side/node: {child}", "child with side and node"))
            elif child["node"] is not None:
                mismatches.extend(_validate_radix_node_recursive(child["node"]))
    return mismatches


def verify_collapse_networks() -> list[tuple[str, str, str]]:
    """Verify _collapse_v4_networks and _collapse_v6_networks against ipaddress.collapse_addresses."""
    mismatches: list[tuple[str, str, str]] = []

    # Test IPv4 collapse
    v4_cases = [
        (ipaddress.ip_network("10.0.0.0/25"), ipaddress.ip_network("10.0.0.128/25")),  # adjacent -> /24
        (ipaddress.ip_network("10.0.0.0/24"), ipaddress.ip_network("10.0.0.0/25")),   # contained
        (ipaddress.ip_network("10.0.0.0/25"), ipaddress.ip_network("10.0.1.0/24")),   # disjoint
        (ipaddress.ip_network("10.0.0.0/24"), ipaddress.ip_network("10.0.1.0/24")),   # adjacent -> /23
        (ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("192.168.0.0/16")), # disjoint large
    ]
    for a, b in v4_cases:
        try:
            ours_v4 = _collapse_v4_networks(a, b)  # type: ignore[arg-type]
            oracle_v4 = list(ipaddress.collapse_addresses([a, b]))  # type: ignore[type-var]
            ours_str = [str(n) for n in ours_v4]
            oracle_str = [str(n) for n in oracle_v4]
            if ours_str != oracle_str:
                mismatches.append((
                    f"collapse_v4({a}, {b})",
                    str(ours_str),
                    str(oracle_str),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"collapse_v4({a}, {b})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))

    # Test IPv6 collapse
    v6_cases = [
        (ipaddress.ip_network("2001:db8::/64"), ipaddress.ip_network("2001:db8:0:1::/64")),  # adjacent -> /63
        (ipaddress.ip_network("2001:db8::/32"), ipaddress.ip_network("2001:db8::/48")),     # contained
        (ipaddress.ip_network("2001:db8::/64"), ipaddress.ip_network("2001:db9::/64")),     # disjoint
    ]
    for a, b in v6_cases:
        try:
            ours = _collapse_v6_networks(a, b)  # type: ignore[arg-type]
            oracle_v6 = list(ipaddress.collapse_addresses([a, b]))  # type: ignore[type-var]
            ours_str = [str(n) for n in ours]
            oracle_str = [str(n) for n in oracle_v6]
            if ours_str != oracle_str:
                mismatches.append((
                    f"collapse_v6({a}, {b})",
                    str(ours_str),
                    str(oracle_str),
                ))
        except Exception as e:  # noqa: BLE001
            mismatches.append((
                f"collapse_v6({a}, {b})",
                f"EXCEPTION: {e}",
                "oracle_ok",
            ))

    return mismatches


def main() -> int:
    all_mismatches: list[tuple[str, ...]] = []

    print("Verifying _merge_networks...")
    all_mismatches += [("merge_networks",) + m for m in verify_merge_networks()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'merge_networks'])}")

    print("Verifying _subtract_networks...")
    all_mismatches += [("subtract_networks",) + m for m in verify_subtract_networks()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'subtract_networks'])}")

    print("Verifying _common_prefix_length...")
    all_mismatches += [("common_prefix_length",) + m for m in verify_common_prefix_length()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'common_prefix_length'])}")

    print("Verifying _common_prefix_of_pair...")
    all_mismatches += [("common_prefix_of_pair",) + m for m in verify_common_prefix_of_pair()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'common_prefix_of_pair'])}")

    print("Verifying _nth_bit...")
    all_mismatches += [("nth_bit",) + m for m in verify_nth_bit()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'nth_bit'])}")

    print("Verifying _format_network_info...")
    all_mismatches += [("format_network_info",) + m for m in verify_format_network_info()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'format_network_info'])}")

    print("Verifying _contains_ip...")
    all_mismatches += [("contains_ip",) + m for m in verify_contains_ip()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'contains_ip'])}")

    print("Verifying _contains_in_merged...")
    all_mismatches += [("contains_in_merged",) + m for m in verify_contains_in_merged()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'contains_in_merged'])}")

    print("Verifying _build_radix_node invariants...")
    all_mismatches += [("build_radix_node",) + m for m in verify_build_radix_node()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'build_radix_node'])}")

    print("Verifying _collapse_v4_networks / _collapse_v6_networks...")
    all_mismatches += [("collapse_networks",) + m for m in verify_collapse_networks()]
    print(f"  mismatches: {len([m for m in all_mismatches if m[0] == 'collapse_networks'])}")

    if all_mismatches:
        print("\nMISMATCHES FOUND:")
        for m in all_mismatches[:30]:
            print(f"  {m}")
        if len(all_mismatches) > 30:
            print(f"  ... and {len(all_mismatches) - 30} more")
        print(f"\nTOTAL MISMATCHES: {len(all_mismatches)}")
        return 1

    print("\nALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())