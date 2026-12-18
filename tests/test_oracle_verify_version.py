"""Oracle verification tests for ethscan.version pure helpers."""

from __future__ import annotations

import oracle_verify_version


def test_oracle_verify_version() -> None:
    assert oracle_verify_version.main() == 0
