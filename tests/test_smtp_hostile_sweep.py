"""Permanent sweep test: a hostile SMTP answer is reported, never raised."""
from __future__ import annotations

from ethscan import smtp
from ethscan.smtp import _SocketLike


TARGET = "127.0.0.1"


class _HostileSocket:
    def __init__(self, body: bytes):
        self._body = body
        self._sent = False

    def settimeout(self, timeout: float) -> None:
        return None

    def recv(self, bufsize: int) -> bytes:
        if self._sent:
            return b""
        self._sent = True
        return self._body

    def send(self, data: bytes) -> int:
        return len(data)

    def close(self) -> None:
        return None


def test_hostile_answer_is_reported_not_raised() -> None:
    for body in (b"", b"not smtp", b"\x00\xff", b"220 hostile\r\n"):
        def connector(addr: tuple[str, int], timeout: float, body: bytes = body) -> _SocketLike:
            return _HostileSocket(body)

        results = smtp.run_smtp(TARGET, check_starttls=False, check_relay=False, connector=connector)
        assert isinstance(results, dict)
        assert "error" in results


def test_transport_failure_is_reported_not_raised() -> None:
    def connector(addr: tuple[str, int], timeout: float) -> _SocketLike:
        raise OSError("connection refused")

    results = smtp.run_smtp(TARGET, connector=connector)
    assert isinstance(results, dict)
    assert results.get("error")


def test_unnamed_transport_failure_is_reported_not_raised() -> None:
    def connector(addr: tuple[str, int], timeout: float) -> _SocketLike:
        raise RuntimeError("boom")

    results = smtp.run_smtp(TARGET, connector=connector)
    assert isinstance(results, dict)
    assert results.get("error")
