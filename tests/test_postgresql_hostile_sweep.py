"""Permanent sweep test: a hostile PostgreSQL answer is reported, never raised."""
from __future__ import annotations

from typing import Callable

from ethscan import postgresql


TARGET = "127.0.0.1"

HOSTILE_BODIES: tuple[bytes, ...] = (
    b"",
    b"not postgresql at all",
    b"\x00" * 9,
    b"\x52\x00\x00\x00\x08\x00\x00\x00\x00",
    b"hello world",
    bytes(range(256)),
    b"\x00\xff\xfe\xfd",
    b"\x52\x00\x00\x05\x00\x00\x00\x00",
    b"\x4e\x00\x00\x05\x00\x00\x00\x00",
)


def _connector_for(body: bytes) -> Callable[..., tuple[bytes | None, str | None]]:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        return body, None

    return connector


def test_hostile_answer_is_reported_not_raised() -> None:
    for body in HOSTILE_BODIES:
        results = postgresql.run_postgresql(TARGET, connector=_connector_for(body))
        assert isinstance(results, dict)
        assert "error" in results


def test_transport_failure_is_reported_not_raised() -> None:
    def connector(host: str, port: int, request: bytes, timeout: float) -> tuple[bytes | None, str | None]:
        raise OSError("connection refused")

    results = postgresql.run_postgresql(TARGET, connector=connector)
    assert isinstance(results, dict)
    assert results.get("error")
