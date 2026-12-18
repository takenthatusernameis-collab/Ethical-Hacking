"""Oracle verification tests for ethscan.cert pure helpers."""

from __future__ import annotations

import oracle_verify_cert


def test_oracle_verify_cert() -> None:
    assert oracle_verify_cert.main() == 0
