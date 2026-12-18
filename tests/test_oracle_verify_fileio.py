"""Oracle verification tests for ethscan.fileio pure helpers."""

from __future__ import annotations

import oracle_verify_fileio


def test_oracle_verify_fileio() -> None:
    assert oracle_verify_fileio.main() == 0
