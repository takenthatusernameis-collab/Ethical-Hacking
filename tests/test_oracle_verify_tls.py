"""Oracle verification tests for ethscan.tls pure helpers."""

from __future__ import annotations

import oracle_verify_tls


def test_oracle_verify_tls() -> None:
    assert oracle_verify_tls.main() == 0
