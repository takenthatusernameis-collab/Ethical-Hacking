"""Oracle verification tests for ethscan.urlcheck pure helpers."""

from __future__ import annotations

import oracle_verify_urlcheck


def test_oracle_verify_urlcheck() -> None:
    assert oracle_verify_urlcheck.main() == 0
