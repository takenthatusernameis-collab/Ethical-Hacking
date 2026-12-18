"""Oracle verification tests for ethscan.report pure helpers."""

from __future__ import annotations

import oracle_verify_report


def test_oracle_verify_report() -> None:
    assert oracle_verify_report.main() == 0
