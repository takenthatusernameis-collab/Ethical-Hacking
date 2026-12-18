"""Oracle verification tests for ethscan.cve pure helpers."""

from __future__ import annotations

import oracle_verify_cve


def test_oracle_verify_cve() -> None:
    assert oracle_verify_cve.main() == 0
