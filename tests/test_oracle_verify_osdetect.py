"""Oracle verification tests for ethscan.osdetect pure helpers."""

from __future__ import annotations

import oracle_verify_osdetect


def test_oracle_verify_osdetect() -> None:
    assert oracle_verify_osdetect.main() == 0
