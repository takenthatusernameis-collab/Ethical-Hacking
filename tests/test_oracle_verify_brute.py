"""Oracle verification tests for ethscan.brute pure helpers."""

from __future__ import annotations

import oracle_verify_brute


def test_oracle_verify_brute() -> None:
    assert oracle_verify_brute.main() == 0
