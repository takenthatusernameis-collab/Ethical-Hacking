"""Oracle verification tests for ethscan.jwt pure helpers."""

from __future__ import annotations

import oracle_verify_jwt


def test_oracle_verify_jwt() -> None:
    assert oracle_verify_jwt.main() == 0
