"""Oracle verification tests for ethscan.headers pure helpers."""

from __future__ import annotations

import oracle_verify_headers


def test_oracle_verify_headers() -> None:
    assert oracle_verify_headers.main() == 0
