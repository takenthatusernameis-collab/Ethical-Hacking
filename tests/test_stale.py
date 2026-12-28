"""Unit tests for the stale DNS detection module."""

import socket
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from ethscan.stale import (
    _normalize_domain,
    check_ip_reachable,
    check_tcp_connect,
    format_stale_report_csv,
    format_stale_report_json,
    format_stale_report_markdown,
    load_domains_from_file,
    resolve_a_records,
    resolve_aaaa_records,
    resolve_cname,
    resolve_domain_all,
    run_stale,
)


class TestNormalizeDomain:
    def test_bare_domain(self) -> None:
        assert _normalize_domain("example.com") == "example.com"

    def test_url_with_scheme(self) -> None:
        assert _normalize_domain("https://example.com/path") == "example.com"

    def test_url_without_scheme(self) -> None:
        assert _normalize_domain("example.com/path") == "example.com"

    def test_case_insensitive(self) -> None:
        assert _normalize_domain("EXAMPLE.COM") == "example.com"

    def test_whitespace(self) -> None:
        assert _normalize_domain("  example.com  ") == "example.com"

    def test_url_with_port_strips_port(self) -> None:
        assert _normalize_domain("http://example.com:8080") == "example.com"

    def test_ipv6_url_strips_brackets_and_port(self) -> None:
        assert _normalize_domain("https://[2001:db8::1]:8080/path") == "2001:db8::1"


class TestLoadDomainsFromFile:
    def test_basic(self, tmp_path: Any) -> None:
        f = tmp_path / "domains.txt"
        f.write_text("example.com\ngoogle.com\n")
        result = load_domains_from_file(str(f))
        assert result == ["example.com", "google.com"]

    def test_strips_whitespace(self, tmp_path: Any) -> None:
        f = tmp_path / "domains.txt"
        f.write_text("  example.com  \n  google.com  \n")
        result = load_domains_from_file(str(f))
        assert result == ["example.com", "google.com"]

    def test_skips_empty_lines(self, tmp_path: Any) -> None:
        f = tmp_path / "domains.txt"
        f.write_text("example.com\n\n\ngoogle.com\n")
        result = load_domains_from_file(str(f))
        assert result == ["example.com", "google.com"]

    def test_skips_comments(self, tmp_path: Any) -> None:
        f = tmp_path / "domains.txt"
        f.write_text("example.com\n# comment\ngoogle.com\n")
        result = load_domains_from_file(str(f))
        assert result == ["example.com", "google.com"]

    def test_missing_file_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            load_domains_from_file("/nonexistent/file.txt")


class TestResolveARecords:
    @patch("socket.getaddrinfo")
    def test_success(self, mock_getaddrinfo: Any) -> None:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, 0, 0, "", ("192.168.1.1", 0)),
            (socket.AF_INET, 0, 0, "", ("192.168.1.2", 0)),
        ]
        result = resolve_a_records("example.com", timeout=1.0)
        assert result == ["192.168.1.1", "192.168.1.2"]

    @patch("socket.getaddrinfo")
    def test_deduplicates(self, mock_getaddrinfo: Any) -> None:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, 0, 0, "", ("192.168.1.1", 0)),
            (socket.AF_INET, 0, 0, "", ("192.168.1.1", 0)),
        ]
        result = resolve_a_records("example.com", timeout=1.0)
        assert result == ["192.168.1.1"]

    @patch("socket.getaddrinfo", side_effect=socket.gaierror("fail"))
    def test_failure(self, mock_getaddrinfo: Any) -> None:
        result = resolve_a_records("example.com", timeout=1.0)
        assert result == []


class TestResolveAAAARecords:
    @patch("socket.getaddrinfo")
    def test_success(self, mock_getaddrinfo: Any) -> None:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET6, 0, 0, "", ("2001:db8::1", 0, 0, 0)),
        ]
        result = resolve_aaaa_records("example.com", timeout=1.0)
        assert result == ["2001:db8::1"]

    @patch("socket.getaddrinfo", side_effect=socket.gaierror("fail"))
    def test_failure(self, mock_getaddrinfo: Any) -> None:
        result = resolve_aaaa_records("example.com", timeout=1.0)
        assert result == []


class TestResolveCNAME:
    @patch("socket.getaddrinfo")
    def test_cname_found(self, mock_getaddrinfo: Any) -> None:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, 0, 0, "real.example.com", ("192.168.1.1", 0)),
        ]
        result = resolve_cname("alias.example.com", timeout=1.0)
        assert result == "real.example.com"

    @patch("socket.getaddrinfo")
    def test_no_cname(self, mock_getaddrinfo: Any) -> None:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, 0, 0, "", ("192.168.1.1", 0)),
        ]
        result = resolve_cname("example.com", timeout=1.0)
        assert result is None

    @patch("socket.getaddrinfo")
    def test_empty_results(self, mock_getaddrinfo: Any) -> None:
        """getaddrinfo returns an empty list (no CNAME, no records)."""
        mock_getaddrinfo.return_value = []
        result = resolve_cname("example.com", timeout=1.0)
        assert result is None

    @patch("socket.getaddrinfo", side_effect=socket.gaierror("fail"))
    def test_failure(self, mock_getaddrinfo: Any) -> None:
        result = resolve_cname("example.com", timeout=1.0)
        assert result is None


def test_resolve_a_records_restores_default_socket_timeout(monkeypatch: Any) -> None:
    """resolve_a_records restores the default socket timeout it temporarily set.

    The helper switches the process-wide default timeout for its own lookup and
    must restore it afterwards, so a later test does not inherit a 2s (or
    other) default timeout from this call.
    """

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("blocked")

    monkeypatch.setattr("ethscan.stale.socket.getaddrinfo", blocked)
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(123.0)
    try:
        assert resolve_a_records("example.invalid", timeout=0.1) == []
        assert socket.getdefaulttimeout() == 123.0
    finally:
        socket.setdefaulttimeout(previous)


class TestCheckTCPConnect:
    @patch("socket.socket")
    def test_success(self, mock_socket: Any) -> None:
        mock_sock = MagicMock()
        mock_socket.return_value = mock_sock
        result = check_tcp_connect("192.168.1.1", 80, 1.0)
        assert result is True
        mock_sock.connect.assert_called_once_with(("192.168.1.1", 80))
        mock_sock.close.assert_called_once()

    @patch("socket.socket")
    def test_success_ipv6(self, mock_socket: Any) -> None:
        """An IPv6 target opens an AF_INET6 socket and connects with a 4-tuple.

        The connect branch for IPv6 addresses was added to ``check_tcp_connect``
        (a bare ``host:port`` tuple is not valid for an IPv6 socket); this test
        pins the family and the call shape so the branch is exercised.
        """
        mock_sock = MagicMock()
        mock_socket.return_value = mock_sock
        result = check_tcp_connect("2001:db8::1", 80, 1.0)
        assert result is True
        assert mock_socket.call_args.args[0] is socket.AF_INET6
        mock_sock.connect.assert_called_once_with(("2001:db8::1", 80, 0, 0))
        mock_sock.close.assert_called_once()

    @patch("socket.socket", side_effect=ConnectionRefusedError)
    def test_refused(self, mock_socket: Any) -> None:
        result = check_tcp_connect("192.168.1.1", 80, 1.0)
        assert result is False

    @patch("socket.socket", side_effect=socket.timeout)
    def test_timeout(self, mock_socket: Any) -> None:
        result = check_tcp_connect("192.168.1.1", 80, 1.0)
        assert result is False


class TestCheckIPReachable:
    @patch("ethscan.stale.check_tcp_connect")
    def test_reachable_on_port_80(self, mock_check: Any) -> None:
        mock_check.return_value = True
        result = check_ip_reachable("192.168.1.1", 1.0)
        assert result is True
        mock_check.assert_called_with("192.168.1.1", 80, 1.0)

    @patch("ethscan.stale.check_tcp_connect")
    def test_reachable_on_port_443(self, mock_check: Any) -> None:
        mock_check.side_effect = [False, True, False]
        result = check_ip_reachable("192.168.1.1", 1.0)
        assert result is True

    @patch("ethscan.stale.check_tcp_connect")
    def test_unreachable(self, mock_check: Any) -> None:
        mock_check.return_value = False
        result = check_ip_reachable("192.168.1.1", 1.0)
        assert result is False


class TestResolveDomainAll:
    @patch("ethscan.stale.resolve_a_records")
    @patch("ethscan.stale.resolve_aaaa_records")
    @patch("ethscan.stale.resolve_cname")
    @patch("ethscan.stale.check_ip_reachable")
    def test_all_records_present(self, mock_check_ip: Any, mock_cname: Any, mock_aaaa: Any, mock_a: Any) -> None:
        mock_a.return_value = ["192.168.1.1"]
        mock_aaaa.return_value = ["2001:db8::1"]
        mock_cname.return_value = "real.example.com"
        mock_check_ip.return_value = True

        result = resolve_domain_all("example.com", 1.0)

        assert result["domain"] == "example.com"
        assert result["A"] == ["192.168.1.1"]
        assert result["AAAA"] == ["2001:db8::1"]
        assert result["CNAME"] == "real.example.com"
        assert result["stale"] is False
        assert result["stale_reasons"] == []

    @patch("ethscan.stale.resolve_a_records", return_value=["192.168.1.1"])
    @patch("ethscan.stale.resolve_aaaa_records", return_value=[])
    @patch("ethscan.stale.resolve_cname", return_value=None)
    @patch("ethscan.stale.check_ip_reachable", return_value=False)
    def test_ip_unreachable_stale(self, mock_check_ip: Any, mock_cname: Any, mock_aaaa: Any, mock_a: Any) -> None:
        result = resolve_domain_all("example.com", 1.0)
        assert result["stale"] is True
        assert "IP 192.168.1.1 unreachable" in result["stale_reasons"][0]

    @patch("ethscan.stale.resolve_a_records", return_value=[])
    @patch("ethscan.stale.resolve_aaaa_records", return_value=[])
    @patch("ethscan.stale.resolve_cname", return_value="cname.example.com")
    @patch("ethscan.stale.resolve_a_records", return_value=[])
    @patch("ethscan.stale.resolve_aaaa_records", return_value=[])
    def test_cname_target_unresolvable(self, mock_aaaa2: Any, mock_a2: Any, mock_cname: Any, mock_aaaa1: Any, mock_a1: Any) -> None:
        result = resolve_domain_all("example.com", 1.0)
        assert result["stale"] is True
        assert "CNAME target cname.example.com does not resolve" in result["stale_reasons"][0]

    @patch("ethscan.stale.resolve_a_records", return_value=[])
    @patch("ethscan.stale.resolve_aaaa_records", return_value=[])
    @patch("ethscan.stale.resolve_cname", return_value=None)
    @patch("ethscan.stale.check_ip_reachable", return_value=True)
    def test_no_records_stale(self, mock_check_ip: Any, mock_cname: Any, mock_aaaa: Any, mock_a: Any) -> None:
        result = resolve_domain_all("example.com", 1.0)
        assert result["stale"] is True
        assert "No DNS records resolved" in result["stale_reasons"][0]

    @patch("ethscan.stale.resolve_a_records", return_value=["192.168.1.1"])
    @patch("ethscan.stale.resolve_aaaa_records", return_value=["2001:db8::1"])
    @patch("ethscan.stale.resolve_cname", return_value=None)
    @patch("ethscan.stale.check_ip_reachable", return_value=True)
    def test_all_records_reachable_not_stale(self, mock_check_ip: Any, mock_cname: Any, mock_aaaa: Any, mock_a: Any) -> None:
        result = resolve_domain_all("example.com", 1.0)
        assert result["stale"] is False
        assert result["stale_reasons"] == []


class TestRunStale:
    @patch("ethscan.stale.resolve_domain_all")
    def test_multiple_domains(self, mock_resolve: Any) -> None:
        mock_resolve.side_effect = [
            {"domain": "a.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []},
            {"domain": "b.com", "A": [], "AAAA": [], "CNAME": None, "stale": True, "stale_reasons": ["No DNS records resolved"]},
        ]

        results = run_stale(["a.com", "b.com"], timeout=1.0, max_workers=2)

        assert results["total_checked"] == 2
        assert results["stale_count"] == 1
        assert results["fresh_count"] == 1
        assert len(results["results"]) == 2
        assert len(results["stale_results"]) == 1

    @patch("ethscan.stale.resolve_domain_all")
    def test_deduplicates_targets(self, mock_resolve: Any) -> None:
        mock_resolve.return_value = {"domain": "a.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}

        results = run_stale(["a.com", "a.com", "A.COM"], timeout=1.0, max_workers=2)

        assert results["total_checked"] == 1
        assert mock_resolve.call_count == 1

    @patch("ethscan.stale.resolve_domain_all")
    def test_future_exception_in_thread_pool(self, mock_resolve: Any) -> None:
        def raise_exc(domain: str, timeout: float) -> None:
            raise RuntimeError("thread boom")

        mock_resolve.side_effect = raise_exc

        results = run_stale(["a.com"], timeout=1.0, max_workers=1)
        assert results["total_checked"] == 1
        assert results["results"][0]["stale"] is True
        assert "thread boom" in results["results"][0]["stale_reasons"][0]

    def test_results_sorted_by_domain_regardless_of_completion_order(self, monkeypatch: Any) -> None:
        import ethscan.stale as stale_module

        class _FakeFuture:
            def __init__(self, value: Any) -> None:
                self._value = value

            def result(self) -> Any:
                return self._value

        class _FakeExecutor:
            def __init__(self, max_workers: int) -> None:
                self._max_workers = max_workers

            def __enter__(self) -> "_FakeExecutor":
                return self

            def __exit__(self, *exc: Any) -> None:
                return None

            def submit(self, fn: Any, *args: Any) -> _FakeFuture:
                return _FakeFuture(fn(*args))

        monkeypatch.setattr(stale_module, "ThreadPoolExecutor", _FakeExecutor)
        monkeypatch.setattr(
            stale_module,
            "as_completed",
            lambda futures: iter(reversed(list(futures))),
        )

        entries = {
            "a.com": {"domain": "a.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []},
            "b.com": {"domain": "b.com", "A": [], "AAAA": [], "CNAME": None, "stale": True, "stale_reasons": ["No DNS records resolved"]},
            "c.com": {"domain": "c.com", "A": [], "AAAA": [], "CNAME": None, "stale": True, "stale_reasons": ["IP 1.1.1.1 unreachable"]},
        }
        monkeypatch.setattr(
            stale_module,
            "resolve_domain_all",
            lambda domain, timeout: entries[domain],
        )

        results = run_stale(["b.com", "a.com", "c.com"], timeout=1.0, max_workers=2)

        assert [r["domain"] for r in results["results"]] == ["a.com", "b.com", "c.com"]
        assert [r["domain"] for r in results["stale_results"]] == ["b.com", "c.com"]
        assert results["fresh_count"] == 1
        assert results["stale_count"] == 2


class TestFormatters:
    def test_json_format(self) -> None:
        data = {"total_checked": 1, "stale_count": 0, "fresh_count": 1, "results": []}
        output = format_stale_report_json(data)
        assert "total_checked" in output
        assert "1" in output

    def test_markdown_format(self) -> None:
        data = {
            "total_checked": 1,
            "stale_count": 1,
            "fresh_count": 0,
            "stale_results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale_reasons": ["IP unreachable"]}
            ],
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": True}
            ],
        }
        output = format_stale_report_markdown(data)
        assert "Stale DNS Record Detection Report" in output
        assert "example.com" in output
        assert "IP unreachable" in output

    def test_markdown_no_stale(self) -> None:
        data = {
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "stale_results": [],
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False}
            ],
        }
        output = format_stale_report_markdown(data)
        assert "**Stale Records:** 0" in output
        assert "**Fresh Records:** 1" in output

    def test_markdown_with_stale_and_all_empty_nonlist(self) -> None:
        data = {
            "total_checked": 0,
            "stale_count": 0,
            "fresh_count": 0,
            "stale_results": None,
            "results": None,
        }
        output = format_stale_report_markdown(data)
        assert "Stale DNS Record Detection Report" in output

    def test_markdown_with_non_dict_entries(self) -> None:
        data = {
            "total_checked": 1,
            "stale_count": 1,
            "fresh_count": 0,
            "stale_results": ["not-a-dict"],
            "results": ["not-a-dict"],
        }
        output = format_stale_report_markdown(data)
        # Headers are added when list is non-empty even if entries are skipped
        assert "Stale Records" in output
        assert "All Results" in output


class TestCSVFormatter:
    def test_csv_format_basic(self) -> None:
        data = {
            "results": [
                {
                    "domain": "example.com",
                    "A": ["192.168.1.1"],
                    "AAAA": ["2001:db8::1"],
                    "CNAME": "real.example.com",
                    "stale": True,
                    "stale_reasons": ["IP 192.168.1.1 unreachable on common ports"],
                }
            ]
        }
        output = format_stale_report_csv(data)
        lines = output.strip().splitlines()
        assert lines[0] == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"
        assert "example.com" in lines[1]
        assert "192.168.1.1" in lines[1]
        assert "2001:db8::1" in lines[1]
        assert "real.example.com" in lines[1]
        assert "true" in lines[1]
        assert "IP 192.168.1.1 unreachable on common ports" in lines[1]

    def test_csv_format_empty(self) -> None:
        data: dict[str, Any] = {"results": []}
        output = format_stale_report_csv(data)
        assert output == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"

    def test_csv_format_missing_fields(self) -> None:
        data = {
            "results": [
                {
                    "domain": "example.com",
                    "A": None,
                    "AAAA": None,
                    "CNAME": None,
                    "stale": False,
                    "stale_reasons": None,
                }
            ]
        }
        output = format_stale_report_csv(data)
        lines = output.strip().splitlines()
        assert lines[0] == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"
        assert lines[1] == "example.com,,,,false,"

    def test_csv_format_pipe_escaping(self) -> None:
        data = {
            "results": [
                {
                    "domain": "example|com",
                    "A": ["1.1.1|1"],
                    "AAAA": [],
                    "CNAME": "cname|example.com",
                    "stale": True,
                    "stale_reasons": ["reason|1", "reason|2"],
                }
            ]
        }
        output = format_stale_report_csv(data)
        lines = output.strip().splitlines()
        assert "example|com" in lines[1]
        assert "1.1.1|1" in lines[1]
        assert "cname|example.com" in lines[1]
        assert "reason|1; reason|2" in lines[1]

    def test_csv_format_non_list_results(self) -> None:
        data = {"results": None}
        output = format_stale_report_csv(data)
        assert output == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"

    def test_csv_format_with_non_dict_entries(self) -> None:
        data = {"results": ["not-a-dict"]}
        output = format_stale_report_csv(data)
        assert output == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"


def test_stale_transport_failure_is_reported_not_raised(monkeypatch: Any) -> None:
    """A failing stdlib resolution is reported as a stale domain, not raised."""
    import ethscan.stale

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.stale.socket.getaddrinfo", boom)

    results = ethscan.stale.run_stale(["example.com"])

    assert isinstance(results, dict)
    entry = results["results"][0]
    assert entry["A"] == []
    assert entry["stale"] is True
import os
import tempfile
from unittest.mock import patch

import ethscan.cli
import ethscan.stale
from click.testing import CliRunner

from ethscan.cli import cli


class TestStaleCliFileErrors:
    def test_stale_file_unreadable_runtime_reports_bad_parameter(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write("example.com\n")
            name = f.name
        try:
            with patch.object(
                ethscan.stale,
                "load_domains_from_file",
                side_effect=OSError("Permission denied"),
            ):
                runner = CliRunner()
                r = runner.invoke(cli, ["stale", "--target", "x.example", "--file", name])
                assert r.exit_code == 2, r.output
                assert "the file cannot be read" in r.output
                assert "--file" in r.output
        finally:
            os.unlink(name)
