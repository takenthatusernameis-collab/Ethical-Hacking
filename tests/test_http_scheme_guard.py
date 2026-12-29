"""Regression tests for HTTP-only target handling in the web commands.

``urllib.request`` understands non-HTTP schemes such as ``file:``. Without a
scheme guard, ``web --target file:///etc/passwd`` reads a local file and
reports its headers, and the fuzz/urlcheck commands build ``file:`` base URLs.
These tests lock in the exit-2 rejection and the acceptance of valid http/https.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from typing import Any

import pytest
from click.testing import CliRunner

from ethscan.cli import cli
from ethscan.fuzz import fuzz_path, run_fuzz
from ethscan.target import TargetSpecError, ensure_http_url
from ethscan.web import fetch_headers, run_web_checks

SECRET = "ETHSCAN_LOCAL_FILE_GUARD_PROBE_9f3a"


@pytest.fixture
def secret_file(tmp_path: Path) -> Path:
    path = tmp_path / "secret.txt"
    path.write_text(SECRET + "\n", encoding="utf-8")
    return path


class _Handler(BaseHTTPRequestHandler):
    def _send(self) -> None:
        body = b"ok\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        self._send()

    def do_HEAD(self) -> None:
        self._send()

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def http_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("command", ["web", "headers", "urlcheck", "fuzz"])
@pytest.mark.parametrize("host", ["", "localhost", "127.0.0.1"])
def test_file_target_is_rejected_before_any_request(
    command: str, host: str, secret_file: Path
) -> None:
    runner = CliRunner()
    target = f"file://{host}{secret_file}"
    result = runner.invoke(cli, [command, "--target", target, "--timeout", "1"])
    assert result.exit_code == 2, result.output
    if host:
        assert "Unsupported URL scheme 'file'" in result.output
    else:
        # A file URL with an empty authority (``file:///path``) has no host to
        # fetch; the host error is just as much a rejection before any I/O.
        assert "Could not parse host from target" in result.output
    assert SECRET not in result.output


@pytest.mark.parametrize("command", ["web", "headers", "urlcheck", "fuzz"])
def test_ftp_target_is_rejected(command: str) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, [command, "--target", "ftp://example.com/file", "--timeout", "1"]
    )
    assert result.exit_code == 2, result.output
    assert "Unsupported URL scheme 'ftp'" in result.output


@pytest.mark.parametrize("command", ["web", "headers", "urlcheck", "fuzz"])
def test_http_target_is_still_accepted(
    http_server: str, command: str, tmp_path: Path
) -> None:
    runner = CliRunner()
    args = [command, "--target", http_server, "--timeout", "5"]
    if command == "urlcheck":
        args += ["--checks", "headers", "--no-fuzz-paths"]
    elif command == "fuzz":
        wordlist = tmp_path / "words.txt"
        wordlist.write_text("/\n/admin\n", encoding="utf-8")
        args += ["--wordlist", str(wordlist)]
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.output
    assert "Unsupported URL scheme" not in result.output


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://example.com:8443/path?q=1",
        "HTTP://EXAMPLE.COM",
        "https://[::1]:443",
    ],
)
def test_ensure_http_url_accepts_http(url: str) -> None:
    parsed = ensure_http_url(url)
    assert parsed.scheme.lower() in ("http", "https")
    assert parsed.netloc


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "file://localhost/tmp/x",
        "file://127.0.0.1/tmp/x",
        "ftp://example.com/x",
        "gopher://example.com/_x",
        "data:text/plain,hi",
        "https://",
        "http://",
        # Non-empty authority but no scheme: netloc parses, scheme is empty.
        "://example.com",
        "://example.com:8080",
    ],
)
def test_ensure_http_url_rejects_non_http_or_empty(url: str) -> None:
    with pytest.raises(TargetSpecError):
        ensure_http_url(url)


@pytest.mark.parametrize("url", [None, 123, b"http://example.com", ["http://x"]])
def test_ensure_http_url_rejects_non_string(url: Any) -> None:
    with pytest.raises(TargetSpecError):
        ensure_http_url(url)


def test_fetch_headers_rejects_file_scheme(tmp_path: Path) -> None:
    with pytest.raises(TargetSpecError):
        fetch_headers(f"file://localhost{tmp_path}/secret.txt")


def test_fuzz_path_rejects_file_scheme() -> None:
    with pytest.raises(TargetSpecError):
        fuzz_path("file://localhost/tmp", "/admin")


def test_run_fuzz_rejects_file_scheme() -> None:
    with pytest.raises(TargetSpecError):
        run_fuzz("file://localhost/tmp", wordlist=["/"], timeout=1)


def test_run_web_checks_rejects_file_scheme(tmp_path: Path) -> None:
    with pytest.raises(TargetSpecError):
        run_web_checks(f"file://localhost{tmp_path}/secret.txt", ["headers"])