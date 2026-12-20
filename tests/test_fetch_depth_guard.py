"""The API fetchers reject bodies nested deeper than MAX_FETCH_DEPTH.

The existing deep-body probes use a depth the JSON parser itself rejects on
some interpreters, so the application-level guard was exercised there only
through the parser error path. These tests use bodies that parse on every
supported Python but exceed the guard, covering the rejection branch directly.
"""

from __future__ import annotations

from unittest.mock import patch

from ethscan import cert, cve, geo

MAX_FETCH_DEPTH = 500
_DEEP_LIST = b"[" * (MAX_FETCH_DEPTH + 1) + b"]" * (MAX_FETCH_DEPTH + 1)
_DEEP_CVE_BODY = b'{"deep": ' + b"[" * MAX_FETCH_DEPTH + b"]" * MAX_FETCH_DEPTH + b"}"


def _response(body: bytes) -> object:
    class Response:
        def __enter__(self) -> object:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def read(self) -> bytes:
            return body

    return Response()


def test_fetch_cert_data_depth_guard() -> None:
    with patch("urllib.request.urlopen", return_value=_response(_DEEP_LIST)):
        assert cert._fetch_cert_data("example.com", timeout=1.0) is None


def test_fetch_cve_data_depth_guard() -> None:
    with patch("urllib.request.urlopen", return_value=_response(_DEEP_CVE_BODY)):
        assert cve._fetch_cve_data("CVE-X", timeout=1.0) is None


def test_fetch_geo_data_depth_guard() -> None:
    with patch("urllib.request.urlopen", return_value=_response(_DEEP_LIST)):
        assert geo._fetch_geo_data("8.8.8.8", timeout=1.0) is None