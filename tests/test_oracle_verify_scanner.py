"""Oracle verification tests for ethscan.scanner pure helpers.

These tests verify the pure helper functions in ethscan.scanner against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_scanner.py; this file exposes them as regression tests.

Functions verified:
- parse_port_range (against a from-scratch port specification parser)
- resolve_port_list (against a from-scratch port specification parser with profile support)
"""

from __future__ import annotations

from typing import Any

from oracle_verify_scanner import (
    verify_parse_port_range,
    verify_resolve_port_list,
)

import pytest


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[Any, ...]]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func_name}({inp}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_parse_port_range_matches_oracle() -> None:
    """parse_port_range matches the from-scratch port specification oracle."""
    _fail_on_mismatches("parse_port_range", verify_parse_port_range())


def test_resolve_port_list_matches_oracle() -> None:
    """resolve_port_list matches the from-scratch port specification oracle with profile support."""
    _fail_on_mismatches("resolve_port_list", verify_resolve_port_list())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
