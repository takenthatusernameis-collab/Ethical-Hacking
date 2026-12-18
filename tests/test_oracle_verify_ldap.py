"""Oracle verification tests for ethscan.ldap pure helpers."""

from __future__ import annotations

import oracle_verify_ldap


def test_oracle_verify_ldap() -> None:
    assert oracle_verify_ldap.main() == 0
