"""Oracle verification tests for ethscan.smtp pure helpers."""

from __future__ import annotations

import oracle_verify_smtp


def test_oracle_verify_smtp() -> None:
    assert oracle_verify_smtp.main() == 0
