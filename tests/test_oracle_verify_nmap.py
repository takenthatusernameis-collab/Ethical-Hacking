"""Oracle verification tests for ethscan.nmap pure helpers."""

from __future__ import annotations

import oracle_verify_nmap


def test_oracle_verify_nmap() -> None:
    assert oracle_verify_nmap.main() == 0
