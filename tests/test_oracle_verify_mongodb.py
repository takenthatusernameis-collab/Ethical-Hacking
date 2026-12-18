"""Oracle verification tests for ethscan.mongodb pure helpers."""

from __future__ import annotations

import oracle_verify_mongodb


def test_oracle_verify_mongodb() -> None:
    assert oracle_verify_mongodb.main() == 0