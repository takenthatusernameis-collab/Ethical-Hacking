"""Oracle verification tests for ethscan.ssh pure helpers.

These tests verify the pure helper functions in ethscan.ssh against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_ssh.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- _parse_ssh_banner
- _parse_kexinit
- _analyze_algorithms
"""

from __future__ import annotations

from oracle_verify_ssh import (
    verify_analyze_algorithms,
    verify_parse_kexinit,
    verify_parse_ssh_banner,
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


def test_parse_ssh_banner_matches_oracle() -> None:
    """_parse_ssh_banner output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_ssh_banner", verify_parse_ssh_banner())


def test_parse_kexinit_matches_oracle() -> None:
    """_parse_kexinit output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_kexinit", verify_parse_kexinit())


def test_analyze_algorithms_matches_oracle() -> None:
    """_analyze_algorithms output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_analyze_algorithms", verify_analyze_algorithms())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])