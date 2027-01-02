"""CLI regression tests: API URLs with userinfo + unbracketed IPv6 literals."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner

from ethscan.cli import cli


def _make_runner() -> CliRunner:
    try:
        return CliRunner(mix_stderr=False)  # type: ignore[call-arg]
    except TypeError:
        return CliRunner()


def _fake_urlopen_factory(captured: list[str], body: bytes) -> Any:
    mock = MagicMock()
    mock.__enter__.return_value.read.return_value = body

    def func(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        captured.append(getattr(req, "full_url", str(req)))
        return mock

    return func


@pytest.mark.parametrize(
    "api_url",
    [
        "http://u:p@2001:db8::1:18080",
        "http://u:p@::1:18080",
    ],
)
def test_cli_mac_api_url_ipv6(monkeypatch: Any, api_url: str) -> None:
    captured: list[str] = []
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen_factory(captured, b"Cisco Systems"))
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "00:1a:2b:3c:4d:5e")
    monkeypatch.setattr("ethscan.mac.CACHE_FILE", Path("/nonexistent/cache.json"))

    runner = _make_runner()
    result = runner.invoke(
        cli,
        ["mac", "--target", "00:11:22:33:44:55", "--api-url", api_url, "--no-cache"],
    )
    assert result.exit_code == 0, result.output
    assert len(captured) == 1
    assert "u:p@" not in captured[0]
    assert "[2001:db8::1]" in captured[0] or "[::1]" in captured[0]


def test_cli_cert_api_url_ipv6(monkeypatch: Any) -> None:
    captured: list[str] = []
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen_factory(captured, b"[]"))
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", Path("/nonexistent/cache.json"))

    runner = _make_runner()
    result = runner.invoke(
        cli,
        ["cert", "--target", "example.com", "--api-url", "http://u:p@2001:db8::1:18092", "--no-cache"],
    )
    assert result.exit_code == 0, result.output
    assert len(captured) == 1
    assert "u:p@" not in captured[0]
    assert "[2001:db8::1]" in captured[0]


def test_cli_cve_api_url_ipv6(monkeypatch: Any, tmp_path: Any) -> None:
    import json
    from pathlib import Path
    from tests.test_cli import _write_cve_services_file
    services_file = _write_cve_services_file(tmp_path)
    captured: list[str] = []
    body = json.dumps({"vulnerabilities": []}).encode()
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen_factory(captured, body))

    runner = _make_runner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "127.0.0.1", "--services-file", str(services_file),
         "--api-url", "http://u:p@2001:db8::1:18093/base", "--no-cache", "--no-offline-fallback"],
    )
    assert result.exit_code == 0, result.output
    assert len(captured) == 1
    assert "u:p@" not in captured[0]
    assert "[2001:db8::1]" in captured[0]


def test_cli_geo_api_url_ipv6(monkeypatch: Any) -> None:
    captured: list[str] = []
    body = b'{"status": "success", "country": "United States"}'
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen_factory(captured, body))
    monkeypatch.setattr("ethscan.cve.urllib.request.urlopen", _fake_urlopen_factory(captured, body))

    runner = _make_runner()
    result = runner.invoke(
        cli,
        ["geo", "--target", "8.8.8.8", "--api-url", "http://u:p@2001:db8::1:18090", "--no-cache"],
    )
    assert result.exit_code == 0, result.output
    assert len(captured) == 1
    assert "u:p@" not in captured[0]
    assert "[2001:db8::1]" in captured[0]
