"""Tests for the ethscan web security module."""

import contextlib
import json
import socketserver
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from unittest.mock import MagicMock, patch

from ethscan.web import (
    _assess_web_server_version,
    _parse_url,
    check_information_disclosure,
    check_security_headers,
    check_ssl_configuration,
    fetch_headers,
    format_web_report_csv,
    format_web_report_json,
    format_web_report_markdown,
    run_web_checks,
)


class _BadHeaderError(Exception):
    """Test-only header access failure raised by fake HTTPError doubles."""


class _BadCertError(Exception):
    """Test-only cert access failure raised by fake SSock doubles."""


class _GarbledHandler(socketserver.BaseRequestHandler):
    """Answers every request with a malformed HTTP status line."""

    def handle(self) -> None:
        try:
            self.request.recv(4096)
            self.request.sendall(b"NOT-HTTP garbage\r\n\r\n")
        except OSError:
            pass


class _GarbledServer(socketserver.TCPServer):
    allow_reuse_address = True


def _start_garbled_http_server() -> Any:
    """Start a server that answers with a malformed status line.

    Returns the server and its port; the caller closes the server.
    """
    server = _GarbledServer(("127.0.0.1", 0), _GarbledHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


# ---------------------------------------------------------------------------
# _parse_url
# ---------------------------------------------------------------------------


def test_parse_url_https() -> None:
    host, port, secure = _parse_url("https://example.com")
    assert host == "example.com"
    assert port == 443
    assert secure is True


def test_parse_url_http_with_port() -> None:
    host, port, secure = _parse_url("http://example.com:8080")
    assert host == "example.com"
    assert port == 8080
    assert secure is False


def test_parse_url_bare_host() -> None:
    host, port, secure = _parse_url("example.com")
    assert host == "example.com"
    assert port == 443
    assert secure is True


def test_parse_url_http_default_port() -> None:
    host, port, secure = _parse_url("http://example.com")
    assert host == "example.com"
    assert port == 80
    assert secure is False


def test_parse_url_https_with_path() -> None:
    host, port, secure = _parse_url("https://example.com/path/to/page.html")
    assert host == "example.com"
    assert port == 443
    assert secure is True


def test_parse_url_ipv4_address() -> None:
    host, port, secure = _parse_url("http://192.168.1.1:8080")
    assert host == "192.168.1.1"
    assert port == 8080
    assert secure is False


def test_parse_url_strips_whitespace() -> None:
    host, port, secure = _parse_url("  example.com  ")
    assert host == "example.com"
    assert port == 443
    assert secure is True


def test_parse_url_localhost() -> None:
    host, port, secure = _parse_url("localhost")
    assert host == "localhost"
    assert port == 443
    assert secure is True


# ---------------------------------------------------------------------------
# check_security_headers
# ---------------------------------------------------------------------------


def test_check_security_headers_all_missing() -> None:
    result = check_security_headers({})
    assert result["present_count"] == 0
    assert result["missing_count"] == result["total"]
    assert len(cast(list[object], result["present"])) == 0
    assert len(cast(list[object], result["missing"])) == result["total"]


def test_check_security_headers_all_present() -> None:
    from ethscan.web import SECURITY_HEADERS

    headers = {h.lower(): "value" for h in SECURITY_HEADERS}
    result = check_security_headers(headers)
    assert result["present_count"] == result["total"]
    assert result["missing_count"] == 0


def test_check_security_headers_partial_present() -> None:
    headers = {
        "content-security-policy": "default-src 'self'",
        "x-frame-options": "DENY",
    }
    result = check_security_headers(headers)
    assert result["present_count"] == 2
    assert result["missing_count"] == cast(int, result["total"]) - 2
    assert "Content-Security-Policy" in cast(list[str], result["present"])
    assert "X-Frame-Options" in cast(list[str], result["present"])
    assert "X-Content-Type-Options" in cast(list[str], result["missing"])


def test_check_security_headers_case_insensitive() -> None:
    headers = {"content-security-policy": "default-src 'self'"}
    result = check_security_headers(headers)
    assert "Content-Security-Policy" in cast(list[str], result["present"])
    assert result["present_count"] == 1
    assert result["missing_count"] == cast(int, result["total"]) - 1


# ---------------------------------------------------------------------------
# check_information_disclosure
# ---------------------------------------------------------------------------


def test_check_information_disclosure_detects_server() -> None:
    headers = {"server": "Apache/2.4.1", "content-type": "text/html"}
    findings = check_information_disclosure(headers)
    assert len(findings) == 1
    assert findings[0]["header"] == "Server"
    assert findings[0]["value"] == "Apache/2.4.1"


def test_check_information_disclosure_no_findings() -> None:
    headers = {"content-type": "text/html"}
    findings = check_information_disclosure(headers)
    assert findings == []


def test_check_information_disclosure_multiple_headers() -> None:
    headers = {
        "server": "Apache/2.4.1",
        "x-powered-by": "PHP/7.4.0",
        "content-type": "text/html",
    }
    findings = check_information_disclosure(headers)
    assert len(findings) == 2
    assert findings[0]["header"] == "Server"
    assert findings[1]["header"] == "X-Powered-By"
    assert findings[0]["value"] == "Apache/2.4.1"
    assert findings[1]["value"] == "PHP/7.4.0"
    assert findings[0]["description"] == "Reveals server software version."
    assert findings[1]["description"] == "Reveals technology stack."


def test_check_information_disclosure_case_insensitive() -> None:
    headers = {"server": "Apache/2.4.1"}
    findings = check_information_disclosure(headers)
    assert len(findings) == 1
    assert findings[0]["header"] == "Server"
    assert findings[0]["description"] == "Reveals server software version."


# ---------------------------------------------------------------------------
# check_ssl_configuration
# ---------------------------------------------------------------------------


def test_assess_web_server_version_old_apache() -> None:
    findings = _assess_web_server_version("Apache/1.3.42")
    assert any("Web server version: 1.3.42" in f for f in findings)
    assert any("out of support" in f for f in findings)


def test_assess_web_server_version_modern_apache() -> None:
    findings = _assess_web_server_version("Apache/2.4.1")
    assert any("Web server version: 2.4.1" in f for f in findings)
    assert not any("out of support" in f for f in findings)


def test_assess_web_server_version_old_nginx() -> None:
    findings = _assess_web_server_version("nginx/0.9.0")
    assert any("out of support" in f for f in findings)


def test_assess_web_server_version_modern_nginx() -> None:
    findings = _assess_web_server_version("nginx/1.2.0")
    assert not any("out of support" in f for f in findings)


def test_assess_web_server_version_old_lighttpd() -> None:
    findings = _assess_web_server_version("lighttpd/0.9.0")
    assert any("out of support" in f for f in findings)


def test_assess_web_server_version_old_iis() -> None:
    findings = _assess_web_server_version("IIS/5.0")
    assert any("out of support" in f for f in findings)


def test_assess_web_server_version_old_microsoft_iis() -> None:
    findings = _assess_web_server_version("Microsoft-IIS/5.0")
    assert any("out of support" in f for f in findings)


def test_assess_web_server_version_modern_iis() -> None:
    findings = _assess_web_server_version("IIS/10.0")
    assert not any("out of support" in f for f in findings)


def test_assess_web_server_version_unknown_server() -> None:
    assert _assess_web_server_version("Something/1.0") == []


def test_assess_web_server_version_none() -> None:
    assert _assess_web_server_version(None) == []


def test_assess_web_server_version_unparseable() -> None:
    assert _assess_web_server_version("Apache/abc") == []


# ---------------------------------------------------------------------------
# check_ssl_configuration
# ---------------------------------------------------------------------------


def test_check_ssl_configuration_invalid_host() -> None:
    result = check_ssl_configuration("nonexistent.invalid.domain.tld", timeout=2.0)
    assert result["valid"] is False
    assert result["error"] is not None


@patch("ethscan.web.socket.create_connection")
@patch("ethscan.web.ssl.create_default_context")
def test_check_ssl_configuration_success(mock_ssl_context: Any, mock_socket: Any) -> None:
    mock_sock = MagicMock()
    mock_socket.return_value.__enter__.return_value = mock_sock
    mock_ctx = MagicMock()
    mock_ssl_context.return_value = mock_ctx
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.get_verified_chain.return_value = []
    not_after = (datetime.now(timezone.utc) + timedelta(days=730)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    mock_ssock.getpeercert.return_value = {
        "subject": ((("commonName", "example.com"), ("organizationName", "Test")),),
        "issuer": ((("commonName", "Let's Encrypt"), ("organizationUnitName", "Cert")),),
        "notAfter": not_after,
    }

    result = check_ssl_configuration("example.com", timeout=5.0)
    assert result["valid"] is True
    assert result["subject"] == "example.com"
    assert result["issuer"] == "Let's Encrypt"
    assert result["not_after"] == not_after
    assert cast(int, result["days_remaining"]) > 0
    assert result["chain_length"] == 0
    assert result["error"] is None


@patch("ethscan.web.socket.create_connection")
def test_check_ssl_configuration_connection_error(mock_socket: Any) -> None:
    mock_socket.side_effect = OSError("Connection refused")
    result = check_ssl_configuration("example.com", port=443, timeout=5.0)
    assert result["valid"] is False
    assert result["error"] is not None
    assert result["subject"] is None
    assert result["issuer"] is None


@patch("ethscan.web.socket.create_connection")
@patch("ethscan.web.ssl.create_default_context")
def test_check_ssl_configuration_ssl_error(mock_ssl_context: Any, mock_socket: Any) -> None:
    import ssl

    mock_sock = MagicMock()
    mock_socket.return_value.__enter__.return_value = mock_sock
    mock_ctx = MagicMock()
    mock_ssl_context.return_value = mock_ctx
    mock_ctx.wrap_socket.side_effect = ssl.SSLError("SSL handshake failed")

    result = check_ssl_configuration("example.com", timeout=5.0)
    assert result["valid"] is False
    assert result["error"] is not None


@patch("ethscan.web.socket.create_connection")
@patch("ethscan.web.ssl.create_default_context")
def test_check_ssl_configuration_expired_cert(mock_ssl_context: Any, mock_socket: Any) -> None:
    mock_sock = MagicMock()
    mock_socket.return_value.__enter__.return_value = mock_sock
    mock_ctx = MagicMock()
    mock_ssl_context.return_value = mock_ctx
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.get_verified_chain.return_value = []
    mock_ssock.getpeercert.return_value = {
        "subject": ((("commonName", "example.com"), ("organizationName", "Test")),),
        "issuer": ((("commonName", "Let's Encrypt"), ("organizationUnitName", "Cert")),),
        "notAfter": "Jan  1 00:00:00 2020 GMT",
    }

    result = check_ssl_configuration("example.com", timeout=5.0)
    assert result["valid"] is False
    assert cast(int, result["days_remaining"]) < 0
    assert result["not_after"] == "Jan  1 00:00:00 2020 GMT"
    assert result["error"] is None


@patch("ethscan.web.socket.create_connection")
@patch("ethscan.web.ssl.create_default_context")
def test_check_ssl_configuration_expiring_within_one_day_is_valid(
    mock_ssl_context: Any, mock_socket: Any
) -> None:
    mock_sock = MagicMock()
    mock_socket.return_value.__enter__.return_value = mock_sock
    mock_ctx = MagicMock()
    mock_ssl_context.return_value = mock_ctx
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.get_verified_chain.return_value = []
    not_after = (datetime.now(timezone.utc) + timedelta(hours=12)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    mock_ssock.getpeercert.return_value = {"notAfter": not_after}

    result = check_ssl_configuration("example.com", timeout=5.0)
    assert result["days_remaining"] == 0
    assert result["valid"] is True


@patch("ethscan.web.socket.create_connection")
@patch("ethscan.web.ssl.create_default_context")
def test_check_ssl_configuration_not_before_in_future_is_invalid(
    mock_ssl_context: Any, mock_socket: Any
) -> None:
    mock_sock = MagicMock()
    mock_socket.return_value.__enter__.return_value = mock_sock
    mock_ctx = MagicMock()
    mock_ssl_context.return_value = mock_ctx
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.get_verified_chain.return_value = []
    not_before = (datetime.now(timezone.utc) + timedelta(days=2)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    not_after = (datetime.now(timezone.utc) + timedelta(days=3)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    mock_ssock.getpeercert.return_value = {"notBefore": not_before, "notAfter": not_after}

    result = check_ssl_configuration("example.com", timeout=5.0)
    assert cast(int, result["days_remaining"]) >= 0
    assert result["valid"] is False


@patch("ethscan.web.socket.create_connection")
@patch("ethscan.web.ssl.create_default_context")
def test_check_ssl_configuration_not_before_unparseable_is_invalid(
    mock_ssl_context: Any, mock_socket: Any
) -> None:
    mock_sock = MagicMock()
    mock_socket.return_value.__enter__.return_value = mock_sock
    mock_ctx = MagicMock()
    mock_ssl_context.return_value = mock_ctx
    mock_ssock = MagicMock()
    mock_ctx.wrap_socket.return_value.__enter__.return_value = mock_ssock
    mock_ssock.get_verified_chain.return_value = []
    not_after = (datetime.now(timezone.utc) + timedelta(days=3)).strftime(
        "%b %d %H:%M:%S %Y GMT"
    )
    mock_ssock.getpeercert.return_value = {
        "notBefore": "not-a-date",
        "notAfter": not_after,
    }

    result = check_ssl_configuration("example.com", timeout=5.0)
    assert result["valid"] is False


# ---------------------------------------------------------------------------
# fetch_headers
# ---------------------------------------------------------------------------


def test_fetch_headers_offline() -> None:
    headers = fetch_headers("http://nonexistent.invalid.domain.tld", timeout=1.0)
    assert headers == {}


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_brackets_unbracketed_ipv6(mock_urlopen: Any) -> None:
    """An unbracketed IPv6 target is bracketed before the request is built."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "text/html"}
    mock_urlopen.return_value.__enter__.return_value = mock_response

    headers = fetch_headers("http://2001:db8::1:8080/path", timeout=5.0)

    request = mock_urlopen.call_args.args[0]
    assert request.full_url == "http://[2001:db8::1]:8080/path"
    assert headers["content-type"] == "text/html"


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_brackets_unbracketed_ipv6_with_userinfo(
    mock_urlopen: Any,
) -> None:
    """Userinfo is dropped and the IPv6 literal bracketed in one step."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "text/html"}
    mock_urlopen.return_value.__enter__.return_value = mock_response

    fetch_headers("http://user:pass@2001:db8::1:8080/path", timeout=5.0)

    request = mock_urlopen.call_args.args[0]
    assert request.full_url == "http://[2001:db8::1]:8080/path"


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_keeps_already_bracketed_ipv6(mock_urlopen: Any) -> None:
    """An already bracketed IPv6 target is not bracketed twice."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "text/html"}
    mock_urlopen.return_value.__enter__.return_value = mock_response

    fetch_headers("http://user:pass@[2001:db8::1]:8080/path", timeout=5.0)

    request = mock_urlopen.call_args.args[0]
    assert request.full_url == "http://[2001:db8::1]:8080/path"


@patch("ethscan.web.urllib.request.urlopen")
def test_run_web_checks_brackets_unbracketed_ipv6_with_userinfo(
    mock_urlopen: Any,
) -> None:
    """The command path uses the bracketed URL, not the raw target."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"X-Test": "ok"}
    mock_urlopen.return_value.__enter__.return_value = mock_response

    results = run_web_checks(
        "http://user:pass@2001:db8::1:8080/path", ["headers"], timeout=5.0
    )

    assert results["host"] == "2001:db8::1"
    assert results["port"] == 8080
    assert mock_urlopen.call_args.args[0].full_url == "http://[2001:db8::1]:8080/path"
    assert results["headers"]["x-test"] == "ok"  # type: ignore[index]


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_success(mock_urlopen: Any) -> None:
    mock_response = MagicMock()
    mock_response.headers = {
        "Content-Type": "text/html",
        "X-Frame-Options": "DENY",
        "Server": "Apache/2.4.1",
    }
    mock_urlopen.return_value.__enter__.return_value = mock_response

    headers = fetch_headers("https://example.com")
    assert "content-type" in headers
    assert headers["content-type"] == "text/html"
    assert headers["x-frame-options"] == "DENY"
    assert headers["server"] == "Apache/2.4.1"


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_http_error(mock_urlopen: Any) -> None:
    import urllib.error

    mock_headers = {"Content-Type": "text/html"}
    error = urllib.error.HTTPError(
        url="https://example.com",
        code=404,
        msg="Not Found",
        hdrs=cast(Any, mock_headers),
        fp=None,
    )
    mock_urlopen.side_effect = error

    headers = fetch_headers("https://example.com")
    assert "content-type" in headers
    assert headers["content-type"] == "text/html"


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_connection_error(mock_urlopen: Any) -> None:
    import urllib.error

    mock_urlopen.side_effect = urllib.error.URLError("Connection refused")
    headers = fetch_headers("https://example.com", timeout=5.0)
    assert headers == {}


def test_fetch_headers_malformed_status_line() -> None:
    # A server that answers with a malformed status line makes http.client
    # raise a BadStatusLine, which is an HTTPException and not an OSError.
    server, port = _start_garbled_http_server()
    try:
        headers = fetch_headers(f"http://127.0.0.1:{port}/", timeout=5.0)
    finally:
        server.shutdown()
        server.server_close()
    assert headers == {}


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_reports_a_transport_failure(mock_urlopen: Any) -> None:
    # A transport failure of a type the guard does not name is reported
    # instead of taken as a crash.
    mock_urlopen.side_effect = RuntimeError("hostile transport")

    headers = fetch_headers("https://example.com")

    assert headers == {}
    error = headers.error
    assert error is not None and "hostile transport" in error


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_records_status_on_success(mock_urlopen: Any) -> None:
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {
        "Content-Type": "text/html",
        "Server": "Apache/2.4.1",
    }
    mock_urlopen.return_value.__enter__.return_value = mock_response

    headers = fetch_headers("https://example.com")
    assert headers.status == 200
    assert headers.error is None
    assert headers["server"] == "Apache/2.4.1"


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_records_status_on_http_error(mock_urlopen: Any) -> None:
    import urllib.error

    error = urllib.error.HTTPError(
        url="https://example.com",
        code=500,
        msg="Server Error",
        hdrs=cast(Any, {"Content-Type": "text/html", "Server": "Apache/2.4.1"}),
        fp=None,
    )
    mock_urlopen.side_effect = error

    headers = fetch_headers("https://example.com")
    # Headers of the error response are returned, the status is recorded, and
    # no transport error is reported: a 5xx with headers is not a fetch failure.
    assert headers.status == 500
    assert headers.error is None
    assert headers["content-type"] == "text/html"
    assert headers["server"] == "Apache/2.4.1"


@patch("ethscan.web.urllib.request.urlopen")
def test_fetch_headers_status_none_on_transport_failure(mock_urlopen: Any) -> None:
    mock_urlopen.side_effect = RuntimeError("hostile transport")

    headers = fetch_headers("https://example.com")

    assert headers.status is None
    assert headers.error is not None and "hostile transport" in headers.error


@patch("ethscan.web.urllib.request.urlopen")
def test_run_web_checks_reports_a_transport_failure(mock_urlopen: Any) -> None:
    mock_urlopen.side_effect = RuntimeError("hostile transport")

    results = run_web_checks("https://example.com", ["headers", "info_disclosure"], timeout=1.0)

    assert "hostile transport" in cast(str, results.get("error") or "")
    assert results["headers"] == {}
    assert cast(int, cast(dict[str, object], results["security_headers"])["missing_count"]) > 0


@patch("ethscan.web.urllib.request.urlopen")
def test_run_web_checks_records_http_error_status(mock_urlopen: Any) -> None:
    import urllib.error

    error = urllib.error.HTTPError(
        url="https://example.com",
        code=403,
        msg="Forbidden",
        hdrs=cast(Any, {"Server": "Apache/2.4.1", "Content-Type": "text/html"}),
        fp=None,
    )
    mock_urlopen.side_effect = error

    results = run_web_checks("https://example.com", ["headers"], timeout=1.0)

    # A 4xx response carries headers and a status: it must be distinguishable
    # from a transport failure (status None, error set).
    assert results["status"] == 403
    assert results["error"] is None
    assert results["headers"] == {"server": "Apache/2.4.1", "content-type": "text/html"}


@patch("ethscan.web.urllib.request.urlopen")
def test_run_web_checks_records_5xx_status(mock_urlopen: Any) -> None:
    import urllib.error

    error = urllib.error.HTTPError(
        url="https://example.com",
        code=500,
        msg="Server Error",
        hdrs=cast(Any, {}),
        fp=None,
    )
    mock_urlopen.side_effect = error

    results = run_web_checks("https://example.com", ["headers"], timeout=1.0)

    assert results["status"] == 500
    assert results["error"] is None
    assert results["headers"] == {}


@patch("ethscan.web.urllib.request.urlopen")
def test_run_web_checks_status_none_on_transport_failure(mock_urlopen: Any) -> None:
    mock_urlopen.side_effect = RuntimeError("hostile transport")

    results = run_web_checks("https://example.com", ["headers"], timeout=1.0)

    assert results["error"] is not None and "hostile transport" in cast(str, results["error"])
    assert results["headers"] == {}
    assert "status" not in results


def test_run_web_checks_malformed_status_line() -> None:
    # The same hostile answer must not crash the whole check run.
    server, port = _start_garbled_http_server()
    try:
        results = run_web_checks(f"http://127.0.0.1:{port}/", ["headers", "info_disclosure"], timeout=5.0)
    finally:
        server.shutdown()
        server.server_close()
    assert results["headers"] == {}
    assert cast(int, cast(dict[str, object], results["security_headers"])["total"]) > 0


# ---------------------------------------------------------------------------
# run_web_checks
# ---------------------------------------------------------------------------


def test_run_web_checks_offline_target() -> None:
    results = run_web_checks(
        "http://nonexistent.invalid.domain.tld", ["headers", "info_disclosure"], timeout=2.0
    )
    assert cast(str, results["target"]).startswith("http://")
    assert results["secure"] is False
    assert "headers" in results
    assert "security_headers" in results
    assert "information_disclosure" in results


@patch("ethscan.web.fetch_headers")
def test_run_web_checks_https(mock_fetch_headers: Any) -> None:
    mock_fetch_headers.return_value = {
        "content-security-policy": "default-src 'self'",
        "x-frame-options": "DENY",
    }
    results = run_web_checks("https://example.com", ["headers", "info_disclosure"], timeout=1.0)
    assert results["secure"] is True
    assert results["port"] == 443
    assert results["host"] == "example.com"
    assert results["target"] == "https://example.com"
    assert cast(dict[str, object], results["security_headers"])["present_count"] == 2
    assert len(cast(list[object], results["information_disclosure"])) == 0


@patch("ethscan.web.check_ssl_configuration")
def test_run_web_checks_ssl_check(mock_check_ssl: Any) -> None:
    mock_check_ssl.return_value = {
        "valid": True,
        "error": None,
        "subject": "example.com",
        "issuer": "Let's Encrypt",
        "not_after": "Jan  1 00:00:00 2027 GMT",
        "days_remaining": 100,
        "chain_length": 0,
    }
    results = run_web_checks("https://example.com", ["ssl"], timeout=1.0)
    assert "ssl" in results
    assert cast(dict[str, object], results["ssl"])["valid"] is True
    ssl_res = cast(dict[str, object], results["ssl"])
    assert ssl_res["subject"] == "example.com"
    assert ssl_res["issuer"] == "Let's Encrypt"


@patch("ethscan.web.fetch_headers")
def test_run_web_checks_url_target(mock_fetch_headers: Any) -> None:
    mock_fetch_headers.return_value = {"content-type": "text/html"}
    results = run_web_checks("http://example.com:8080", ["headers"], timeout=1.0)
    assert results["target"] == "http://example.com:8080"
    assert results["host"] == "example.com"
    assert results["port"] == 8080
    assert results["secure"] is False
    mock_fetch_headers.assert_called_once()


@patch("ethscan.web.fetch_headers")
def test_run_web_checks_strips_whitespace_from_schemed_url(mock_fetch_headers: Any) -> None:
    """A whitespace-wrapped schemed target reaches fetch_headers stripped.

    _parse_url strips internally, but the URL handed to the transport must not
    carry surrounding whitespace into the netloc (regression for the unstripped
    ``url = target`` branch). Valid targets without whitespace are byte-identical.
    """
    mock_fetch_headers.return_value = {"content-type": "text/html"}
    results = run_web_checks(" https://example.com ", ["headers"], timeout=1.0)
    assert results["target"] == " https://example.com "
    assert results["host"] == "example.com"
    assert results["port"] == 443
    assert results["secure"] is True
    mock_fetch_headers.assert_called_once_with("https://example.com", timeout=1.0)


@patch("ethscan.web.fetch_headers")
def test_run_web_checks_old_server_version_finding(mock_fetch_headers: Any) -> None:
    mock_fetch_headers.return_value = {
        "server": "Apache/1.3.42",
        "content-security-policy": "default-src 'self'",
    }
    results = run_web_checks("http://example.com", ["headers", "info_disclosure"], timeout=1.0)
    assert results["secure"] is False
    findings = cast(list[str], results["findings"])
    assert any("Old web server version detected" in f for f in findings)
    assert any("Web server version: 1.3.42" in f for f in findings)


def test_run_web_checks_empty_checks() -> None:
    results = run_web_checks("https://example.com", [], timeout=1.0)
    assert "headers" not in results
    assert "security_headers" not in results
    assert "information_disclosure" not in results
    assert "ssl" not in results
    assert results["target"] == "https://example.com"
    assert results["secure"] is True


# ---------------------------------------------------------------------------
# JSON formatter
# ---------------------------------------------------------------------------


def test_format_web_report_json() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["Content-Security-Policy"],
            "missing": ["X-Frame-Options"],
            "total": 7,
            "present_count": 1,
            "missing_count": 6,
        },
    }
    output = format_web_report_json(data)
    assert "example.com" in output
    assert "security_headers" in output


def test_format_web_report_json_full() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {"content-type": "text/html"},
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": ["Content-Security-Policy"],
            "total": 7,
            "present_count": 1,
            "missing_count": 6,
        },
        "information_disclosure": [],
        "ssl": {"valid": True, "error": None},
    }
    output = format_web_report_json(data)
    parsed = json.loads(output)
    assert parsed["target"] == "https://example.com"
    assert parsed["host"] == "example.com"
    assert parsed["secure"] is True
    assert parsed["security_headers"]["total"] == 7
    assert parsed["information_disclosure"] == []
    assert parsed["ssl"]["valid"] is True


def test_format_web_report_json_empty() -> None:
    data: dict[str, object] = {}
    output = format_web_report_json(data)
    parsed = json.loads(output)
    assert parsed == {}


def test_format_web_report_json_includes_status() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "status": 500,
    }
    parsed = json.loads(format_web_report_json(data))
    assert parsed["status"] == 500


def test_format_web_report_json_status_none_when_transport_failure() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "error": "header fetch failed: hostile transport",
    }
    parsed = json.loads(format_web_report_json(data))
    assert parsed.get("status") is None


# ---------------------------------------------------------------------------
# Markdown formatter
# ---------------------------------------------------------------------------


def test_format_web_report_markdown() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["Content-Security-Policy"],
            "missing": ["X-Frame-Options"],
            "total": 7,
            "present_count": 1,
            "missing_count": 6,
        },
        "information_disclosure": [],
        "ssl": {
            "valid": True,
            "subject": "example.com",
            "issuer": "Let's Encrypt",
            "not_after": "Jan  1 00:00:00 2027 GMT",
            "days_remaining": 100,
        },
    }
    output = format_web_report_markdown(data)
    assert "# ethscan Web Security Report" in output
    assert "example.com" in output
    assert "## Security Headers" in output
    assert "## Information Disclosure" in output
    assert "## SSL/TLS" in output


def test_format_web_report_markdown_no_security_headers() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": [],
        "ssl": {"valid": False, "error": "Connection failed"},
    }
    output = format_web_report_markdown(data)
    assert "## Security Headers" not in output
    assert "## Information Disclosure" in output
    assert "## SSL/TLS" in output


def test_format_web_report_markdown_includes_status() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "status": 403,
    }
    output = format_web_report_markdown(data)
    assert "- **Status:** 403" in output


def test_format_web_report_markdown_omits_status_when_none() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "error": "header fetch failed: hostile transport",
    }
    output = format_web_report_markdown(data)
    assert "Status" not in output


def test_format_web_report_markdown_no_information_disclosure() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": [],
            "missing": [],
            "total": 7,
            "present_count": 0,
            "missing_count": 7,
        },
        "ssl": {"valid": False, "error": "Connection failed"},
    }
    output = format_web_report_markdown(data)
    assert "## Security Headers" in output
    assert "## Information Disclosure" not in output
    assert "## SSL/TLS" in output


def test_format_web_report_markdown_no_ssl() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": [],
            "missing": [],
            "total": 7,
            "present_count": 0,
            "missing_count": 7,
        },
        "information_disclosure": [],
    }
    output = format_web_report_markdown(data)
    assert "## Security Headers" in output
    assert "## SSL/TLS" not in output


def test_format_web_report_markdown_with_pipe_in_header() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": [
            {"header": "Server", "value": "Apache|extra", "description": "Server|info"},
        ],
    }
    output = format_web_report_markdown(data)
    assert "## Information Disclosure" in output
    assert "Apache|extra" in output
    assert "| Server |" in output


def test_format_web_report_markdown_with_findings() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "findings": ["Out-of-support web server version detected."],
    }
    output = format_web_report_markdown(data)
    assert "## Findings" in output
    assert "Out-of-support web server version detected." in output


def test_format_web_report_markdown_no_findings() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
    }
    output = format_web_report_markdown(data)
    assert "## Findings" not in output


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_web_report_csv_basic() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": ["Content-Security-Policy"],
        },
        "information_disclosure": [
            {"header": "Server", "value": "Apache", "description": "Server header exposed"},
        ],
        "ssl": {
            "valid": True,
            "error": None,
            "subject": "CN=example.com",
            "issuer": "Let's Encrypt",
            "not_after": "2024-12-31",
            "days_remaining": 100,
            "chain_length": 2,
        },
    }
    output = format_web_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target,https://example.com" in lines
    assert "https,true" in lines
    assert "security_header,status" in lines
    assert "X-Frame-Options,present" in lines
    assert "Content-Security-Policy,missing" in lines
    assert "disclosure_header,value,description" in lines
    assert "Server,Apache,Server header exposed" in lines
    assert "ssl_field,value" in lines
    assert "subject,CN=example.com" in lines


def test_format_web_report_csv_includes_status() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "status": 403,
    }
    lines = format_web_report_csv(data).splitlines()
    assert lines[0] == "field,value"
    assert "status,403" in lines


def test_format_web_report_csv_omits_status_when_none() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "error": "header fetch failed: hostile transport",
    }
    lines = format_web_report_csv(data).splitlines()
    assert not any(line.startswith("status,") for line in lines)


def test_format_web_report_csv_empty() -> None:
    data = {"target": "https://example.com", "host": "example.com", "port": 443, "secure": False}
    output = format_web_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target,https://example.com" in lines
    assert "https,false" in lines


def test_format_web_report_csv_missing_fields() -> None:
    data = {"target": "https://example.com", "host": "example.com", "port": 443, "secure": True}
    output = format_web_report_csv(data)
    assert "security_header,status" not in output
    assert "disclosure_header,value,description" not in output


def test_format_web_report_csv_escaping() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": [
            {"header": "X-Powered-By", "value": "ASP.NET, Version=4.0", "description": "Framework, version"},
        ],
    }
    output = format_web_report_csv(data)
    assert '"ASP.NET, Version=4.0"' in output
    assert '"Framework, version"' in output


def test_format_web_report_csv_ssl_fields() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "ssl": {
            "valid": True,
            "subject": "CN=example.com",
            "issuer": "Let's Encrypt",
            "not_after": "2024-12-31",
            "days_remaining": 150,
        },
    }
    output = format_web_report_csv(data)
    assert "ssl_field,value" in output
    assert "subject,CN=example.com" in output
    assert "days_remaining,150" in output
    assert "valid,true" in output
    assert "issuer,Let's Encrypt" in output


def test_format_web_report_csv_with_findings() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "findings": ["Web server version: 1.3.3", "Old web server version detected (version 1.3.3; out of support, may lack security updates)"],
    }
    output = format_web_report_csv(data)
    lines = output.splitlines()
    assert "finding" in lines
    assert "Web server version: 1.3.3" in lines
    assert any("Old web server version detected" in line for line in lines)


def test_format_web_report_csv_no_findings() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
    }
    output = format_web_report_csv(data)
    assert "finding" not in output


def test_format_web_report_csv_no_security_headers() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": [],
    }
    output = format_web_report_csv(data)
    assert "security_header,status" not in output
    assert "target,https://example.com" in output
    assert "https,true" in output


def test_format_web_report_csv_ssl_error() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "ssl": {
            "valid": False,
            "error": "Connection failed",
        },
    }
    output = format_web_report_csv(data)
    assert "ssl_field,value" in output
    assert "error,Connection failed" in output
    assert "valid,false" in output


def test_fetch_headers_http_error_with_bad_headers() -> None:
    """Test fetch_headers handles HTTPError when headers access fails."""
    import urllib.error

    class BadErr(urllib.error.HTTPError):
        def __init__(self) -> None:
            with contextlib.suppress(Exception):
                super().__init__('http://x', 500, 'err', cast(Any, None), None)

        @property  # type: ignore[misc]
        def headers(self) -> Any:  # type: ignore[override]
            raise _BadHeaderError('bad')

    with patch('urllib.request.urlopen', side_effect=BadErr()):
        result = fetch_headers('http://x')
        assert result == {}


def test_check_ssl_cert_bytes_decode_success() -> None:
    """Test SSL cert parsing when binary cert decodes successfully."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return b'goodbytes'
            return None

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    decoded = {
        'subject': ((('commonName', 'decoded.com'),),),
        'issuer': ((('commonName', 'ca'),),),
        'notAfter': 'Dec 31 23:59:59 2099 GMT',
    }
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx), \
         patch('ssl.DER_cert_to_PEM_cert', return_value='PEM'), \
         patch('ssl._ssl._test_decode_cert', return_value=decoded), \
         patch('tempfile.NamedTemporaryFile') as mtmp, \
         patch('os.unlink'):
        mtmp.return_value.__enter__.return_value.write = lambda s: None
        mtmp.return_value.__enter__.return_value.name = '/tmp/fake.pem'
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_bytes_decode_fallback() -> None:
    """Test SSL cert bytes decode fails then falls back to non-binary."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return b'goodbytes'
            return {
                'subject': ((('commonName', 'fallback.com'),),),
                'issuer': ((('commonName', 'ca'),),),
                'notAfter': 'Dec 31 23:59:59 2099 GMT',
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx), \
         patch('ssl.DER_cert_to_PEM_cert', return_value='PEM'), \
         patch('ssl._ssl._test_decode_cert', side_effect=Exception('decode fail')):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_bytes_decode_bytes_fails_then_fallback() -> None:
    """Test bytes path where DER decode raises, fallback to non-binary."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return b'badbytes'
            return {
                'subject': ((('commonName', 'fb.com'),),),
                'issuer': ((('commonName', 'ca'),),),
                'notAfter': 'Dec 31 23:59:59 2099 GMT',
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx), \
         patch('ssl.DER_cert_to_PEM_cert', side_effect=Exception('bad')):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_bin_not_bytes_goes_to_else() -> None:
    """Test when cert_bin is not bytes/dict, goes to else branch."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return 'notbytes'
            return {
                'subject': ((('commonName', 'x.com'),),),
                'issuer': ((('commonName', 'ca'),),),
                'notAfter': 'Dec 31 23:59:59 2099 GMT',
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_bin_raises_fallback() -> None:
    """Test getpeercert(True) raises, fallback to non-binary."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                raise _BadCertError('boom')
            return {
                'subject': ((('commonName', 'ok.com'),),),
                'issuer': ((('commonName', 'ca'),),),
                'notAfter': 'Dec 31 23:59:59 2099 GMT',
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_bin_is_dict() -> None:
    """Test when getpeercert(True) returns dict directly."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return {
                    'subject': ((('commonName', 'dict.com'),),),
                    'issuer': ((('commonName', 'ca'),),),
                    'notAfter': 'Dec 31 23:59:59 2099 GMT',
                }
            return None

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_bin_unexpected_type_fallback() -> None:
    """Test unexpected cert_bin type falls back."""
    from unittest.mock import MagicMock, patch

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return 123
            return {
                'subject': ((('commonName', 'x.com'),),),
                'issuer': ((('commonName', 'ca'),),),
                'notAfter': 'Dec 31 23:59:59 2099 GMT',
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_unlink_raises() -> None:
    """Test os.unlink raising is swallowed after cert decode."""

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return b'goodbytes'
            return None

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    decoded = {
        'subject': ((('commonName', 'decoded.com'),),),
        'issuer': ((('commonName', 'ca'),),),
        'notAfter': 'Dec 31 23:59:59 2099 GMT',
    }
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx), \
         patch('ssl.DER_cert_to_PEM_cert', return_value='PEM'), \
         patch('ssl._ssl._test_decode_cert', return_value=decoded), \
         patch('tempfile.NamedTemporaryFile') as mtmp, \
         patch('os.unlink', side_effect=OSError('unlink fail')):
        mtmp.return_value.__enter__.return_value.write = lambda s: None
        mtmp.return_value.__enter__.return_value.name = '/tmp/fake.pem'
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'Dec 31 23:59:59 2099 GMT'


def test_check_ssl_cert_both_peercert_calls_raise() -> None:
    """Test getpeercert(True) and getpeercert() both raise -> cert None."""

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            raise RuntimeError('peercert boom')

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['subject'] is None
        assert result['issuer'] is None
        assert result['not_after'] is None
        assert result['valid'] is False


def test_check_ssl_cert_invalid_date_format() -> None:
    """Test notAfter with unparseable date sets valid False."""

    class FakeSSock:
        def getpeercert(self, binary_form: Any=False) -> Any:
            if binary_form:
                return b'goodbytes'
            return {
                'subject': ((('commonName', 'x.com'),),),
                'issuer': ((('commonName', 'ca'),),),
                'notAfter': 'not-a-date',
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx), \
         patch('ssl.DER_cert_to_PEM_cert', return_value='PEM'), \
         patch('ssl._ssl._test_decode_cert', side_effect=Exception('decode fail')):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] == 'not-a-date'
        assert result['valid'] is False


def test_check_ssl_cert_missing_not_after() -> None:
    """Cert with no notAfter leaves validity fields unset."""

    class FakeSSock:
        def getpeercert(self, binary_form: bool = False) -> Any:
            if binary_form:
                return b'goodbytes'
            return {
                'subject': ((('commonName', 'x.com'),),),
                'issuer': ((('commonName', 'ca'),),),
            }

        def get_verified_chain(self) -> Any:
            return []

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *a: Any) -> Any:
            return None

    class FakeConn:
        def __enter__(self) -> Any:
            return MagicMock()

        def __exit__(self, *a: Any) -> Any:
            return None

    ctx = MagicMock()
    ctx.wrap_socket.return_value = FakeSSock()
    with patch('socket.create_connection', return_value=FakeConn()), \
         patch('ssl.create_default_context', return_value=ctx):
        result = check_ssl_configuration('x.com', 443, 5.0)
        assert result['not_after'] is None
        assert result['days_remaining'] is None
        assert result['valid'] is False
        assert result['error'] is None


def test_run_web_checks_ssl_on_http() -> None:
    """Test ssl check on a non-HTTPS target returns error branch."""
    results = run_web_checks('http://example.com', ['ssl'], timeout=1.0)
    assert 'ssl' in results
    ssl_res = cast(dict[str, object], results['ssl'])
    assert ssl_res['valid'] is False
    assert ssl_res['error'] == 'Target is not HTTPS'


def test_format_web_report_markdown_with_notes() -> None:
    """Test notes section renders in markdown report."""
    data = {
        'target': 'https://example.com',
        'host': 'example.com',
        'port': 443,
        'secure': True,
        'notes': 'Some extra context',
    }
    output = format_web_report_markdown(data)
    assert '## Notes' in output
    assert 'Some extra context' in output


def test_format_web_report_markdown_non_dict_input() -> None:
    """Non-dict input is normalized to empty dict (line 388)."""
    output = format_web_report_markdown("not a dict")  # type: ignore[arg-type]
    assert "# ethscan Web Security Report" in output
    assert "- **Target:** " in output


def test_format_web_report_markdown_information_disclosure_non_dict_finding() -> None:
    """Non-dict finding in information_disclosure is skipped (line 421)."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": [
            {"header": "Server", "value": "Apache", "description": "Server header"},
            "not a dict",
            123,
            None,
        ],
    }
    output = format_web_report_markdown(data)
    assert "## Information Disclosure" in output
    assert "Apache" in output
    assert "not a dict" not in output


def test_format_web_report_markdown_with_error() -> None:
    """Test top-level error renders in markdown report."""
    data = {
        'target': 'https://example.com',
        'host': 'example.com',
        'port': 443,
        'secure': True,
        'error': 'Connection refused',
    }
    output = format_web_report_markdown(data)
    assert '**Error:** Connection refused' in output


def test_format_web_report_markdown_ssl_partial_fields() -> None:
    """Test SSL section with various field combinations (lines 443, 445, 447, 449)."""
    # Only subject present
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "ssl": {"valid": True, "subject": "CN=example.com"},
    }
    output = format_web_report_markdown(data)
    assert "## SSL/TLS" in output
    assert "**Valid:** Yes" in output
    assert "**Subject:** CN=example.com" in output
    assert "**Issuer:**" not in output
    assert "**Expires:**" not in output
    assert "**Days Remaining:**" not in output

    # Only issuer present
    data["ssl"] = {"valid": True, "issuer": "Let's Encrypt"}
    output = format_web_report_markdown(data)
    assert "**Subject:**" not in output
    assert "**Issuer:** Let's Encrypt" in output

    # Only not_after present
    data["ssl"] = {"valid": True, "not_after": "Jan  1 00:00:00 2027 GMT"}
    output = format_web_report_markdown(data)
    assert "**Expires:** Jan  1 00:00:00 2027 GMT" in output

    # days_remaining = 0 (falsy but not None)
    data["ssl"] = {"valid": False, "days_remaining": 0}
    output = format_web_report_markdown(data)
    assert "**Days Remaining:** 0" in output

    # days_remaining = None (not rendered)
    data["ssl"] = {"valid": False, "days_remaining": None}
    output = format_web_report_markdown(data)
    assert "**Days Remaining:**" not in output


def test_parse_url_rejects_empty_target() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    for bad in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _parse_url(bad)


def test_parse_url_rejects_non_str() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _parse_url(cast(Any, 123))


def test_parse_url_explicit_port_zero() -> None:
    """Explicit port 0 must be preserved, not replaced by default port (regression for GH-XXX)."""
    # HTTPS with explicit port 0
    host, port, secure = _parse_url("https://example.com:0")
    assert host == "example.com"
    assert port == 0
    assert secure is True

    # HTTP with explicit port 0
    host, port, secure = _parse_url("http://example.com:0")
    assert host == "example.com"
    assert port == 0
    assert secure is False


# ---------------------------------------------------------------------------
# CSV formatter additional coverage
# ---------------------------------------------------------------------------


def test_format_web_report_csv_non_dict_input() -> None:
    """Non-dict input is normalized to empty dict (line 464)."""
    output = format_web_report_csv("not a dict")  # type: ignore[arg-type]
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target," in lines[1]


def test_format_web_report_csv_security_headers_non_list() -> None:
    """security_headers.present/missing not list/tuple are skipped (lines 479, 483)."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": "not a list",
            "missing": 123,
        },
    }
    output = format_web_report_csv(data)
    # Header row is written but no data rows
    assert "security_header,status" in output
    lines = output.splitlines()
    header_idx = lines.index("security_header,status")
    # Should be the last line (no data rows written after header)
    assert header_idx == len(lines) - 1


def test_format_web_report_csv_information_disclosure_non_list() -> None:
    """information_disclosure not a list is skipped (line 488)."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": "not a list",
    }
    output = format_web_report_csv(data)
    assert "disclosure_header,value,description" not in output


def test_format_web_report_csv_information_disclosure_non_dict_finding() -> None:
    """Non-dict finding in information_disclosure is skipped (line 493)."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "information_disclosure": [
            {"header": "Server", "value": "Apache", "description": "Server header"},
            "not a dict",
            123,
            None,
        ],
    }
    output = format_web_report_csv(data)
    # Should have the valid finding but skip invalid ones
    assert "Server,Apache,Server header" in output
    assert "not a dict" not in output
    assert "123" not in output
