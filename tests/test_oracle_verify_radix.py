"""Oracle verification tests for ethscan.radix pure helpers.

These tests verify the pure helper functions in ethscan.radix against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_radix.py; this file exposes them as regression tests.

Functions verified:
- _merge_networks (against ipaddress.collapse_addresses)
- _subtract_networks (against manual set-difference oracle)
- _common_prefix_length (against from-scratch bitwise oracle)
- _common_prefix_of_pair (against from-scratch bitwise oracle)
- _nth_bit (against from-scratch bitwise oracle)
- _format_network_info (against direct ipaddress attribute access)
- _contains_ip (against ipaddress membership)
- _contains_in_merged (against ipaddress membership)
- _build_radix_node (structural invariants)
- _collapse_v4_networks / _collapse_v6_networks (against ipaddress.collapse_addresses)
"""

from __future__ import annotations

from oracle_verify_radix import (
    verify_build_radix_node,
    verify_collapse_networks,
    verify_common_prefix_length,
    verify_common_prefix_of_pair,
    verify_contains_in_merged,
    verify_contains_ip,
    verify_format_network_info,
    verify_merge_networks,
    verify_nth_bit,
    verify_subtract_networks,
)

import pytest


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[str, str, str]]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func_name}({inp}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_merge_networks_matches_ipaddress_collapse() -> None:
    """_merge_networks matches ipaddress.collapse_addresses for all valid inputs."""
    _fail_on_mismatches("_merge_networks", verify_merge_networks())


def test_subtract_networks_matches_oracle() -> None:
    """_subtract_networks matches manual set-difference oracle."""
    _fail_on_mismatches("_subtract_networks", verify_subtract_networks())


def test_common_prefix_length_matches_oracle() -> None:
    """_common_prefix_length matches from-scratch bitwise oracle."""
    _fail_on_mismatches("_common_prefix_length", verify_common_prefix_length())


def test_common_prefix_of_pair_matches_oracle() -> None:
    """_common_prefix_of_pair matches from-scratch bitwise oracle."""
    _fail_on_mismatches("_common_prefix_of_pair", verify_common_prefix_of_pair())


def test_nth_bit_matches_oracle() -> None:
    """_nth_bit matches from-scratch bitwise oracle."""
    _fail_on_mismatches("_nth_bit", verify_nth_bit())


def test_format_network_info_matches_ipaddress() -> None:
    """_format_network_info fields match direct ipaddress attribute access."""
    _fail_on_mismatches("_format_network_info", verify_format_network_info())


def test_contains_ip_matches_ipaddress() -> None:
    """_contains_ip matches ipaddress membership test."""
    _fail_on_mismatches("_contains_ip", verify_contains_ip())


def test_contains_in_merged_matches_oracle() -> None:
    """_contains_in_merged matches ipaddress membership over merged networks."""
    _fail_on_mismatches("_contains_in_merged", verify_contains_in_merged())


def test_build_radix_node_invariants() -> None:
    """_build_radix_node satisfies structural invariants (no crash, valid structure)."""
    _fail_on_mismatches("_build_radix_node", verify_build_radix_node())


def test_collapse_networks_matches_ipaddress() -> None:
    """_collapse_v4_networks/_collapse_v6_networks match ipaddress.collapse_addresses."""
    _fail_on_mismatches("_collapse_networks", verify_collapse_networks())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])