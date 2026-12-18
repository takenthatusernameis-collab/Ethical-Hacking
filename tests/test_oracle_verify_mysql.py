"""Oracle verification tests for ethscan.mysql pure helpers."""

from __future__ import annotations

import oracle_verify_mysql


def test_oracle_verify_mysql() -> None:
    assert oracle_verify_mysql.main() == 0
