"""Oracle verification tests for ethscan.netbios pure helpers."""

from __future__ import annotations

import oracle_verify_netbios


def test_oracle_verify_netbios() -> None:
    assert oracle_verify_netbios.main() == 0
