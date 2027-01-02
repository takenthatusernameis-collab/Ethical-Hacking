"""Oracle verification tests for ethscan.ldap pure helpers."""

from __future__ import annotations

import pytest

import oracle_verify_ldap
from ethscan.ldap import _normalize_target as normalize_ldap


def test_oracle_verify_ldap() -> None:
    assert oracle_verify_ldap.main() == 0


@pytest.mark.parametrize(
    "target",
    (
        "ldap://user:pass@2001:db8::1",
        "ldap://user:pass@2001:db8::1:389",
        "ldap://user@2001:db8::1",
        "ldap://user@2001:db8::1:636",
    ),
)
def test_oracle_matches_source_for_userinfo_and_unbracketed_ipv6(
    target: str,
) -> None:
    """The oracle keeps an unbracketed IPv6 host when userinfo is present."""
    assert oracle_verify_ldap.oracle_normalize_target(target) == normalize_ldap(target)
