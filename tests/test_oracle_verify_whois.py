"""Oracle verification tests for ethscan.whois pure helpers.

These tests verify the pure helper functions in ethscan.whois against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_whois.py; this file exposes them as regression tests.

Functions verified:
- parse_whois (against a from-scratch field-extraction oracle)
- extract_referral_server (against a from-scratch referral oracle)
"""

from __future__ import annotations

from typing import Any

from oracle_verify_whois import (
    verify_extract_referral_server,
    verify_parse_whois,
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


def test_parse_whois_matches_oracle() -> None:
    """parse_whois matches the from-scratch field-extraction oracle."""
    _fail_on_mismatches("parse_whois", verify_parse_whois())


def test_extract_referral_server_matches_oracle() -> None:
    """extract_referral_server matches the from-scratch referral oracle."""
    _fail_on_mismatches("extract_referral_server", verify_extract_referral_server())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])