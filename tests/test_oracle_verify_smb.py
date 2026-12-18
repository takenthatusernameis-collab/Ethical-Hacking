"""Oracle verification tests for ethscan.smb pure helpers."""

from __future__ import annotations

import oracle_verify_smb


def test_oracle_verify_smb() -> None:
    assert oracle_verify_smb.main() == 0
