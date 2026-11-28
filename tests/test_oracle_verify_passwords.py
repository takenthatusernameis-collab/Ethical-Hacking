"""Oracle verification tests for ethscan.passwords pure helpers."""

from __future__ import annotations

import oracle_verify_passwords


def test_oracle_verify_passwords() -> None:
    assert oracle_verify_passwords.main() == 0