"""Oracle verification tests for ethscan.stale pure helpers."""

from __future__ import annotations

import oracle_verify_stale


def test_oracle_verify_stale() -> None:
    assert oracle_verify_stale.main() == 0
