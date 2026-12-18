"""Oracle verification tests for ethscan.s3 pure helpers."""

from __future__ import annotations

import oracle_verify_s3


def test_oracle_verify_s3() -> None:
    assert oracle_verify_s3.main() == 0
