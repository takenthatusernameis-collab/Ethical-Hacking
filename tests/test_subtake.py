"""Tests for the ethscan subtake module."""

import socket
import socketserver
import threading
from typing import Any, cast

import pytest

from ethscan.subtake import (
    DEFAULT_SUBDOMAINS,
    TAKEOVER_SIGNATURES,
    _normalize_domain,
    check_http_fingerprint,
    check_takeover_signature,
    format_subtake_report_csv,
    format_subtake_report_json,
    format_subtake_report_markdown,
    resolve_cname,
    run_subtake,
)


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


def test_check_http_fingerprint_malformed_status_line() -> None:
    # A server that answers with a malformed status line makes http.client
    # raise a BadStatusLine, which is an HTTPException and not an OSError.
    server, port = _start_garbled_http_server()
    try:
        body = check_http_fingerprint(f"127.0.0.1:{port}", timeout=5.0)
    finally:
        server.shutdown()
        server.server_close()
    assert body is None


def test_normalize_domain_bare() -> None:
    assert _normalize_domain("example.com") == "example.com"


def test_normalize_domain_uppercase() -> None:
    assert _normalize_domain("Example.COM") == "example.com"


def test_normalize_domain_https_url() -> None:
    assert _normalize_domain("https://example.com/path") == "example.com"


def test_normalize_domain_http_url_with_port() -> None:
    assert _normalize_domain("http://example.com:8080") == "example.com"


def test_normalize_domain_ipv6_url_strips_brackets_and_port() -> None:
    assert _normalize_domain("https://[2001:db8::1]:8080/path") == "2001:db8::1"


def test_normalize_domain_strips_whitespace() -> None:
    assert _normalize_domain("  example.com  ") == "example.com"


def test_default_subdomains_not_empty() -> None:
    assert len(DEFAULT_SUBDOMAINS) > 0
    assert "www" in DEFAULT_SUBDOMAINS
    assert "mail" in DEFAULT_SUBDOMAINS
    assert "api" in DEFAULT_SUBDOMAINS
    assert "admin" in DEFAULT_SUBDOMAINS


def test_takeover_signatures_not_empty() -> None:
    assert len(TAKEOVER_SIGNATURES) > 0
    # Check some key services are present
    services = {sig["service"] for sig in TAKEOVER_SIGNATURES}
    assert "AWS S3" in services
    assert "GitHub Pages" in services
    assert "Heroku" in services
    assert "Azure" in services
    assert "Shopify" in services


def test_check_takeover_signature_s3() -> None:
    result = check_takeover_signature("mybucket.s3.amazonaws.com")
    assert result is not None
    assert result["service"] == "AWS S3"
    assert result["fingerprint"] == "NoSuchBucket"


def test_check_takeover_signature_github_pages() -> None:
    result = check_takeover_signature("username.github.io")
    assert result is not None
    assert result["service"] == "GitHub Pages"
    assert result["fingerprint"] == "There isn't a GitHub Pages site here"


def test_check_takeover_signature_heroku() -> None:
    result = check_takeover_signature("myapp.herokuapp.com")
    assert result is not None
    assert result["service"] == "Heroku"
    assert result["fingerprint"] == "No such app"


def test_check_takeover_signature_azure() -> None:
    result = check_takeover_signature("myapp.azurewebsites.net")
    assert result is not None
    assert result["service"] == "Azure"
    assert result["fingerprint"] == "404 Web Site not found"


def test_check_takeover_signature_shopify() -> None:
    result = check_takeover_signature("myshop.myshopify.com")
    assert result is not None
    assert result["service"] == "Shopify"
    assert result["fingerprint"] == "Sorry, this shop is currently unavailable"


def test_check_takeover_signature_unknown() -> None:
    result = check_takeover_signature("unknown.example.com")
    assert result is None


def test_check_takeover_signature_case_insensitive() -> None:
    result = check_takeover_signature("MYBUCKET.S3.AMAZONAWS.COM")
    assert result is not None
    assert result["service"] == "AWS S3"


def test_run_subtake_offline_target() -> None:
    results = run_subtake(
        "nonexistent.invalid.domain.tld",
        subdomains=["www", "mail"],
        timeout=1.0,
    )
    assert results["target"] == "nonexistent.invalid.domain.tld"
    assert results["domain"] == "nonexistent.invalid.domain.tld"
    assert results["subdomains_tested"] == 2
    assert results["vulnerable_count"] == 0
    assert "vulnerable" in results
    assert "all_results" in results
    assert len(cast("list[dict[str, object]]", results["all_results"])) == 2
    for entry in cast("list[dict[str, object]]", results["all_results"]):
        assert entry["vulnerable"] is False
        assert entry["takeover"] is None


def test_run_subtake_with_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.subtake.DNS_AVAILABLE", False)
    results = run_subtake(
        "nonexistent.invalid.domain.tld",
        subdomains=["www", "mail"],
        timeout=1.0,
        resolver="8.8.8.8",
    )
    assert results["target"] == "nonexistent.invalid.domain.tld"
    assert results["domain"] == "nonexistent.invalid.domain.tld"
    assert results["subdomains_tested"] == 2
    assert results["vulnerable_count"] == 0
    assert results["resolver"] == "8.8.8.8"
    assert results["dnspython_available"] is False


def test_run_subtake_uses_default_list() -> None:
    results = run_subtake("nonexistent.invalid.domain.tld", timeout=1.0)
    assert results["subdomains_tested"] == len(DEFAULT_SUBDOMAINS)


def test_run_subtake_url_target() -> None:
    results = run_subtake(
        "https://example.com/path", subdomains=["www"], timeout=1.0
    )
    assert results["domain"] == "example.com"
    all_results = cast("list[dict[str, object]]", results["all_results"])
    entry = cast("dict[str, object]", all_results[0])
    assert cast("str", entry["hostname"]) == "www.example.com"


def test_run_subtake_vulnerable_s3(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "www.example.com":
            return "mybucket.s3.amazonaws.com"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_check_http(hostname: Any, timeout: Any=5.0) -> Any:
        return "NoSuchBucket"

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.subtake.check_http_fingerprint", mock_check_http)

    results = run_subtake(
        "example.com",
        subdomains=["www"],
        timeout=1.0,
    )
    assert results["vulnerable_count"] == 1
    vuln = cast("list[dict[str, object]]", results["vulnerable"])[0]
    assert vuln["hostname"] == "www.example.com"
    assert vuln["vulnerable"] is True
    takeover = cast("dict[str, object]", vuln["takeover"])
    assert takeover["service"] == "AWS S3"
    assert takeover["cname"] == "mybucket.s3.amazonaws.com"
    assert takeover["http_confirmed"] is True
    assert "NoSuchBucket" in cast("str", takeover["evidence"])


def test_run_subtake_vulnerable_github_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "blog.example.com":
            return "user.github.io"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_check_http(hostname: Any, timeout: Any=5.0) -> Any:
        return "There isn't a GitHub Pages site here"

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.subtake.check_http_fingerprint", mock_check_http)

    results = run_subtake(
        "example.com",
        subdomains=["blog"],
        timeout=1.0,
    )
    assert results["vulnerable_count"] == 1
    vuln = cast("list[dict[str, object]]", results["vulnerable"])[0]
    assert vuln["hostname"] == "blog.example.com"
    takeover = cast("dict[str, object]", vuln["takeover"])
    assert takeover["service"] == "GitHub Pages"
    assert takeover["http_confirmed"] is True


def test_run_subtake_vulnerable_heroku(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "app.example.com":
            return "myapp.herokuapp.com"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_check_http(hostname: Any, timeout: Any=5.0) -> Any:
        return "No such app"

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.subtake.check_http_fingerprint", mock_check_http)

    results = run_subtake(
        "example.com",
        subdomains=["app"],
        timeout=1.0,
    )
    assert results["vulnerable_count"] == 1
    vuln = cast("list[dict[str, object]]", results["vulnerable"])[0]
    assert vuln["hostname"] == "app.example.com"
    takeover = cast("dict[str, object]", vuln["takeover"])
    assert takeover["service"] == "Heroku"
    assert takeover["http_confirmed"] is True


def test_run_subtake_no_http_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "www.example.com":
            return "mybucket.s3.amazonaws.com"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_check_http(hostname: Any, timeout: Any=5.0) -> Any:
        return "Some other content"

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.subtake.check_http_fingerprint", mock_check_http)

    results = run_subtake(
        "example.com",
        subdomains=["www"],
        timeout=1.0,
    )
    assert results["vulnerable_count"] == 1
    vuln = cast("list[dict[str, object]]", results["vulnerable"])[0]
    takeover = cast("dict[str, object]", vuln["takeover"])
    assert takeover["http_confirmed"] is False
    assert "CNAME points to vulnerable service" in cast("str", takeover["evidence"])


def test_run_subtake_no_http_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    """CNAME matches vulnerable service but check_http_fingerprint returns None -> else branch (523-525)."""

    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "www.example.com":
            return "mybucket.s3.amazonaws.com"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_check_http(hostname: Any, timeout: Any=5.0) -> Any:
        return None

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.subtake.check_http_fingerprint", mock_check_http)

    results = run_subtake(
        "example.com",
        subdomains=["www"],
        timeout=1.0,
    )
    assert results["vulnerable_count"] == 1
    vuln = cast("list[dict[str, object]]", results["vulnerable"])[0]
    takeover = cast("dict[str, object]", vuln["takeover"])
    assert takeover["http_confirmed"] is False
    assert "CNAME points to vulnerable service" in cast("str", takeover["evidence"])


def test_run_subtake_vulnerable_sorted_when_threads_complete_out_of_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """``vulnerable`` is reported in hostname order, not thread-completion order."""
    fast_done = threading.Event()
    release_slow = threading.Event()

    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "zzz.example.com":
            fast_done.set()
            return "mybucket.s3.amazonaws.com"
        if hostname == "aaa.example.com":
            release_slow.wait(timeout=5.0)
            return "mybucket.s3.amazonaws.com"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_check_takeover(cname: Any) -> Any:
        return {
            "service": "AWS S3",
            "cname": cname,
            "fingerprint": "NoSuchBucket",
            "description": "test",
        }

    def mock_check_http(hostname: Any, timeout: Any=5.0) -> Any:
        return None

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.subtake.check_takeover_signature", mock_check_takeover)
    monkeypatch.setattr("ethscan.subtake.check_http_fingerprint", mock_check_http)

    timer = threading.Timer(0.2, release_slow.set)
    timer.daemon = True
    timer.start()
    try:
        results = run_subtake(
            "example.com",
            subdomains=["zzz", "aaa"],
            timeout=1.0,
            max_workers=2,
        )
    finally:
        timer.cancel()

    assert results["vulnerable_count"] == 2
    vulnerable = cast("list[dict[str, object]]", results["vulnerable"])
    assert [entry["hostname"] for entry in vulnerable] == [
        "aaa.example.com",
        "zzz.example.com",
    ]
    assert [entry["hostname"] for entry in cast("list[dict[str, object]]", results["all_results"])] == [
        "aaa.example.com",
        "zzz.example.com",
    ]
    markdown = format_subtake_report_markdown(cast("dict[str, object]", results))
    section = markdown.split("## Vulnerable Subdomains", 1)[1].split("## All Results", 1)[0]
    assert section.index("aaa.example.com") < section.index("zzz.example.com")


def test_format_subtake_report_json() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 2,
        "vulnerable_count": 1,
        "vulnerable": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            }
        ],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            },
            {
                "subdomain": "mail",
                "hostname": "mail.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            },
        ],
    }
    output = format_subtake_report_json(data)
    assert "example.com" in output
    assert "vulnerable_count" in output
    assert "1" in output
    assert "AWS S3" in output
    assert "NoSuchBucket" in output


def test_format_subtake_report_json_no_vulnerable() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            }
        ],
    }
    output = format_subtake_report_json(data)
    assert "example.com" in output
    assert "vulnerable_count" in output
    assert "0" in output


def test_format_subtake_report_markdown() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 2,
        "vulnerable_count": 1,
        "vulnerable": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            }
        ],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            },
            {
                "subdomain": "mail",
                "hostname": "mail.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            },
        ],
    }
    output = format_subtake_report_markdown(data)
    assert "# ethscan Subdomain Takeover Report" in output
    assert "example.com" in output
    assert "## Vulnerable Subdomains (Potential Takeover)" in output
    assert "AWS S3" in output
    assert "NoSuchBucket" in output
    assert "## All Results" in output
    assert "www.example.com" in output
    assert "mail.example.com" in output
    assert "1.2.3.4" in output


def test_format_subtake_report_markdown_no_vulnerable() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            }
        ],
    }
    output = format_subtake_report_markdown(data)
    assert "# ethscan Subdomain Takeover Report" in output
    assert "**Vulnerable:** 0" in output
    assert "## Vulnerable Subdomains (Potential Takeover)" in output
    assert "*No vulnerable subdomains detected.*" in output


def test_format_subtake_report_markdown_with_resolver() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            }
        ],
        "resolver": "8.8.8.8",
        "dnspython_available": True,
    }
    output = format_subtake_report_markdown(data)
    assert "# ethscan Subdomain Takeover Report" in output
    assert "**Resolver:** 8.8.8.8 (dnspython: Yes)" in output


def test_format_subtake_report_markdown_pipe_escape() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 1,
        "vulnerable": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "test|value",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "Test|Service",
                    "cname": "test|value",
                    "fingerprint": "finger|print",
                    "description": "desc",
                    "http_confirmed": True,
                    "evidence": "evidence",
                },
            }
        ],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "test|value",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "Test|Service",
                    "cname": "test|value",
                    "fingerprint": "finger|print",
                    "description": "desc",
                    "http_confirmed": True,
                    "evidence": "evidence",
                },
            }
        ],
    }
    output = format_subtake_report_markdown(data)
    assert "test\\|value" in output
    assert "Test\\|Service" in output
    assert "finger\\|print" in output


def test_format_subtake_report_csv_basic() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 2,
        "vulnerable_count": 1,
        "vulnerable": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            }
        ],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            },
            {
                "subdomain": "mail",
                "hostname": "mail.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            },
        ],
    }
    output = format_subtake_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"
    # vulnerable entry row (empty a_records/aaaa_records yield empty fields)
    assert "www,www.example.com,mybucket.s3.amazonaws.com,,,true,AWS S3,NoSuchBucket,true" == lines[1]
    # non-vulnerable entry row (cname=None and takeover=None yield empty fields)
    assert "mail,mail.example.com,,1.2.3.4,,false,,,false" == lines[2]


def test_format_subtake_report_csv_empty() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 0,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [],
    }
    output = format_subtake_report_csv(data)
    assert output == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"


def test_format_subtake_report_csv_missing_fields() -> None:
    """CSV formatter handles candidates with missing/None fields gracefully."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
            }
        ],
    }
    output = format_subtake_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"
    assert lines[1] == "www,www.example.com,,,,false,,,false"


def test_format_subtake_report_csv_pipe_escaping() -> None:
    """CSV writer quotes fields containing commas, quotes, and pipes."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 1,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": ["1.2.3.4", "5.6.7.8"],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": 'finger"print,with,comma',
                    "description": "desc",
                    "http_confirmed": False,
                    "evidence": "evidence",
                },
            }
        ],
    }
    output = format_subtake_report_csv(data)
    lines = output.splitlines()
    # a_records joined with comma is quoted; fingerprint with comma+quote is quoted/escaped
    assert lines[1] == 'www,www.example.com,mybucket.s3.amazonaws.com,"1.2.3.4, 5.6.7.8",,true,AWS S3,"finger""print,with,comma",false'


def test_format_subtake_report_csv_malformed_all_results() -> None:
    """Non-list all_results is normalized to an empty list."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 0,
        "vulnerable_count": 0,
        "all_results": "not-a-list",
    }
    output = format_subtake_report_csv(data)
    assert output == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"


def test_format_subtake_report_csv_non_dict_input() -> None:
    """Non-dict input to CSV formatter returns only the header row (line 601)."""
    output = format_subtake_report_csv(cast(Any, "not-a-dict"))
    assert output == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"

    output = format_subtake_report_csv(cast(Any, None))
    assert output == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"


def test_format_subtake_report_csv_non_dict_entry() -> None:
    """Non-dict entries in all_results are skipped (line 607)."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "all_results": ["not-a-dict"],
    }
    output = format_subtake_report_csv(data)
    assert output == "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed"


def test_format_subtake_report_csv_non_dict_takeover() -> None:
    """Non-dict takeover is normalized to an empty dict."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "takeover": "not-a-dict",
            }
        ],
    }
    output = format_subtake_report_csv(data)
    lines = output.splitlines()
    assert lines[1] == "www,www.example.com,,,,false,,,false"


def test_format_subtake_report_csv_non_list_a_records() -> None:
    """Non-list a_records is normalized to an empty list."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "a_records": "not-a-list",
            }
        ],
    }
    output = format_subtake_report_csv(data)
    lines = output.splitlines()
    assert lines[1] == "www,www.example.com,,,,false,,,false"


def test_format_subtake_report_csv_non_list_aaaa_records() -> None:
    """Non-list aaaa_records is normalized to an empty list."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "aaaa_records": "not-a-list",
            }
        ],
    }
    output = format_subtake_report_csv(data)
    lines = output.splitlines()
    assert lines[1] == "www,www.example.com,,,,false,,,false"


def test_format_subtake_report_markdown_non_dict_vulnerable_entries() -> None:
    """Non-dict vulnerable entries are skipped."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 1,
        "vulnerable": ["not-a-dict"],
        "all_results": [],
    }
    output = format_subtake_report_markdown(data)
    assert "## Vulnerable Subdomains (Potential Takeover)" in output
    assert "www.example.com" not in output


def test_format_subtake_report_markdown_non_dict_takeover() -> None:
    """Non-dict takeover is normalized to an empty dict."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 1,
        "vulnerable": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "vulnerable": True,
                "takeover": "not-a-dict",
            }
        ],
        "all_results": [],
    }
    output = format_subtake_report_markdown(data)
    assert "## Vulnerable Subdomains (Potential Takeover)" in output
    assert "| www | www.example.com | N/A | Unknown |  | No |" in output


def test_format_subtake_report_markdown_non_dict_all_results_entries() -> None:
    """Non-dict all_results entries are skipped."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": ["not-a-dict"],
    }
    output = format_subtake_report_markdown(data)
    assert "## All Results" in output
    assert "www.example.com" not in output


def test_format_subtake_report_markdown_non_list_a_records() -> None:
    """Non-list a_records is normalized to an empty list."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "a_records": "not-a-list",
            }
        ],
    }
    output = format_subtake_report_markdown(data)
    assert "| www | www.example.com | N/A | N/A | N/A | No |" in output


def test_format_subtake_report_markdown_non_list_aaaa_records() -> None:
    """Non-list aaaa_records is normalized to an empty list."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 1,
        "vulnerable_count": 0,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "aaaa_records": "not-a-list",
            }
        ],
    }
    output = format_subtake_report_markdown(data)
    assert "| www | www.example.com | N/A | N/A | N/A | No |" in output


def test_resolve_cname_socket_canonname(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_cname returns the socket canonname when dnspython is unavailable."""

    def mock_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "alias.example.com",
                ("127.0.0.1", 80),
            )
        ]

    monkeypatch.setattr("ethscan.subtake.socket.getaddrinfo", mock_getaddrinfo)
    assert resolve_cname("example.com", timeout=1.0) == "alias.example.com"


def test_resolve_cname_socket_no_canonname(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_cname returns None when socket yields no distinct canonname."""

    def mock_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "example.com",
                ("127.0.0.1", 80),
            )
        ]

    monkeypatch.setattr("ethscan.subtake.socket.getaddrinfo", mock_getaddrinfo)
    assert resolve_cname("example.com", timeout=1.0) is None


def test_resolve_a_records_restores_default_socket_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_a_records restores the default socket timeout it temporarily set.

    The helper switches the process-wide default timeout for its own lookup and
    must restore it afterwards, so a later test does not inherit a 2s (or
    other) default timeout from this call.
    """

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("blocked")

    from ethscan.subtake import resolve_a_records

    monkeypatch.setattr("ethscan.subtake.socket.getaddrinfo", blocked)
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(123.0)
    try:
        assert resolve_a_records("example.invalid", timeout=0.1) == []
        assert socket.getdefaulttimeout() == 123.0
    finally:
        socket.setdefaulttimeout(previous)


def test_check_http_fingerprint_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_http_fingerprint returns the body snippet on a successful HTTP fetch."""

    class MockResponse:
        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            return False

        def read(self) -> Any:
            return b"<html>NoSuchBucket</html>"

    def mock_urlopen(req: Any, timeout: Any=5.0) -> Any:
        return MockResponse()

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)
    body = check_http_fingerprint("example.com", timeout=1.0)
    assert body == "<html>NoSuchBucket</html>"


def test_check_http_fingerprint_all_schemes_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_http_fingerprint returns None when both http and https fail."""

    def mock_urlopen(req: Any, timeout: Any=5.0) -> Any:
        raise OSError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)
    assert check_http_fingerprint("example.com", timeout=1.0) is None


def test_check_http_fingerprint_transport_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """A transport failure of a type the guard does not name is a failed probe."""

    def mock_urlopen(req: Any, timeout: Any=5.0) -> Any:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)
    assert check_http_fingerprint("example.com", timeout=1.0) is None


def test_run_subtake_reports_a_failed_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A label whose probe fails is reported; the command is not aborted."""

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr(
        "ethscan.subtake.resolve_cname", lambda *a, **kw: "victim.azurewebsites.net"
    )
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", lambda *a, **kw: ["127.0.0.1"])
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", lambda *a, **kw: [])
    monkeypatch.setattr("ethscan.subtake.check_takeover_signature", boom)

    results = run_subtake("example.com", subdomains=["www"], timeout=1.0)

    assert results["vulnerable_count"] == 0
    all_results = cast("list[dict[str, object]]", results["all_results"])
    entry = cast("dict[str, object]", all_results[0])
    assert entry["subdomain"] == "www"
    assert "hostile transport" in cast("str", entry["error"])


def test_run_subtake_unknown_cname_takeover_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    """A CNAME matching no known service takes the 'Unknown' takeover branch."""

    def mock_resolve_cname(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        if hostname == "www.example.com":
            return "random.unmatched.example.com"
        return None

    def mock_resolve_a(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    def mock_resolve_aaaa(hostname: Any, timeout: Any=2.0, resolver: Any=None) -> Any:
        return []

    monkeypatch.setattr("ethscan.subtake.resolve_cname", mock_resolve_cname)
    monkeypatch.setattr("ethscan.subtake.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.subtake.resolve_aaaa_records", mock_resolve_aaaa)

    results = run_subtake("example.com", subdomains=["www"], timeout=1.0)
    assert results["vulnerable_count"] == 0
    all_results = cast("list[dict[str, object]]", results["all_results"])
    entry = cast("dict[str, object]", all_results[0])
    assert entry["cname"] == "random.unmatched.example.com"
    takeover = cast("dict[str, object]", entry["takeover"])
    assert takeover["service"] == "Unknown"
    assert takeover["fingerprint"] == ""
    assert "http_confirmed" not in takeover


_DNS_ABSENT = object()
_SAVED_DNS_MODULES: dict[str, Any] = {}
_FAKE_DNS_KEYS = ("dns", "dns.resolver", "dns.exception", "dns.message", "dns.enum")


def _install_fake_dns(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Inject a fake dns package so ethscan.subtake's dnspython import path is exercised."""
    import sys
    import types

    for mod_name in _FAKE_DNS_KEYS:
        _SAVED_DNS_MODULES[mod_name] = sys.modules.get(mod_name, _DNS_ABSENT)

    dns_pkg = types.ModuleType("dns")
    dns_pkg.__path__ = []
    dns_resolver = types.ModuleType("dns.resolver")
    dns_exception = types.ModuleType("dns.exception")

    class DNSException(Exception):
        pass

    dns_exception.DNSException = DNSException  # type: ignore[attr-defined]

    class _Resolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers: list[Any] = []

        def resolve(self, hostname: Any, rdtype: Any) -> Any:
            return []

    dns_resolver.Resolver = _Resolver  # type: ignore[attr-defined]
    dns_pkg.resolver = dns_resolver  # type: ignore[attr-defined]
    dns_pkg.exception = dns_exception  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "dns", dns_pkg)
    monkeypatch.setitem(sys.modules, "dns.resolver", dns_resolver)
    monkeypatch.setitem(sys.modules, "dns.exception", dns_exception)
    return dns_pkg, dns_resolver, dns_exception


def _reload_subtake(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Reload ethscan.subtake with the fake dns package bound, returning the reloaded module."""
    from importlib import reload

    import ethscan.subtake as subtake_mod
    _install_fake_dns(monkeypatch)
    reload(subtake_mod)
    return subtake_mod


def _restore_subtake(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Remove the fake dns package and restore ethscan.subtake to its stdlib-only state."""
    import sys
    from importlib import reload

    import ethscan.subtake as subtake_mod
    for mod_name, original in _SAVED_DNS_MODULES.items():
        if original is _DNS_ABSENT:
            sys.modules.pop(mod_name, None)
        else:
            sys.modules[mod_name] = original
    _SAVED_DNS_MODULES.clear()
    reload(subtake_mod)


def _make_resolver_answers(values: Any) -> Any:
    class _Rdata:
        def __init__(self, text: Any) -> None:
            self.text = text

        def __str__(self) -> Any:
            return self.text

    class _Resolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, hostname: Any, rdtype: Any) -> Any:
            return [_Rdata(v) for v in values]

    return _Resolver


def test_dns_available_module_imports(monkeypatch: pytest.MonkeyPatch) -> None:
    """Module-level dnspython imports succeed and DNS_AVAILABLE is True (lines 17-18)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        assert subtake_mod.DNS_AVAILABLE is True
    finally:
        _restore_subtake(monkeypatch)


def test_dns_unavailable_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """The except ImportError branch runs when dns is not importable (lines 19-20)."""
    import sys
    from importlib import reload

    import ethscan.subtake as subtake_mod
    _absent = object()
    _original_dns = sys.modules.get("dns", _absent)
    monkeypatch.setitem(sys.modules, "dns", None)
    reload(subtake_mod)
    try:
        assert subtake_mod.DNS_AVAILABLE is False
    finally:
        if _original_dns is _absent:
            sys.modules.pop("dns", None)
        else:
            sys.modules["dns"] = cast(Any, _original_dns)
        reload(subtake_mod)


def test_dns_reload_tests_do_not_pollute_module() -> None:
    """Regression: the reload tests above must leave ethscan.subtake bound
    to the real dns package (identity), not a fresh reimport. Run after them."""
    pytest.importorskip("dns")
    import sys

    import ethscan.subtake as subtake_mod

    assert subtake_mod.DNS_AVAILABLE is True
    assert subtake_mod.dns is sys.modules["dns"]


def test_resolve_cname_dnspython_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_cname returns the CNAME target via dnspython when resolver given (lines 292-298)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_resolver_answers(["target.example.com."])
        )
        assert subtake_mod.resolve_cname("example.com", timeout=1.0, resolver="8.8.8.8") == "target.example.com"
    finally:
        _restore_subtake(monkeypatch)


def test_resolve_cname_dnspython_exception_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_cname returns None when dnspython resolution raises (lines 292-300)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        class _Resolver:
            def resolve(self, hostname: Any, rdtype: Any) -> Any:
                raise subtake_mod.dns.exception.DNSException("no answer")

        monkeypatch.setattr(subtake_mod.dns.resolver, "Resolver", _Resolver)
        assert subtake_mod.resolve_cname("example.com", timeout=1.0, resolver="8.8.8.8") is None
    finally:
        _restore_subtake(monkeypatch)


def test_resolve_cname_dnspython_empty_answer_set(monkeypatch: pytest.MonkeyPatch) -> None:
    """A CNAME query that returns no answer is a failed lookup, not a crash.

    ``str(answers[0])`` on an empty list raises ``IndexError``, which is not a
    ``ValueError`` and is not caught by the guard that lists the exception
    types the resolver raises. A server that answers a CNAME query with no
    records must be reported the way any other failed lookup is reported.
    """
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        class _Resolver:
            def __init__(self) -> None:
                self.timeout = None
                self.lifetime = None
                self.nameservers = None

            def resolve(self, hostname: Any, rdtype: Any) -> Any:
                return []

        monkeypatch.setattr(subtake_mod.dns.resolver, "Resolver", _Resolver)
        assert subtake_mod.resolve_cname("example.com", timeout=1.0, resolver="8.8.8.8") is None
    finally:
        _restore_subtake(monkeypatch)


def test_resolve_a_records_dnspython_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_a_records returns sorted unique IPs via dnspython when resolver given (lines 318-325)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_resolver_answers(["1.2.3.4", "5.6.7.8"])
        )
        assert subtake_mod.resolve_a_records("example.com", timeout=1.0, resolver="8.8.8.8") == ["1.2.3.4", "5.6.7.8"]
    finally:
        _restore_subtake(monkeypatch)


def test_resolve_a_records_dnspython_exception_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_a_records falls back to socket when dnspython raises, returning [] on socket failure (lines 318-327)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        class _Resolver:
            def resolve(self, hostname: Any, rdtype: Any) -> Any:
                raise subtake_mod.dns.exception.DNSException("no answer")

        monkeypatch.setattr(subtake_mod.dns.resolver, "Resolver", _Resolver)
        monkeypatch.setattr(
            subtake_mod.socket,
            "getaddrinfo",
            lambda *a, **k: (_ for _ in ()).throw(OSError("fail")),
        )
        assert subtake_mod.resolve_a_records("example.com", timeout=1.0, resolver="8.8.8.8") == []
    finally:
        _restore_subtake(monkeypatch)


def test_resolve_aaaa_records_dnspython_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_aaaa_records returns sorted unique IPv6 addresses via dnspython when resolver given (lines 342-349)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_resolver_answers(["2001:db8::1"])
        )
        assert subtake_mod.resolve_aaaa_records("example.com", timeout=1.0, resolver="8.8.8.8") == ["2001:db8::1"]
    finally:
        _restore_subtake(monkeypatch)


def test_resolve_aaaa_records_dnspython_exception_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_aaaa_records falls back to socket when dnspython raises, returning [] on socket failure (lines 342-351)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        class _Resolver:
            def resolve(self, hostname: Any, rdtype: Any) -> Any:
                raise subtake_mod.dns.exception.DNSException("no answer")

        monkeypatch.setattr(subtake_mod.dns.resolver, "Resolver", _Resolver)
        monkeypatch.setattr(
            subtake_mod.socket,
            "getaddrinfo",
            lambda *a, **k: (_ for _ in ()).throw(OSError("fail")),
        )
        assert subtake_mod.resolve_aaaa_records("example.com", timeout=1.0, resolver="8.8.8.8") == []
    finally:
        _restore_subtake(monkeypatch)


ESCAPE_TYPES = [
    pytest.param(IndexError, id="indexerror"),
    pytest.param(AttributeError, id="attributeerror"),
    pytest.param(KeyError, id="keyerror"),
]


def _make_raising_resolver(exc: Any) -> Any:
    class _Resolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers: list[Any] = []

        def resolve(self, hostname: Any, rdtype: Any) -> Any:
            raise exc("boom")

    return _Resolver


def _socket_always_fails(monkeypatch: pytest.MonkeyPatch, mod: Any) -> Any:
    monkeypatch.setattr(
        mod.socket,
        "getaddrinfo",
        lambda *a, **k: (_ for _ in ()).throw(OSError("fail")),
    )


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_resolve_cname_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_cname returns None instead of raising unlisted exceptions (line 302)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_raising_resolver(exc)
        )
        assert subtake_mod.resolve_cname("x.example.com", timeout=1.0, resolver="8.8.8.8") is None
    finally:
        _restore_subtake(monkeypatch)


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_resolve_a_records_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_a_records returns [] instead of raising unlisted exceptions (line 329)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_raising_resolver(exc)
        )
        _socket_always_fails(monkeypatch, subtake_mod)
        assert subtake_mod.resolve_a_records("example.com", timeout=1.0, resolver="8.8.8.8") == []
    finally:
        _restore_subtake(monkeypatch)


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_resolve_aaaa_records_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_aaaa_records returns [] instead of raising unlisted exceptions (line 353)."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_raising_resolver(exc)
        )
        _socket_always_fails(monkeypatch, subtake_mod)
        assert subtake_mod.resolve_aaaa_records("example.com", timeout=1.0, resolver="8.8.8.8") == []
    finally:
        _restore_subtake(monkeypatch)


class Hostile(Exception):
    """An exception type the resolver tuple does not name.

    ``IndexError``/``AttributeError``/``KeyError`` are all members of the
    tuple the guards used to list, so a test that raises one of them passes
    trivially and never demonstrates the seam. A hostile resolver can raise
    any type at all, so the regression is demonstrated with a type that was
    never in the tuple.
    """


@pytest.mark.parametrize("exc", [Hostile])
def test_resolve_cname_swallows_hostile_exception(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_cname returns None when the resolver raises an unlisted type."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_raising_resolver(exc)
        )
        assert subtake_mod.resolve_cname("x.example.com", timeout=1.0, resolver="8.8.8.8") is None
    finally:
        _restore_subtake(monkeypatch)


@pytest.mark.parametrize("exc", [Hostile])
def test_resolve_a_records_swallows_hostile_exception(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_a_records returns [] when the resolver raises an unlisted type."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_raising_resolver(exc)
        )
        _socket_always_fails(monkeypatch, subtake_mod)
        assert subtake_mod.resolve_a_records("example.com", timeout=1.0, resolver="8.8.8.8") == []
    finally:
        _restore_subtake(monkeypatch)


@pytest.mark.parametrize("exc", [Hostile])
def test_resolve_aaaa_records_swallows_hostile_exception(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_aaaa_records returns [] when the resolver raises an unlisted type."""
    subtake_mod = _reload_subtake(monkeypatch)
    try:
        monkeypatch.setattr(
            subtake_mod.dns.resolver, "Resolver", _make_raising_resolver(exc)
        )
        _socket_always_fails(monkeypatch, subtake_mod)
        assert subtake_mod.resolve_aaaa_records("example.com", timeout=1.0, resolver="8.8.8.8") == []
    finally:
        _restore_subtake(monkeypatch)


def test_format_subtake_report_markdown_non_dict_input() -> None:
    """Non-dict input to markdown formatter returns the 'No structured report data' message (lines 642-643)."""
    output = format_subtake_report_markdown(cast(Any, "not-a-dict"))
    assert "# ethscan Subdomain Takeover Report" in output
    assert "*No structured report data.*" in output
    assert output == "# ethscan Subdomain Takeover Report\n\n*No structured report data.*"

    output = format_subtake_report_markdown(cast(Any, None))
    assert "*No structured report data.*" in output

    output = format_subtake_report_markdown(cast(Any, ["not-a-dict"]))
    assert "*No structured report data.*" in output