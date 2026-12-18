"""Oracle verification tests for ethscan.oracle pure helpers."""

from __future__ import annotations

import oracle_verify_oracle


def test_oracle_verify_oracle() -> None:
    assert oracle_verify_oracle.main() == 0
