"""Oracle verification tests for ethscan.completion pure helpers."""

from __future__ import annotations

import oracle_verify_completion


def test_oracle_verify_completion() -> None:
    assert oracle_verify_completion.main() == 0
