"""Oracle verification tests for ethscan.web pure helpers."""

from __future__ import annotations

import oracle_verify_web


def test_oracle_verify_web() -> None:
    assert oracle_verify_web.main() == 0
