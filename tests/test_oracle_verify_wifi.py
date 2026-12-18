"""Oracle verification tests for ethscan.wifi pure helpers."""

from __future__ import annotations

import oracle_verify_wifi


def test_oracle_verify_wifi() -> None:
    assert oracle_verify_wifi.main() == 0
