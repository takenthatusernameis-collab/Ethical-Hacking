"""Tests for the ethscan s3 module."""
from __future__ import annotations

import http.client
import json
import socket
import urllib.error
from typing import Any, cast
import pytest

from ethscan.s3 import (
    DEFAULT_BUCKET_NAMES,
    DEFAULT_MAX_WORKERS,
    DEFAULT_REGION,
    DEFAULT_TIMEOUT,
    MAX_WORKERS,
    S3_REGIONS,
    _bucket_name_problem,
    _build_bucket_candidates,
    _build_s3_url,
    _normalize_target,
    _resolve_s3_endpoint,
    check_bucket_public,
    format_s3_report_csv,
    format_s3_report_json,
    format_s3_report_markdown,
    run_s3,
)

# ---------------------------------------------------------------------------
# Fake HTTP response helpers
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, status: int, body: bytes = b"<?xml>contents</xml>") -> None:
        self._status = status
        self._body = body

    def getcode(self) -> int:
        return self._status

    def read(self, n: int | None = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]

    def __enter__(self) -> Any:
        return self

    def __exit__(self, *args: Any) -> Any:
        return False


def _mock_dns(resolved: str | None = "1.2.3.4") -> Any:
    return lambda bucket_name, region, timeout=5.0: resolved


# ---------------------------------------------------------------------------
# _normalize_target
# ---------------------------------------------------------------------------


def test_normalize_target_bare_domain() -> None:
    assert _normalize_target("example.com") == "example.com"


def test_normalize_target_uppercase() -> None:
    assert _normalize_target("Example.COM") == "example.com"


def test_normalize_target_https_url() -> None:
    assert _normalize_target("https://example.com/path") == "example.com"


def test_normalize_target_http_url_with_port() -> None:
    assert _normalize_target("http://example.com:8080/path") == "example.com"


def test_normalize_target_strips_whitespace() -> None:
    assert _normalize_target("  example.com  ") == "example.com"


def test_normalize_target_empty() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _normalize_target("")


def test_normalize_target_ipv6_url() -> None:
    assert _normalize_target("https://[::1]/path") == "::1"
    assert _normalize_target("http://[fd00::1]:8443/path") == "fd00::1"


# ---------------------------------------------------------------------------
# _build_s3_url
# ---------------------------------------------------------------------------


def test_build_s3_url_us_east_1() -> None:
    assert _build_s3_url("mybucket", "us-east-1") == "https://mybucket.s3.amazonaws.com/"


def test_build_s3_url_other_region() -> None:
    assert (
        _build_s3_url("mybucket", "eu-west-1")
        == "https://mybucket.s3.eu-west-1.amazonaws.com/"
    )


def test_build_s3_url_empty_region() -> None:
    assert _build_s3_url("mybucket", "") == "https://mybucket.s3.amazonaws.com/"


# ---------------------------------------------------------------------------
# _build_bucket_candidates
# ---------------------------------------------------------------------------


def test_build_candidates_basic() -> None:
    candidates = _build_bucket_candidates("example.com")
    assert "example-com" in candidates
    assert "example" in candidates
    assert "example.com" in candidates
    assert len(candidates) > 3


def test_build_candidates_strips_www() -> None:
    candidates = _build_bucket_candidates("www.example.com")
    assert "example-com" in candidates
    assert candidates[0] == "example-com"


def test_build_candidates_dedup_case_insensitive() -> None:
    candidates = _build_bucket_candidates("example.com", wordlist=["example-com"])
    lower = [c.lower() for c in candidates]
    assert lower.count("example-com") == 1


def test_build_candidates_with_wordlist() -> None:
    candidates = _build_bucket_candidates("example.com", wordlist=["backups", "dev"])
    assert "backups" in candidates
    assert "backups-example-com" in candidates
    assert "example-com-backups" in candidates


def test_build_candidates_wordlist_strips_empty() -> None:
    candidates = _build_bucket_candidates("example.com", wordlist=["", "  ", "dev"])
    assert candidates == _build_bucket_candidates("example.com", wordlist=["dev"])


def test_build_candidates_empty_target() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        _build_bucket_candidates("", None)


def test_build_candidates_default_names_present() -> None:
    candidates = _build_bucket_candidates("example.com")
    for word in DEFAULT_BUCKET_NAMES:
        assert f"example-com-{word}" in candidates


# ---------------------------------------------------------------------------
# _resolve_s3_endpoint
# ---------------------------------------------------------------------------


def test_resolve_s3_endpoint_success(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(*args: Any, **kwargs: Any) -> Any:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("9.9.9.9", 0))
        ]

    monkeypatch.setattr("ethscan.s3.socket.getaddrinfo", fake_getaddrinfo)
    result = _resolve_s3_endpoint("mybucket", "us-east-1", timeout=1.0)
    assert result == "9.9.9.9"


def test_resolve_s3_endpoint_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("resolution failed")

    monkeypatch.setattr("ethscan.s3.socket.getaddrinfo", _raise)
    result = _resolve_s3_endpoint("mybucket", "us-east-1", timeout=1.0)
    assert result is None


def test_resolve_s3_endpoint_empty_infos_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty getaddrinfo result (no addresses) is a failed lookup, not a crash."""
    monkeypatch.setattr("ethscan.s3.socket.getaddrinfo", lambda *args, **kwargs: [])
    assert _resolve_s3_endpoint("mybucket", "us-east-1", timeout=1.0) is None


# ---------------------------------------------------------------------------
# _bucket_name_problem
# ---------------------------------------------------------------------------


def test_bucket_name_problem_accepts_valid_names() -> None:
    assert _bucket_name_problem("mybucket") is None
    assert _bucket_name_problem("example-com") is None
    assert _bucket_name_problem("example.com") is None
    assert _bucket_name_problem("a1-b2") is None
    assert _bucket_name_problem("ab1") is None


def test_bucket_name_problem_rejects_invalid_names() -> None:
    assert _bucket_name_problem("ab") is not None
    assert _bucket_name_problem("a" * 64) is not None
    assert _bucket_name_problem("MyBucket") is not None
    assert _bucket_name_problem("::1") is not None
    assert _bucket_name_problem("fd00::1") is not None
    assert _bucket_name_problem("my_bucket") is not None
    assert _bucket_name_problem("-bucket") is not None
    assert _bucket_name_problem("bucket-") is not None
    assert _bucket_name_problem("my..bucket") is not None
    assert _bucket_name_problem("192.168.5.4") is not None


# ---------------------------------------------------------------------------
# check_bucket_public
# ---------------------------------------------------------------------------


def test_check_bucket_public_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))
    monkeypatch.setattr(
        "ethscan.s3.urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(200),
    )
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["bucket"] == "mybucket"
    assert result["region"] == "us-east-1"
    assert result["dns_resolved"] == "1.2.3.4"
    assert result["status_code"] == 200
    assert result["exists"] is True
    assert result["public"] is True
    assert result["error"] is None


def test_check_bucket_public_403(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        err = urllib.error.HTTPError("https://x", 403, "Forbidden", cast(Any, {}), None)
        err.close()
        raise err

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 403
    assert result["exists"] is True
    assert result["public"] is False


def test_check_bucket_public_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        err = urllib.error.HTTPError("https://x", 404, "Not Found", cast(Any, {}), None)
        err.close()
        raise err

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 404
    assert result["exists"] is False
    assert result["public"] is False


def test_check_bucket_public_400(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        err = urllib.error.HTTPError("https://x", 400, "Bad Request", cast(Any, {}), None)
        err.close()
        raise err

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 400
    assert result["exists"] is False
    assert result["error"] == "Invalid bucket name or request"


def test_check_bucket_public_url_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns(None))

    def _raise(req: Any, timeout: Any=None) -> Any:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["exists"] is False
    assert result["public"] is False
    assert result["error"] is not None


def test_check_bucket_public_urlopen_unexpected_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """urlopen succeeding with a non-2xx, non-403 status is a failed probe."""
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))
    monkeypatch.setattr(
        "ethscan.s3.urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(301),
    )
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 301
    assert result["exists"] is False
    assert result["public"] is False
    assert result["error"] == "Unexpected HTTP status 301"


def test_check_bucket_public_httperror_server_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        err = urllib.error.HTTPError(
            "https://x", 500, "Internal Server Error", cast(Any, {}), None
        )
        err.close()
        raise err

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 500
    assert result["exists"] is False
    assert result["public"] is False
    assert result["error"] == "Server error: HTTP 500"


def test_check_bucket_public_httperror_unexpected_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        err = urllib.error.HTTPError(
            "https://x", 401, "Unauthorized", cast(Any, {}), None
        )
        err.close()
        raise err

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 401
    assert result["exists"] is False
    assert result["public"] is False
    assert result["error"] == "Unexpected HTTP status 401"


def test_check_bucket_public_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        raise socket.timeout("timed out")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["exists"] is False
    assert result["public"] is False
    assert result["error"] is not None


def test_check_bucket_public_transport_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    # A transport failure of a type the guard does not name is a failed
    # probe, not a crash.
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise(req: Any, timeout: Any=None) -> Any:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["exists"] is False
    assert result["public"] is False
    assert "hostile transport" in cast(str, result["error"])


def test_check_bucket_public_url_and_region_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns(None))
    monkeypatch.setattr(
        "ethscan.s3.urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(200),
    )
    result = check_bucket_public("mybucket", "eu-west-1", 1.0)
    assert result["url"] == "https://mybucket.s3.eu-west-1.amazonaws.com/"
    assert result["region"] == "eu-west-1"


def test_check_bucket_public_invalid_bucket_name_is_not_requested(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name that cannot be an S3 bucket name is reported, not requested."""

    def _no_request(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no request may be sent for an invalid name")

    def _no_dns(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no DNS lookup may be sent for an invalid name")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _no_request)
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _no_dns)

    result = check_bucket_public("::1", "us-east-1", 1.0)
    assert result["error"] == (
        "Invalid bucket name: contains characters that are not allowed "
        "in a bucket name"
    )
    assert result["dns_resolved"] is None
    assert result["status_code"] is None
    assert result["exists"] is False
    assert result["public"] is False
    assert result["url"] == "https://::1.s3.amazonaws.com/"


def test_check_bucket_public_invalid_url_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """``http.client.InvalidURL`` is a probe failure, not a crash."""
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns(None))

    def _raise(req: Any, timeout: Any=None) -> Any:
        raise http.client.InvalidURL("nonnumeric port: '1.s3.amazonaws.com'")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["error"] == "nonnumeric port: '1.s3.amazonaws.com'"
    assert result["status_code"] is None
    assert result["exists"] is False
    assert result["public"] is False


# ---------------------------------------------------------------------------
# run_s3
# ---------------------------------------------------------------------------


def _make_check_result(bucket: Any, region: Any, exists: Any=False, public: Any=False, status: Any=404, error: Any=None) -> Any:
    return {
        "bucket": bucket,
        "region": region,
        "url": _build_s3_url(bucket, region),
        "dns_resolved": "1.2.3.4" if exists else None,
        "status_code": status,
        "exists": exists,
        "public": public,
        "error": error,
    }


def test_run_s3_default_region(monkeypatch: pytest.MonkeyPatch) -> None:
    probed_regions = set()

    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        probed_regions.add(region)
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", timeout=1.0, max_workers=5)
    assert results["region"] == "us-east-1"
    assert results["regions_checked"] == ["us-east-1"]
    assert probed_regions == {"us-east-1"}
    assert cast(int, results["candidates_tested"]) > 0
    assert results["public_buckets"] == []
    assert results["existing_buckets"] == []
    assert results["private_buckets"] == []
    assert results["wordlist_used"] is False


def test_run_s3_detects_public_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        if bucket_name == "example-com":
            return _make_check_result(bucket_name, region, exists=True, public=True, status=200)
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", timeout=1.0, max_workers=5)
    public_buckets = cast(list[dict[str, Any]], results["public_buckets"])
    existing_buckets = cast(list[dict[str, Any]], results["existing_buckets"])
    assert len(public_buckets) == 1
    assert public_buckets[0]["bucket"] == "example-com"
    assert public_buckets[0]["public"] is True
    assert len(existing_buckets) == 1


def test_run_s3_detects_private_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        if bucket_name == "example-com":
            return _make_check_result(bucket_name, region, exists=True, public=False, status=403)
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", timeout=1.0, max_workers=5)
    private_buckets = cast(list[dict[str, Any]], results["private_buckets"])
    public_buckets = cast(list[dict[str, Any]], results["public_buckets"])
    assert len(private_buckets) == 1
    assert private_buckets[0]["bucket"] == "example-com"
    assert private_buckets[0]["public"] is False
    assert len(public_buckets) == 0


def test_run_s3_with_wordlist(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        captured[bucket_name] = region
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3(
        "example.com", wordlist=["mybucket"], timeout=1.0, max_workers=5
    )
    assert results["wordlist_used"] is True
    assert "mybucket" in captured
    assert "mybucket-example-com" in captured
    assert "example-com-mybucket" in captured


def test_run_s3_region_all(monkeypatch: pytest.MonkeyPatch) -> None:
    probed = []

    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        probed.append(region)
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", region="all", timeout=1.0, max_workers=10)
    assert results["region"] == "all"
    assert results["regions_checked"] == S3_REGIONS
    candidates = cast(int, results["candidates_tested"])
    assert len(probed) == candidates * len(S3_REGIONS)
    notes = cast(list[Any], results["notes"])
    assert "Checked" in cast(str, notes[0])


def test_run_s3_empty_target() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    with pytest.raises(TargetSpecError, match="Could not parse host from target"):
        run_s3("", timeout=1.0, max_workers=5)


def test_run_s3_results_sorted(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        return _make_check_result(bucket_name, region, exists=True, public=True, status=200)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", timeout=1.0, max_workers=2)
    buckets = [cast(dict[str, Any], r)["bucket"] for r in cast(list[Any], results["results"])]
    assert buckets == sorted(buckets)


def test_run_s3_passes_timeout_and_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        captured["timeout"] = timeout
        captured["workers"] = None
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", timeout=3.0, max_workers=7, region="us-east-1")
    assert captured["timeout"] == 3.0
    assert results["timeout"] == 3.0
    assert results["workers"] == 7


def test_run_s3_region_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = set()

    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        captured.add(region)
        return _make_check_result(bucket_name, region, exists=False, status=404)

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    run_s3("example.com", region="US-WEST-2", timeout=1.0, max_workers=3)
    assert "us-west-2" in captured


def test_run_s3_ipv6_target_reports_invalid_bucket_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bracketed IPv6 target must not crash the command."""

    def _no_request(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no request may be sent for an invalid name")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _no_request)

    results = run_s3("[::1]:443", timeout=1.0, max_workers=5)
    assert results["domain"] == "::1"
    assert cast(int, results["candidates_tested"]) > 0
    assert results["results"]
    assert results["public_buckets"] == []
    assert results["private_buckets"] == []
    assert results["existing_buckets"] == []
    for entry in cast(list[dict[str, Any]], results["results"]):
        assert cast(str, entry["error"]).startswith("Invalid bucket name")
        assert entry["exists"] is False
        assert entry["public"] is False
    assert any(
        "None of the" in cast(str, note) and "valid S3 bucket name" in cast(str, note)
        for note in cast(list[Any], results["notes"])
    )


def test_run_s3_probe_exception_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing probe must not abort the report of the other probes."""

    def mock_check(bucket_name: Any, region: Any=DEFAULT_REGION, timeout: Any=5.0) -> Any:
        raise RuntimeError("probe exploded")

    monkeypatch.setattr("ethscan.s3.check_bucket_public", mock_check)

    results = run_s3("example.com", timeout=1.0, max_workers=5)
    assert results["results"]
    for entry in cast(list[dict[str, Any]], results["results"]):
        assert entry["error"] == "RuntimeError: probe exploded"
        assert entry["exists"] is False
        assert entry["public"] is False
    assert results["public_buckets"] == []


def test_run_s3_invalid_url_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A malformed endpoint URL is reported per probe, not raised."""
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns(None))

    def _raise(req: Any, timeout: Any=None) -> Any:
        raise http.client.InvalidURL("URL can't contain control characters.")

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise)

    results = run_s3("example.com", region="a b", timeout=1.0, max_workers=5)
    assert results["results"]
    for entry in cast(list[dict[str, Any]], results["results"]):
        assert entry["error"] == "URL can't contain control characters."
        assert entry["exists"] is False
        assert entry["public"] is False


# ---------------------------------------------------------------------------
# JSON formatter
# ---------------------------------------------------------------------------


def test_format_s3_report_json_basic() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 3,
        "regions_checked": ["us-east-1"],
        "results": [],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": ["sample note"],
    }
    output = format_s3_report_json(data)
    parsed = json.loads(output)
    assert parsed["target"] == "example.com"
    assert parsed["candidates_tested"] == 3
    assert parsed["public_buckets"] == []
    assert parsed["notes"] == ["sample note"]


def test_format_s3_report_json_with_public_bucket() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 1,
        "regions_checked": ["us-east-1"],
        "results": [
            _make_check_result("example-com", "us-east-1", exists=True, public=True, status=200)
        ],
        "public_buckets": [
            _make_check_result("example-com", "us-east-1", exists=True, public=True, status=200)
        ],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_json(data)
    parsed = json.loads(output)
    assert parsed["public_buckets"][0]["bucket"] == "example-com"
    assert parsed["public_buckets"][0]["public"] is True


# ---------------------------------------------------------------------------
# Markdown formatter
# ---------------------------------------------------------------------------


def test_format_s3_report_markdown_full() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": True,
        "candidates_tested": 2,
        "regions_checked": ["us-east-1"],
        "results": [
            _make_check_result("example-com", "us-east-1", exists=True, public=True, status=200),
            _make_check_result("dev-example-com", "us-east-1", exists=True, public=False, status=403),
        ],
        "public_buckets": [
            _make_check_result("example-com", "us-east-1", exists=True, public=True, status=200)
        ],
        "private_buckets": [
            _make_check_result("dev-example-com", "us-east-1", exists=True, public=False, status=403)
        ],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "S3 Bucket Enumeration Report" in output
    assert "**Target:** example.com" in output
    assert "**Region:** us-east-1" in output
    assert "**Public Buckets:** 1" in output
    assert "**Private Buckets:** 1" in output
    assert "## Public Buckets (Accessible)" in output
    assert "example-com" in output
    assert "## All Bucket Results" in output
    assert "**Existing Buckets:** 0" in output or "Existing Buckets" in output


def test_format_s3_report_markdown_no_public() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 1,
        "regions_checked": ["us-east-1"],
        "results": [
            _make_check_result("example-com", "us-east-1", exists=False, status=404)
        ],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "**Public Buckets:** 0" in output
    assert "No publicly accessible buckets found" in output


def test_format_s3_report_markdown_no_results() -> None:
    data = {
        "target": "",
        "domain": "",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": [],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": ["No bucket candidates could be derived from the target."],
    }
    output = format_s3_report_markdown(data)
    assert "No buckets were tested" in output
    assert "No bucket candidates could be derived" in output


def test_format_s3_report_markdown_pipe_escaping() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 1,
        "regions_checked": ["us-east-1"],
        "results": [
            {
                "bucket": "weird|bucket",
                "region": "us-east-1",
                "url": "https://weird|bucket.s3.amazonaws.com/",
                "dns_resolved": None,
                "status_code": 404,
                "exists": False,
                "public": False,
                "error": "pipe|error|msg",
            }
        ],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "weird\\|bucket" in output
    assert "pipe\\|error\\|msg" in output


def test_format_s3_report_markdown_all_regions() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "all",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 1,
        "regions_checked": S3_REGIONS,
        "results": [],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": ["Checked 20 regions for each of 1 bucket candidates."],
    }
    output = format_s3_report_markdown(data)
    assert "**Region:** all" in output
    assert ", ".join(S3_REGIONS) in output
    assert "Checked 20 regions" in output


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_s3_report_csv_basic() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 2,
        "regions_checked": ["us-east-1"],
        "results": [
            _make_check_result("example-com", "us-east-1", exists=True, public=True, status=200),
            _make_check_result("dev-example-com", "us-east-1", exists=True, public=False, status=403),
        ],
        "public_buckets": [
            _make_check_result("example-com", "us-east-1", exists=True, public=True, status=200)
        ],
        "private_buckets": [
            _make_check_result("dev-example-com", "us-east-1", exists=True, public=False, status=403)
        ],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error"
    assert "example-com" in lines[1]
    assert "200" in lines[1]
    assert "True" in lines[1]  # public
    assert "403" in lines[2]
    assert "False" in lines[2]  # public


def test_format_s3_report_csv_empty() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": ["us-east-1"],
        "results": [],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error"


def test_format_s3_report_csv_missing_optional_fields() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 1,
        "regions_checked": ["us-east-1"],
        "results": [
            {
                "bucket": "example-com",
                "region": "us-east-1",
                # missing dns_resolved, url, status_code, exists, public, error
            }
        ],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)

    lines = output.strip().split("\n")
    assert "example-com" in lines[1]
    # 4 empty optional fields (status_code, exists, public, error) = 4 trailing commas
    assert ",,,," in lines[1]


def test_format_s3_report_csv_pipe_escaping() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 1,
        "regions_checked": ["us-east-1"],
        "results": [
            {
                "bucket": "weird|bucket",
                "region": "us-east-1",
                "url": "https://weird|bucket.s3.amazonaws.com/",
                "dns_resolved": None,
                "status_code": 404,
                "exists": False,
                "public": False,
                "error": "pipe|error|msg",
            }
        ],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)

    # With QUOTE_MINIMAL, pipe characters don't require quoting
    assert "weird|bucket" in output
    assert "pipe|error|msg" in output


def test_format_s3_report_csv_preserves_url_and_dns_resolved() -> None:
    """Every bucket probe row carries its URL and DNS resolution (no data loss)."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 2,
        "regions_checked": ["us-east-1"],
        "results": [
            {
                "bucket": "public-bucket",
                "region": "us-east-1",
                "url": "https://public-bucket.s3.amazonaws.com/",
                "dns_resolved": "1.2.3.4",
                "status_code": 200,
                "exists": True,
                "public": True,
                "error": None,
            },
            {
                "bucket": "missing-bucket",
                "region": "eu-west-1",
                "url": "https://missing-bucket.s3.eu-west-1.amazonaws.com/",
                "dns_resolved": None,
                "status_code": 404,
                "exists": False,
                "public": False,
                "error": "Connection reset",
            },
        ],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error"
    # Public bucket row: URL + DNS resolved preserved.
    assert "public-bucket" in lines[1]
    assert "https://public-bucket.s3.amazonaws.com/" in lines[1]
    assert "1.2.3.4" in lines[1]
    assert "True" in lines[1]  # exists
    assert "True" in lines[1]  # public
    # Missing bucket row: URL preserved, DNS resolved empty, error preserved.
    assert "missing-bucket" in lines[2]
    assert "https://missing-bucket.s3.eu-west-1.amazonaws.com/" in lines[2]
    assert "404" in lines[2]
    assert "False" in lines[2]  # exists
    assert "False" in lines[2]  # public
    assert "Connection reset" in lines[2]

def test_check_bucket_public_403_direct_response(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    class DummyResp:
        def __init__(self) -> None:
            self.code = 403
        def getcode(self) -> Any:
            return self.code
        def __enter__(self) -> Any:
            return self
        def __exit__(self, *a: Any) -> Any:
            return False

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", lambda req, timeout=None: DummyResp())
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 403
    assert result["exists"] is True
    assert result["public"] is False


def test_resolve_s3_endpoint_hostname_falsy_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.s3._build_s3_url", lambda *args, **kwargs: "https:///")
    assert _resolve_s3_endpoint("any-bucket", "us-east-1") is None


def test_resolve_s3_endpoint_setdefaulttimeout_none_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeSocket:
        AF_INET = socket.AF_INET
        SOCK_STREAM = socket.SOCK_STREAM
        IPPROTO_TCP = socket.IPPROTO_TCP
        gaierror = OSError
        herror = OSError

        def setdefaulttimeout(self, value: float) -> None:
            if value is None:
                raise OSError("setdefaulttimeout(None) failed")

        def getdefaulttimeout(self) -> float | None:
            return None

        def getaddrinfo(self, *args: Any, **kwargs: Any) -> Any:
            return [
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 0))
            ]

    monkeypatch.setattr("ethscan.s3.socket", _FakeSocket())
    assert _resolve_s3_endpoint("bucket", "us-east-1") == "1.2.3.4"


def test_resolve_s3_endpoint_restores_default_socket_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """_resolve_s3_endpoint restores the default socket timeout it temporarily set.

    The helper switches the process-wide default timeout for its own lookup and
    must restore it afterwards, so a later test does not inherit a 2s (or
    other) default timeout from this call.
    """

    class _RecordingSocket:
        AF_INET = socket.AF_INET
        SOCK_STREAM = socket.SOCK_STREAM
        IPPROTO_TCP = socket.IPPROTO_TCP
        gaierror = OSError
        herror = OSError

        def __init__(self) -> None:
            self.timeout_values: list[float | None] = []

        def setdefaulttimeout(self, value: float) -> None:
            self.timeout_values.append(value)

        def getdefaulttimeout(self) -> float | None:
            return 42.0

        def getaddrinfo(self, *args: Any, **kwargs: Any) -> Any:
            return [
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 0))
            ]

    fake = _RecordingSocket()
    monkeypatch.setattr("ethscan.s3.socket", fake)
    assert _resolve_s3_endpoint("bucket", "us-east-1") == "1.2.3.4"
    assert fake.timeout_values == [DEFAULT_TIMEOUT, 42.0]


# ---------------------------------------------------------------------------
# Formatter defensive-branch coverage (non-list / non-dict input)
# ---------------------------------------------------------------------------


def test_format_s3_report_markdown_regions_checked_not_list() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": "us-east-1",
        "results": [],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "**Regions Checked:**" in output


def test_format_s3_report_markdown_public_buckets_not_list() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": [],
        "public_buckets": "not-a-list",
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "No publicly accessible buckets found" in output


def test_format_s3_report_markdown_public_buckets_non_dict_entry() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": [],
        "public_buckets": ["not-a-dict"],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "| Bucket | Region | URL | DNS Resolved |" in output
    assert "| not-a-dict |" not in output


def test_format_s3_report_markdown_results_not_list() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": "not-a-list",
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "No buckets were tested" in output


def test_format_s3_report_markdown_results_non_dict_entry() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": ["not-a-dict"],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_markdown(data)
    assert "| Bucket | Region | Exists | Public | Status | DNS Resolved | Error |" in output
    assert "| not-a-dict |" not in output


def test_format_s3_report_markdown_notes_not_list() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": [],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": "not-a-list",
    }
    output = format_s3_report_markdown(data)
    assert "No buckets were tested" in output


def test_format_s3_report_csv_results_not_list() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": "not-a-list",
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)
    lines = output.strip().split("\n")
    assert lines[0] == "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error"
    assert len(lines) == 1


def test_format_s3_report_csv_results_non_dict_entry() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "region": "us-east-1",
        "timeout": 5.0,
        "workers": 20,
        "wordlist_used": False,
        "candidates_tested": 0,
        "regions_checked": [],
        "results": ["not-a-dict"],
        "public_buckets": [],
        "private_buckets": [],
        "existing_buckets": [],
        "notes": [],
    }
    output = format_s3_report_csv(data)
    lines = output.strip().split("\n")
    assert lines[0] == "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error"
    assert len(lines) == 1


def test_normalize_target_rejects_empty_target() -> None:
    import pytest

    from ethscan.target import TargetSpecError

    for bad in ("", "   ", "https://"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_target(bad)


def test_normalize_target_rejects_hostless_authority() -> None:
    """A target whose authority has a port/userinfo but no host is a usage error.

    ``urlparse`` returns an empty ``hostname`` for ``https://:8080`` and
    ``https://user@:8080``; the netloc is non-empty but is not a hostname. The
    normalizer must reject these instead of returning the raw netloc (which
    would leak the port and userinfo into the reported domain).
    """
    import pytest

    from ethscan.target import TargetSpecError

    for bad in ("https://:8080", ":8080", "https://user@:8080", "user@:8080"):
        with pytest.raises(TargetSpecError, match="Could not parse host from target"):
            _normalize_target(bad)


# ---------------------------------------------------------------------------
# Defensive-branch coverage for s3.py uncovered lines
# ---------------------------------------------------------------------------


def test_build_bucket_candidates_empty_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    """_build_bucket_candidates returns [] when _normalize_target returns empty string (line 211)."""
    monkeypatch.setattr("ethscan.s3._normalize_target", lambda target: "")
    result = _build_bucket_candidates("example.com")
    assert result == []


def test_run_s3_no_candidates_reports_effective_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty-candidates early return must report the coerced pool size, not raw input."""
    monkeypatch.setattr("ethscan.s3._normalize_target", lambda target: "")
    cases: list[tuple[object, int]] = [
        (None, DEFAULT_MAX_WORKERS),
        ("abc", DEFAULT_MAX_WORKERS),
        ([], DEFAULT_MAX_WORKERS),
        (float("nan"), DEFAULT_MAX_WORKERS),
        (0, 1),
        (-5, 1),
        (10**6, MAX_WORKERS),
        (3.5, 3),
        (True, 1),
    ]
    for raw, effective in cases:
        result = run_s3("example.com", max_workers=raw)  # type: ignore[arg-type]
        assert result["candidates_tested"] == 0, raw
        assert result["workers"] == effective, raw


def test_check_bucket_public_httperror_close_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """HTTPError.close() raising is caught and ignored (lines 312-313)."""
    monkeypatch.setattr("ethscan.s3._resolve_s3_endpoint", _mock_dns("1.2.3.4"))

    def _raise_httperror(req: Any, timeout: Any=None) -> Any:
        err = urllib.error.HTTPError("https://x", 403, "Forbidden", cast(Any, {}), None)

        def _bad_close() -> Any:
            raise RuntimeError("close failed")

        err.close = _bad_close  # type: ignore[method-assign]
        raise err

    monkeypatch.setattr("ethscan.s3.urllib.request.urlopen", _raise_httperror)
    result = check_bucket_public("mybucket", "us-east-1", 1.0)
    assert result["status_code"] == 403
    assert result["exists"] is True
    assert result["public"] is False
    assert result["error"] is None


def test_run_s3_no_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    """run_s3 returns early with note when _build_bucket_candidates returns [] (lines 367-368)."""
    monkeypatch.setattr("ethscan.s3._build_bucket_candidates", lambda target, wordlist=None: [])

    result = run_s3("example.com", timeout=1.0, max_workers=5)
    assert result["candidates_tested"] == 0
    assert result["results"] == []
    assert result["public_buckets"] == []
    assert result["private_buckets"] == []
    assert result["existing_buckets"] == []
    assert any(
        "No bucket candidates could be derived" in cast(str, note)
        for note in cast(list[Any], result["notes"])
    )


def test_format_s3_report_csv_data_not_dict() -> None:
    """format_s3_report_csv returns header only when data is not a dict (line 579)."""
    output = format_s3_report_csv("not-a-dict")  # type: ignore[arg-type]
    lines = output.strip().split("\n")
    assert lines[0] == "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error"
    assert len(lines) == 1
