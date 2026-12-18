"""Oracle verification tests for ethscan.ssl pure helpers."""

from __future__ import annotations

import oracle_verify_ssl


def test_oracle_verify_ssl() -> None:
    assert oracle_verify_ssl.main() == 0
