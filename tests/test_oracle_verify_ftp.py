"""Oracle verification tests for ethscan.ftp pure helpers."""

from __future__ import annotations

import oracle_verify_ftp


def test_oracle_verify_ftp() -> None:
    assert oracle_verify_ftp.main() == 0
