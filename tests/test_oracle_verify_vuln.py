"""Oracle verification tests for ethscan.vuln pure helpers."""

from __future__ import annotations

import oracle_verify_vuln


def test_oracle_verify_vuln() -> None:
    assert oracle_verify_vuln.main() == 0
