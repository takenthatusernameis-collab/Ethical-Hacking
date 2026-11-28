"""Oracle verification tests for ethscan.mac pure helpers.

These tests verify the pure helper functions in ethscan.mac against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_mac.py; this file exposes them as regression tests.

Functions verified:
- _is_mac_address (against a from-scratch pattern oracle)
- _strip_mac_port (against a from-scratch splitter oracle)
- _is_ip_address (against the stdlib ipaddress oracle)
- _extract_oui (against a from-scratch normalisation oracle)
- _normalize_mac_for_api (against a from-scratch normalisation oracle)
"""

from __future__ import annotations

from oracle_verify_mac import (
    verify_extract_oui,
    verify_is_ip_address,
    verify_is_mac_address,
    verify_normalize_mac_for_api,
    verify_strip_mac_port,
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


def test_is_mac_address_matches_oracle() -> None:
    """_is_mac_address matches the from-scratch pattern oracle."""
    _fail_on_mismatches("_is_mac_address", verify_is_mac_address())


def test_strip_mac_port_matches_oracle() -> None:
    """_strip_mac_port matches the from-scratch splitter oracle."""
    _fail_on_mismatches("_strip_mac_port", verify_strip_mac_port())


def test_is_ip_address_matches_oracle() -> None:
    """_is_ip_address matches the stdlib ipaddress oracle."""
    _fail_on_mismatches("_is_ip_address", verify_is_ip_address())


def test_extract_oui_matches_oracle() -> None:
    """_extract_oui matches the from-scratch normalisation oracle."""
    _fail_on_mismatches("_extract_oui", verify_extract_oui())


def test_normalize_mac_for_api_matches_oracle() -> None:
    """_normalize_mac_for_api matches the from-scratch normalisation oracle."""
    _fail_on_mismatches("_normalize_mac_for_api", verify_normalize_mac_for_api())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])