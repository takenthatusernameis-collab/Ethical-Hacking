"""Tests for the ethscan headers module."""

import json
from typing import Any, cast

from ethscan.headers import (
    format_headers_report_csv,
    format_headers_report_json,
    format_headers_report_markdown,
    run_headers,
)
from ethscan.web import SECURITY_HEADERS


def test_run_headers_offline_target(monkeypatch: Any) -> None:
    """Test run_headers with an offline target (no network)."""
    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return {}

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://nonexistent.invalid.domain.tld", timeout=1.0)

    assert results["target"] == "https://nonexistent.invalid.domain.tld"
    assert results["host"] == "nonexistent.invalid.domain.tld"
    assert results["port"] == 443
    assert results["secure"] is True
    assert "security_headers" in results
    assert results["security_headers"]["present_count"] == 0
    assert results["security_headers"]["missing_count"] == len(SECURITY_HEADERS)


def test_run_headers_propagates_fetch_error(monkeypatch: Any) -> None:
    """When fetch_headers returns an object carrying an .error, it is propagated."""
    class FakeFetch(dict[str, Any]):
        error = "connection refused"

    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return FakeFetch()

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)
    assert results["error"] == "connection refused"


def test_run_headers_with_headers(monkeypatch: Any) -> None:
    """Test run_headers when some security headers are present."""
    mock_headers = {
        "content-security-policy": "default-src 'self'",
        "x-frame-options": "DENY",
        "strict-transport-security": "max-age=31536000",
        "server": "nginx",
    }

    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return mock_headers

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)

    assert results["security_headers"]["present_count"] == 3
    assert results["security_headers"]["missing_count"] == len(SECURITY_HEADERS) - 3
    assert "Content-Security-Policy" in results["security_headers"]["present"]
    assert "X-Frame-Options" in results["security_headers"]["present"]
    assert "Strict-Transport-Security" in results["security_headers"]["present"]


def test_run_headers_http_target(monkeypatch: Any) -> None:
    """Test run_headers with HTTP target (not HTTPS)."""
    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return {"x-frame-options": "SAMEORIGIN"}

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("http://example.com", timeout=1.0)

    assert results["host"] == "example.com"
    assert results["port"] == 80
    assert results["secure"] is False
    assert results["security_headers"]["present_count"] == 1


def test_run_headers_bare_domain(monkeypatch: Any) -> None:
    """Test run_headers with bare domain (no scheme)."""
    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return {}

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("example.com", timeout=1.0)

    assert results["host"] == "example.com"
    assert results["port"] == 443
    assert results["secure"] is True


def test_run_headers_strips_whitespace_from_schemed_url(monkeypatch: Any) -> None:
    """A whitespace-wrapped schemed target reaches fetch_headers stripped.

    _parse_url strips internally, but the URL handed to the transport must not
    carry surrounding whitespace into the netloc (regression for the unstripped
    ``url = target`` branch). Valid targets without whitespace are byte-identical.
    """
    captured: dict[str, object] = {}

    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        captured["url"] = url
        return {}

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers(" https://example.com ", timeout=1.0)

    assert captured["url"] == "https://example.com"
    assert results["target"] == " https://example.com "
    assert results["host"] == "example.com"
    assert results["port"] == 443
    assert results["secure"] is True


def test_run_headers_reports_a_transport_failure(monkeypatch: Any) -> None:
    """A transport failure of a type the guard does not name is reported."""
    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    results = run_headers("https://example.com", timeout=1.0)

    assert "hostile transport" in (results.get("error") or "")
    assert results["headers"] == {}
    assert results["security_headers"]["missing_count"] == len(SECURITY_HEADERS)


def test_format_headers_report_json() -> None:
    """Test JSON formatter for headers report."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {"content-security-policy": "default-src 'self'"},
        "security_headers": {
            "present": ["Content-Security-Policy"],
            "missing": [h for h in SECURITY_HEADERS if h != "Content-Security-Policy"],
            "total": len(SECURITY_HEADERS),
            "present_count": 1,
            "missing_count": len(SECURITY_HEADERS) - 1,
        },
    }

    output = format_headers_report_json(data)
    parsed = json.loads(output)

    assert parsed["target"] == "https://example.com"
    assert parsed["security_headers"]["present_count"] == 1
    assert "Content-Security-Policy" in parsed["security_headers"]["present"]


def test_format_headers_report_markdown() -> None:
    """Test Markdown formatter for headers report."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {"content-security-policy": "default-src 'self'"},
        "security_headers": {
            "present": ["Content-Security-Policy", "X-Frame-Options"],
            "missing": [h for h in SECURITY_HEADERS if h not in ["Content-Security-Policy", "X-Frame-Options"]],
            "total": len(SECURITY_HEADERS),
            "present_count": 2,
            "missing_count": len(SECURITY_HEADERS) - 2,
        },
    }

    output = format_headers_report_markdown(data)

    assert "ethscan Security Headers Report" in output
    assert "example.com" in output
    assert "Present: 2" in output
    assert "Content-Security-Policy" in output
    assert "X-Frame-Options" in output


def test_format_headers_report_markdown_no_present() -> None:
    """Test Markdown formatter when no headers are present."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {},
        "security_headers": {
            "present": [],
            "missing": list(SECURITY_HEADERS.keys()),
            "total": len(SECURITY_HEADERS),
            "present_count": 0,
            "missing_count": len(SECURITY_HEADERS),
        },
    }

    output = format_headers_report_markdown(data)

    assert "Present: 0" in output
    assert "Missing headers:" in output


def test_format_headers_report_json_empty() -> None:
    """Test JSON formatter with empty data."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {},
        "security_headers": {
            "present": [],
            "missing": list(SECURITY_HEADERS.keys()),
            "total": len(SECURITY_HEADERS),
            "present_count": 0,
            "missing_count": len(SECURITY_HEADERS),
        },
    }

    output = format_headers_report_json(data)
    parsed = json.loads(output)

    assert parsed["security_headers"]["present_count"] == 0
    assert parsed["security_headers"]["missing_count"] == len(SECURITY_HEADERS)


def test_format_headers_report_markdown_http() -> None:
    """Test Markdown formatter for HTTP target."""
    data = {
        "target": "http://example.com",
        "host": "example.com",
        "port": 80,
        "secure": False,
        "headers": {"x-frame-options": "SAMEORIGIN"},
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": [h for h in SECURITY_HEADERS if h != "X-Frame-Options"],
            "total": len(SECURITY_HEADERS),
            "present_count": 1,
            "missing_count": len(SECURITY_HEADERS) - 1,
        },
    }

    output = format_headers_report_markdown(data)

    assert "**HTTPS:** No" in output
    assert "X-Frame-Options" in output


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_headers_report_csv_basic() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present_count": 2,
            "missing_count": 1,
            "total": 3,
            "present": ["X-Frame-Options", "X-Content-Type-Options"],
            "missing": ["Content-Security-Policy"],
        },
    }
    output = format_headers_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target,example.com" in lines
    assert "https,true" in lines
    assert "present_count,2" in lines
    assert "header,status" in lines
    assert "X-Frame-Options,present" in lines
    assert "Content-Security-Policy,missing" in lines


def test_format_headers_report_csv_empty() -> None:
    data = {
        "target": "example.com",
        "security_headers": {
            "present_count": 0,
            "missing_count": 0,
            "total": 0,
            "present": [],
            "missing": ["X-Frame-Options", "Strict-Transport-Security"],
        },
    }
    output = format_headers_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "X-Frame-Options,missing" in lines


def test_format_headers_report_csv_missing_fields() -> None:
    data = {
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": [],
        },
    }
    output = format_headers_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target," in lines
    assert "X-Frame-Options,present" in lines


def test_format_headers_report_csv_escaping() -> None:
    data = {
        "target": "example.com",
        "security_headers": {
            "present": ["X-Custom,Header"],
            "missing": ["Header,With,Comma"],
        },
    }
    output = format_headers_report_csv(data)
    assert '"X-Custom,Header",present' in output
    assert '"Header,With,Comma",missing' in output


def test_format_headers_report_markdown_error_line() -> None:
    # Line 59: markdown renders the error field when data["error"] is truthy
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "error": "connection refused",
        "security_headers": {"present_count": 0, "total": 0, "present": [], "missing": []},
    }
    output = format_headers_report_markdown(data)
    assert "**Error:** connection refused" in output


def test_format_headers_report_csv_security_headers_not_dict() -> None:
    # Line 87: when security_headers is a truthy non-dict, fall back to {}
    data = {
        "target": "example.com",
        "security_headers": "not-a-dict",
    }
    output = format_headers_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "present_count,0" in lines
    assert "header,status" in lines


def test_format_headers_report_csv_with_findings() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "findings": ["Web server version: 1.3.3", "Old web server version detected (version 1.3.3; out of support, may lack security updates)"],
    }
    output = format_headers_report_csv(data)
    lines = output.splitlines()
    assert "finding" in lines
    assert "Web server version: 1.3.3" in lines
    assert any("Old web server version detected" in line for line in lines)


def test_format_headers_report_csv_no_findings() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
    }
    output = format_headers_report_csv(data)
    assert "finding" not in output

def test_run_headers_web_server_findings(monkeypatch: Any) -> None:
    """Line 51: run_headers sets findings when server version assessed."""
    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return {"server": "Apache/1.3.3"}

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)
    assert "findings" in results
    assert any("Web server version" in f for f in results["findings"])


def test_format_headers_report_markdown_with_findings() -> None:
    """Lines 90-93: markdown renders findings section."""
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {"server": "Apache/1.3.3"},
        "security_headers": {
            "present": [],
            "missing": [],
            "total": 0,
            "present_count": 0,
            "missing_count": 0,
        },
        "findings": ["Web server version: 1.3.3"],
    }
    output = format_headers_report_markdown(data)
    assert "## Findings" in output
    assert "Web server version: 1.3.3" in output


# ---------------------------------------------------------------------------
# HTTP status surfacing (mirrors ethscan/web.py)
# ---------------------------------------------------------------------------


def test_run_headers_records_status_on_success(monkeypatch: Any) -> None:
    """A reachable target reports the HTTP status code."""
    class FakeFetch(dict[str, Any]):
        error = None
        status = 200

    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return FakeFetch({"server": "nginx"})

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)
    assert results["status"] == 200
    assert results["error"] is None
    assert results["headers"] == {"server": "nginx"}


def test_run_headers_records_status_on_http_error(monkeypatch: Any) -> None:
    """A 4xx/5xx response carries a status and headers, no transport error."""
    class FakeFetch(dict[str, Any]):
        error = None
        status = 403

    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return FakeFetch({"server": "Apache/2.4.1"})

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)
    assert results["status"] == 403
    assert results["error"] is None
    assert results["headers"] == {"server": "Apache/2.4.1"}


def test_run_headers_status_absent_on_transport_failure(monkeypatch: Any) -> None:
    """A transport failure has no status and an error is reported."""
    class FakeFetch(dict[str, Any]):
        error = "hostile transport"
        status = None

    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return FakeFetch()

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)
    assert results["error"] == "hostile transport"
    assert results["headers"] == {}
    assert "status" not in results


def test_run_headers_status_absent_from_plain_dict(monkeypatch: Any) -> None:
    """A plain dict (no .status) never invents a status."""
    def mock_fetch_headers(url: Any, timeout: float = 5.0) -> dict[str, Any]:
        return {"server": "nginx"}

    monkeypatch.setattr("ethscan.headers.fetch_headers", mock_fetch_headers)

    results = run_headers("https://example.com", timeout=1.0)
    assert "status" not in results


def test_format_headers_report_json_includes_status() -> None:
    data = {
        "target": "https://example.com",
        "status": 500,
        "security_headers": {"present": [], "missing": [], "total": 0},
    }
    parsed = json.loads(format_headers_report_json(data))
    assert parsed["status"] == 500


def test_format_headers_report_markdown_includes_status() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "status": 403,
        "security_headers": {"present": [], "missing": [], "total": 0},
    }
    output = format_headers_report_markdown(data)
    assert "- **Status:** 403" in output


def test_format_headers_report_markdown_omits_status_when_none() -> None:
    data = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {"present": [], "missing": [], "total": 0},
    }
    output = format_headers_report_markdown(data)
    assert "Status" not in output


def test_format_headers_report_csv_includes_status() -> None:
    data = {
        "target": "https://example.com",
        "status": 403,
        "security_headers": {"present": [], "missing": [], "total": 0},
    }
    lines = format_headers_report_csv(data).splitlines()
    assert "status,403" in lines


def test_format_headers_report_csv_omits_status_when_none() -> None:
    data = {
        "target": "https://example.com",
        "security_headers": {"present": [], "missing": [], "total": 0},
    }
    lines = format_headers_report_csv(data).splitlines()
    assert not any(line.startswith("status,") for line in lines)


def test_format_headers_report_markdown_non_dict() -> None:
    # Non-dict input should be normalized to empty dict (line 73)
    output = format_headers_report_markdown(cast(Any, "not a dict"))
    assert "ethscan Security Headers Report" in output


def test_format_headers_report_markdown_security_headers_not_dict() -> None:
    # Non-dict security_headers should be treated as empty, skipping the section (line 87)
    data = {
        "target": "example.com",
        "security_headers": "not a dict",
    }
    output = format_headers_report_markdown(data)
    assert "## Security Headers" not in output
    assert "Present:" not in output


def test_format_headers_report_csv_non_dict() -> None:
    # Non-dict input should be normalized to empty dict (line 115)
    output = format_headers_report_csv(cast(Any, "not a dict"))
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "target," in lines
