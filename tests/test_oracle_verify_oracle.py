"""Oracle verification tests for ethscan.oracle pure helpers."""

from __future__ import annotations

import pytest

import oracle_verify_oracle
from ethscan.oracle import _normalize_target as normalize_oracle


def test_oracle_verify_oracle() -> None:
    assert oracle_verify_oracle.main() == 0


@pytest.mark.parametrize(
    "target",
    (
        "oracle://user:pass@2001:db8::1",
        "oracle://user:pass@2001:db8::1:1521",
        "oracle://user@2001:db8::1",
        "oracle://user@2001:db8::1:1522",
    ),
)
def test_oracle_matches_source_for_userinfo_and_unbracketed_ipv6(
    target: str,
) -> None:
    """The oracle keeps an unbracketed IPv6 host when userinfo is present."""
    assert oracle_verify_oracle.oracle_normalize_target(target) == normalize_oracle(target)
