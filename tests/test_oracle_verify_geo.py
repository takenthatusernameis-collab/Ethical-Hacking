"""Oracle verification tests for ethscan.geo pure helpers."""

from __future__ import annotations

import oracle_verify_geo


def test_oracle_verify_geo() -> None:
    assert oracle_verify_geo.main() == 0