"""Oracle verification tests for ethscan.config pure helpers."""

from __future__ import annotations

import oracle_verify_config


def test_oracle_verify_config() -> None:
    assert oracle_verify_config.main() == 0
