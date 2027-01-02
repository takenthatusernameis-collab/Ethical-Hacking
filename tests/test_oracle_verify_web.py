"""Oracle verification tests for ethscan.web pure helpers."""

from __future__ import annotations

import pytest

import oracle_verify_web
from ethscan.web import _parse_url


def test_oracle_verify_web() -> None:
    assert oracle_verify_web.main() == 0


@pytest.mark.parametrize(
    "target",
    (
        "http://user:pass@2001:db8::1:8080/path",
        "https://user@::1:6379",
        "http://user:pass@[2001:db8::1]:8080/path",
        "http://user:pass@2001:db8::1",
    ),
)
def test_oracle_matches_source_for_userinfo_and_unbracketed_ipv6(
    target: str,
) -> None:
    """The oracle keeps an unbracketed IPv6 host when userinfo is present."""
    assert oracle_verify_web.oracle_parse_url(target) == _parse_url(target)
