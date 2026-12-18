"""Oracle verification tests for ethscan.cli pure option validators."""

from __future__ import annotations

import oracle_verify_cli


def test_oracle_verify_cli() -> None:
    assert oracle_verify_cli.main() == 0
