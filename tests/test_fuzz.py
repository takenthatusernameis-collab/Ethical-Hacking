"""Tests for the ethscan fuzz module."""

import csv
import io
import threading
import time
from pathlib import Path

import pytest
from unittest.mock import patch

from typing import Any, Literal, cast

from ethscan.fuzz import (
    DEFAULT_WORDLIST,
    _join_url,
    _normalize_base_url,
    format_fuzz_report_csv,
    format_fuzz_report_json,
    format_fuzz_report_markdown,
    fuzz_path,
    load_wordlist,
    run_fuzz,
)


def test_normalize_base_url_https() -> None:
    base = _normalize_base_url("https://example.com")
    assert base == "https://example.com"


def test_normalize_base_url_http() -> None:
    base = _normalize_base_url("http://example.com")
    assert base == "http://example.com"


def test_normalize_base_url_with_port() -> None:
    base = _normalize_base_url("https://example.com:8443")
    assert base == "https://example.com:8443"


def test_normalize_base_url_bare_host() -> None:
    base = _normalize_base_url("example.com")
    assert base == "https://example.com"


def test_join_url_basic() -> None:
    url = _join_url("https://example.com", "/admin")
    assert url == "https://example.com/admin"


def test_join_url_no_leading_slash() -> None:
    url = _join_url("https://example.com", "admin")
    assert url == "https://example.com/admin"


def test_join_url_base_trailing_slash() -> None:
    url = _join_url("https://example.com/", "/admin")
    assert url == "https://example.com/admin"


def test_load_wordlist(tmp_path: Path) -> None:
    wordlist_file = tmp_path / "wordlist.txt"
    wordlist_file.write_text("/admin\n/login\n\n# comment\n/test\n")
    paths = load_wordlist(str(wordlist_file))
    assert paths == ["/admin", "/login", "/test"]


def test_load_wordlist_skips_empty_and_comments(tmp_path: Path) -> None:
    wordlist_file = tmp_path / "wordlist.txt"
    wordlist_file.write_text("\n\n# comment\n# another\n")
    paths = load_wordlist(str(wordlist_file))
    assert paths == []


def test_fuzz_path_reports_a_path_with_a_space_as_a_failed_probe() -> None:
    """A path that ``http.client`` refuses is a failed probe, not a crash.

    ``http.client.InvalidURL`` derives from ``HTTPException`` and not from
    ``ValueError``, so it used to escape the ``except`` of ``fuzz_path``.
    """
    result = fuzz_path("http://127.0.0.1", "/a b", timeout=1.0)
    assert result["status_code"] is None
    assert result["error"]
    assert result["path"] == "/a b"


def test_fuzz_path_reports_a_path_with_a_null_byte_as_a_failed_probe() -> None:
    result = fuzz_path("http://127.0.0.1", "/a\x00b", timeout=1.0)
    assert result["status_code"] is None
    assert result["error"]


def test_fuzz_path_reports_a_transport_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A transport failure of a type the guard does not name is reported."""

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    result = fuzz_path("http://127.0.0.1", "/admin", timeout=1.0)

    assert result["status_code"] is None
    assert "hostile transport" in cast("str", result["error"])
    assert result["path"] == "/admin"


def test_default_wordlist_not_empty() -> None:
    assert len(DEFAULT_WORDLIST) > 0
    assert "/admin" in DEFAULT_WORDLIST
    assert "/login" in DEFAULT_WORDLIST


def test_run_fuzz_offline_target() -> None:
    # Should not raise; returns structured results even on failure.
    results = run_fuzz("http://nonexistent.invalid.domain.tld", wordlist=["/admin", "/login"], timeout=1.0)
    assert cast("str", results["target"]).startswith("http://")
    assert results["base_url"] == "http://nonexistent.invalid.domain.tld"
    assert results["paths_tested"] == 2
    assert "findings" in results
    assert "all_results" in results
    assert len(cast("list[dict[str, object]]", results["all_results"])) == 2


def test_format_fuzz_report_json() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 2,
        "findings": [{"path": "/admin", "status_code": 200, "error": None}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    output = format_fuzz_report_json(data)
    assert "example.com" in output
    assert "findings" in output
    assert "admin" in output


def test_format_fuzz_report_markdown() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 2,
        "findings": [{"path": "/admin", "status_code": 200, "error": None}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    output = format_fuzz_report_markdown(data)
    assert "# ethscan HTTP Fuzz Report" in output
    assert "example.com" in output
    assert "## Findings" in output
    assert "## All Results" in output
    assert "/admin" in output
    assert "200" in output


def test_format_fuzz_report_markdown_no_findings() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
    }
    output = format_fuzz_report_markdown(data)
    assert "# ethscan HTTP Fuzz Report" in output
    assert "Findings:** 0" in output
    assert "## Findings" not in output  # No findings section when empty
    assert "## All Results" in output

def test_format_fuzz_report_csv() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 2,
        "findings": [{"path": "/admin", "status_code": 200, "error": None}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "base_url", "path", "status_code", "error", "is_finding"]
    assert reader[1] == ["https://example.com", "https://example.com", "/admin", "200", "", "true"]
    assert reader[2] == ["https://example.com", "https://example.com", "/login", "404", "", "false"]


def test_format_fuzz_report_csv_renders_findings_section() -> None:
    """CSV renders the findings section that Markdown and JSON both render.

    The Markdown report lists every non-404 result under a "## Findings"
    heading. The CSV formatter used to omit that section entirely, silently
    dropping the findings a reader could get from any other format. It now
    emits a findings block mirroring the Markdown section.
    """
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 3,
        "findings": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/config", "status_code": 403, "error": None},
        ],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/config", "status_code": 403, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # The findings section is a blank line, a header row, then one row per
    # finding, appended after the all_results rows.
    assert ["finding_path", "finding_status_code"] in reader
    assert ["/admin", "200"] in reader
    assert ["/config", "403"] in reader
    # A 404 result is not a finding.
    assert ["/login", "200"] not in reader
    assert ["/login", "403"] not in reader


def test_format_fuzz_report_csv_no_findings_section_when_empty() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert ["finding_path", "finding_status_code"] not in reader


def test_format_fuzz_report_csv_empty() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 0,
        "findings": [],
        "all_results": [],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0] == ["target", "base_url", "path", "status_code", "error", "is_finding"]


def test_format_fuzz_report_csv_error_escaping() -> None:
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [
            {"path": "/a,b", "status_code": None, "error": 'connection "refused"'},
        ],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][2] == "/a,b"
    assert reader[1][4] == 'connection "refused"'
    assert reader[1][3] == ""
    assert reader[1][5] == "false"


def test_run_fuzz_workers_single() -> None:
    """Test run_fuzz with default single worker."""
    results = run_fuzz("http://nonexistent.invalid.domain.tld", wordlist=["/admin", "/login", "/test"], timeout=1.0, workers=1)
    assert results["paths_tested"] == 3
    assert len(cast("list[dict[str, object]]", results["all_results"])) == 3
    # Results should be in original order
    paths = [cast("str", r["path"]) for r in cast("list[dict[str, object]]", results["all_results"])]
    assert paths == ["/admin", "/login", "/test"]


def test_run_fuzz_workers_multiple() -> None:
    """Test run_fuzz with multiple workers."""
    results = run_fuzz("http://nonexistent.invalid.domain.tld", wordlist=["/admin", "/login", "/test"], timeout=1.0, workers=3)
    assert results["paths_tested"] == 3
    assert len(cast("list[dict[str, object]]", results["all_results"])) == 3
    # Results should be in original order despite concurrent execution
    paths = [cast("str", r["path"]) for r in cast("list[dict[str, object]]", results["all_results"])]
    assert paths == ["/admin", "/login", "/test"]


def test_run_fuzz_workers_maintains_order() -> None:
    """Test that results maintain original path order regardless of completion order."""
    # Use a larger wordlist to increase chance of out-of-order completion
    paths = [f"/path{i}" for i in range(20)]
    results = run_fuzz("http://nonexistent.invalid.domain.tld", wordlist=paths, timeout=1.0, workers=10)
    assert results["paths_tested"] == 20
    assert len(cast("list[dict[str, object]]", results["all_results"])) == 20
    result_paths = [cast("str", r["path"]) for r in cast("list[dict[str, object]]", results["all_results"])]
    assert result_paths == paths  # Order preserved


def test_run_fuzz_duplicate_paths_preserve_input_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Duplicate paths must not be reordered by the result ordering.

    Regression: results were sorted with a path -> last-index map, so a repeated
    path took the index of its final occurrence and unrelated entries moved
    before it (["/a", "/b", "/a", "/c"] came back as ["/b", "/a", "/a", "/c"]).
    Results are now collected by submission index, so input order (including
    duplicates) is preserved even under concurrency.
    """
    wordlist = ["/a", "/b", "/a", "/c"]

    def fake_fuzz_path(
        base_url: str, path: str, timeout: float = 5.0
    ) -> dict[str, Any]:
        return {"path": path, "status_code": 200 if path == "/b" else 404, "error": None}

    monkeypatch.setitem(run_fuzz.__globals__, "fuzz_path", fake_fuzz_path)
    results = run_fuzz("https://example.test", wordlist=wordlist, workers=4)
    paths = [cast("str", r["path"]) for r in cast("list[dict[str, object]]", results["all_results"])]
    assert paths == wordlist
    findings = cast("list[dict[str, object]]", results["findings"])
    assert [r["path"] for r in findings] == ["/b"]


def test_run_fuzz_workers_zero_defaults_to_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that workers=0 is treated as 1 (no concurrency)."""
    # Mock fuzz_path to track calls
    call_count = {"count": 0}

    def mock_fuzz_path(base_url: str, path: str, timeout: float) -> dict[str, Any]:
        call_count["count"] += 1
        return {"path": path, "status_code": 404, "error": None}

    with patch("ethscan.fuzz.fuzz_path", side_effect=mock_fuzz_path):
        run_fuzz("https://example.com", wordlist=["/a", "/b"], workers=0)

    # Should still process all paths (sequentially)
    assert call_count["count"] == 2


def test_run_fuzz_workers_negative_defaults_to_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that negative workers is treated as 1."""
    call_count = {"count": 0}

    def mock_fuzz_path(base_url: str, path: str, timeout: float) -> dict[str, Any]:
        call_count["count"] += 1
        return {"path": path, "status_code": 404, "error": None}

    with patch("ethscan.fuzz.fuzz_path", side_effect=mock_fuzz_path):
        run_fuzz("https://example.com", wordlist=["/a", "/b"], workers=-5)

    assert call_count["count"] == 2


def test_run_fuzz_workers_actually_concurrent() -> None:
    """Test that workers>1 dispatches fuzz_path calls to multiple threads."""
    seen_threads = []

    def mock_fuzz_path(base_url: str, path: str, timeout: float) -> dict[str, Any]:
        seen_threads.append(threading.get_ident())
        time.sleep(0.02)
        return {"path": path, "status_code": 404, "error": None}

    with patch("ethscan.fuzz.fuzz_path", side_effect=mock_fuzz_path):
        run_fuzz("https://example.com", wordlist=[f"/p{i}" for i in range(10)], workers=4)

    # With >1 worker the ThreadPoolExecutor must exercise more than one thread.
    assert len(set(seen_threads)) >= 2


def test_run_fuzz_workers_single_is_sequential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that workers<=1 executes fuzz_path on a single thread (no pool)."""
    seen_threads = []

    def mock_fuzz_path(base_url: str, path: str, timeout: float) -> dict[str, Any]:
        seen_threads.append(threading.get_ident())
        return {"path": path, "status_code": 404, "error": None}

    with patch("ethscan.fuzz.fuzz_path", side_effect=mock_fuzz_path):
        run_fuzz("https://example.com", wordlist=[f"/p{i}" for i in range(5)], workers=1)

    # Sequential branch must use exactly one thread.
    assert len(set(seen_threads)) == 1


def test_fuzz_path_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeResp:
        status = 200

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> Literal[False]:
            return False

    monkeypatch.setattr(
        "ethscan.fuzz.urllib.request.urlopen",
        lambda request, timeout=None: _FakeResp(),
    )
    result = fuzz_path("https://example.com", "/admin", timeout=1.0)
    assert result == {"path": "/admin", "status_code": 200, "error": None}


@pytest.mark.parametrize(
    "base_url,expected",
    (
        ("http://u:p@example.com", "http://example.com/admin"),
        ("http://u:p@2001:db8::1:8080", "http://[2001:db8::1]:8080/admin"),
        ("http://u@[2001:db8::1]:8080", "http://[2001:db8::1]:8080/admin"),
    ),
)
def test_fuzz_path_strips_userinfo_and_brackets_ipv6(
    monkeypatch: pytest.MonkeyPatch, base_url: str, expected: str
) -> None:
    """The fuzz request must not carry credentials or an unbracketed literal."""
    captured = []

    class _FakeResp:
        status = 200

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> Literal[False]:
            return False

    def fake_urlopen(request: Any, timeout: float | None = None) -> _FakeResp:
        captured.append(request.full_url)
        return _FakeResp()

    monkeypatch.setattr("ethscan.fuzz.urllib.request.urlopen", fake_urlopen)
    result = fuzz_path(base_url, "/admin", timeout=1.0)
    assert result == {"path": "/admin", "status_code": 200, "error": None}
    assert captured == [expected]


def test_run_fuzz_classifies_server_errors_and_rate_limits_not_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """5xx responses and 429 are not findings; 401/403 still indicate presence."""
    import urllib.error
    from email.message import Message

    hdrs = cast(Message, {})
    responses = {
        "/ok": (200, None),
        "/forbidden": urllib.error.HTTPError("https://example.com/forbidden", 403, "Forbidden", hdrs, None),
        "/unauthorized": urllib.error.HTTPError("https://example.com/unauthorized", 401, "Unauthorized", hdrs, None),
        "/broken": urllib.error.HTTPError("https://example.com/broken", 500, "Server Error", hdrs, None),
        "/badgw": urllib.error.HTTPError("https://example.com/badgw", 502, "Bad Gateway", hdrs, None),
        "/limited": urllib.error.HTTPError("https://example.com/limited", 429, "Too Many", hdrs, None),
        "/missing": urllib.error.HTTPError("https://example.com/missing", 404, "Not Found", hdrs, None),
        "/err": OSError("conn refused"),
    }

    class _FakeResp:
        def __init__(self, code: int) -> None:
            self.status = code

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *a: Any) -> Literal[False]:
            return False

    def fake_urlopen(
        req: Any, timeout: float | None = None
    ) -> _FakeResp:
        path = req.full_url.replace("https://example.com", "")
        r = responses[path]
        if isinstance(r, Exception):
            raise r
        return _FakeResp(cast(tuple[int, None], r)[0])

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    data = run_fuzz("https://example.com", wordlist=list(responses.keys()), timeout=1.0)

    findings = cast(list[dict[str, object]], data["findings"])
    finding_pairs = [(f["path"], f["status_code"]) for f in findings]
    assert ("/ok", 200) in finding_pairs
    assert ("/forbidden", 403) in finding_pairs
    assert ("/unauthorized", 401) in finding_pairs
    assert ("/broken", 500) not in finding_pairs
    assert ("/badgw", 502) not in finding_pairs
    assert ("/limited", 429) not in finding_pairs
    assert ("/missing", 404) not in finding_pairs
    # transport error has no status code and is not a finding
    assert not any(f["path"] == "/err" for f in findings)

    json_out = format_fuzz_report_json(data)
    assert '"path": "/broken"' in json_out  # still reported in all_results
    md_out = format_fuzz_report_markdown(data)
    assert "Findings:** 3" in md_out
    csv_out = format_fuzz_report_csv(data)
    rows = list(csv.reader(io.StringIO(csv_out)))
    assert ["/broken", "500"] not in rows  # not in findings section
    # is_finding column for /broken and /limited must be false
    data_rows = [r for r in rows if len(r) == 6 and r[0] == "https://example.com"]
    by_path = {r[2]: r[5] for r in data_rows}
    assert by_path["/ok"] == "true"
    assert by_path["/forbidden"] == "true"
    assert by_path["/unauthorized"] == "true"
    assert by_path["/broken"] == "false"
    assert by_path["/limited"] == "false"
    assert by_path["/missing"] == "false"
    assert by_path["/err"] == "false"


# ---------------------------------------------------------------------------
# Coverage for defensive code paths in formatters and helpers
# ---------------------------------------------------------------------------


def test_normalize_base_url_host_guard() -> None:
    """Cover line 68: defensive guard when parsed hostname is empty."""
    from ethscan.target import TargetSpecError
    from ethscan.fuzz import _normalize_base_url

    # "https://" passes check_target_host (empty host is allowed)
    # but parse_url returns hostname=None, netloc='' which triggers the guard
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_base_url("https://")
    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_base_url("http://")


def test_run_fuzz_rejects_empty_host_with_port() -> None:
    """An empty host with a port is unusable, not a valid base URL."""
    from ethscan.fuzz import run_fuzz
    from ethscan.target import TargetSpecError

    for target in (":6379", "https://:6379", "http://:80/x", "https://user@:6379"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            run_fuzz(target, wordlist=["/ok"], timeout=1.0)


def test_run_fuzz_default_wordlist() -> None:
    """Cover line 151: default wordlist is used when wordlist is None."""
    results = run_fuzz("http://nonexistent.invalid.domain.tld", wordlist=None, timeout=1.0)
    assert results["paths_tested"] == len(DEFAULT_WORDLIST)
    paths = [cast("str", r["path"]) for r in cast("list[dict[str, object]]", results["all_results"])]
    assert paths == DEFAULT_WORDLIST


def test_format_fuzz_report_markdown_non_dict_data() -> None:
    """Cover lines 201-202: non-dict data returns minimal report."""
    output = format_fuzz_report_markdown(cast(Any, "not-a-dict"))
    assert "# ethscan HTTP Fuzz Report" in output
    assert "*No structured report data.*" in output


def test_format_fuzz_report_markdown_non_list_findings() -> None:
    """Cover line 208: non-list findings is replaced with empty list."""
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": "not-a-list",
        "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
    }
    output = format_fuzz_report_markdown(data)
    assert "# ethscan HTTP Fuzz Report" in output
    assert "Findings:** 0" in output


def test_format_fuzz_report_markdown_skips_non_dict_finding() -> None:
    """Cover line 218: non-dict finding is skipped."""
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [
            {"path": "/admin", "status_code": 200, "error": None},
            "not-a-dict",
            123,
        ],
        "all_results": [],
    }
    output = format_fuzz_report_markdown(data)
    assert "/admin" in output
    assert "200" in output


def test_format_fuzz_report_markdown_skips_non_dict_all_result() -> None:
    """Cover line 231: non-dict all_result is skipped."""
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [
            {"path": "/admin", "status_code": 404, "error": None},
            "not-a-dict",
            123,
        ],
    }
    output = format_fuzz_report_markdown(data)
    assert "/admin" in output


def test_format_fuzz_report_csv_non_list_findings() -> None:
    """Cover line 247: non-list findings is replaced with empty list."""
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": "not-a-list",
        "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # Should have header + 1 data row (no findings section)
    assert reader[0] == ["target", "base_url", "path", "status_code", "error", "is_finding"]


def test_format_fuzz_report_csv_non_list_all_results() -> None:
    """Cover line 251: non-list all_results is replaced with empty list."""
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": "not-a-list",
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # Should have header only
    assert reader == [["target", "base_url", "path", "status_code", "error", "is_finding"]]


def test_format_fuzz_report_csv_skips_non_dict_all_result() -> None:
    """Cover line 254: non-dict all_result is skipped."""
    data = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [
            {"path": "/admin", "status_code": 404, "error": None},
            "not-a-dict",
            123,
        ],
    }
    output = format_fuzz_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # Should have header + 1 data row
    assert len(reader) == 2
    assert reader[1][2] == "/admin"
