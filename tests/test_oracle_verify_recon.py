"""Oracle verification tests for ethscan.recon pure helpers."""

from __future__ import annotations

import oracle_verify_recon


def test_oracle_verify_recon() -> None:
    assert oracle_verify_recon.main() == 0
