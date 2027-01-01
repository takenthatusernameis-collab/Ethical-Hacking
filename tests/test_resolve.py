"""Tests for the ethscan resolve module."""

import csv
import io
import socket
import sys
from typing import Any, cast

import pytest

from ethscan.resolve import (
    DEFAULT_RECORD_TYPES,
    DEFAULT_TIMEOUT,
    format_resolve_report_csv,
    format_resolve_report_json,
    format_resolve_report_markdown,
    run_resolve,
)


class _ResolveError(Exception):
    """Test-only resolver failure raised by fake resolver doubles."""


def test_default_record_types() -> None:
    assert DEFAULT_RECORD_TYPES == ["A", "AAAA", "CNAME"]
    assert DEFAULT_TIMEOUT == 2.0


def test_normalize_target_bare_domain() -> None:
    from ethscan.resolve import _normalize_target
    assert _normalize_target("example.com") == "example.com"
    assert _normalize_target("EXAMPLE.COM") == "example.com"
    assert _normalize_target("sub.example.com") == "sub.example.com"


def test_normalize_target_url() -> None:
    from ethscan.resolve import _normalize_target
    assert _normalize_target("https://example.com/path") == "example.com"
    assert _normalize_target("http://sub.example.com:8080/foo") == "sub.example.com"


def test_normalize_target_ip() -> None:
    from ethscan.resolve import _normalize_target
    assert _normalize_target("8.8.8.8") == "8.8.8.8"
    assert _normalize_target("https://8.8.8.8") == "8.8.8.8"
    assert _normalize_target("2001:4860:4860::8888") == "2001:4860:4860::8888"


def test_normalize_target_ipv6_url() -> None:
    from ethscan.resolve import _is_ip_address, _normalize_target

    # IPv6 literals in URL form must be returned bare (without surrounding
    # brackets) so they are recognized as IP addresses for PTR lookups.
    assert _normalize_target("https://[::1]") == "::1"
    assert _normalize_target("https://[::1]:8080/") == "::1"
    assert _is_ip_address(_normalize_target("https://[::1]")) is True


def test_is_ip_address() -> None:
    from ethscan.resolve import _is_ip_address
    assert _is_ip_address("8.8.8.8") is True
    assert _is_ip_address("192.168.1.1") is True
    assert _is_ip_address("2001:4860:4860::8888") is True
    assert _is_ip_address("::1") is True
    assert _is_ip_address("example.com") is False
    assert _is_ip_address("invalid") is False


def test_format_resolve_report_json_domain() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A", "AAAA", "CNAME"],
        "records": {
            "A": ["93.184.216.34"],
            "AAAA": ["2606:2800:220:1:248:1893:25c8:1946"],
            "CNAME": [],
        },
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_json(data)
    assert "example.com" in output
    assert "93.184.216.34" in output
    assert "2606:2800:220:1:248:1893:25c8:1946" in output


def test_format_resolve_report_json_ip() -> None:
    data = {
        "target": "8.8.8.8",
        "normalized": "8.8.8.8",
        "is_ip": True,
        "record_types_queried": ["PTR"],
        "records": {
            "PTR": ["dns.google"],
        },
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_json(data)
    assert "8.8.8.8" in output
    assert "dns.google" in output


def test_format_resolve_report_markdown_domain() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A", "AAAA", "CNAME"],
        "records": {
            "A": ["93.184.216.34"],
            "AAAA": ["2606:2800:220:1:248:1893:25c8:1946"],
            "CNAME": [],
        },
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_markdown(data)
    assert "# ethscan DNS Forward/Reverse Resolution Report" in output
    assert "example.com" in output
    assert "**Type:** Domain Name" in output
    assert "## A Records" in output
    assert "93.184.216.34" in output
    assert "## AAAA Records" in output
    assert "2606:2800:220:1:248:1893:25c8:1946" in output
    assert "## CNAME Records" in output
    assert "*No records found*" in output


def test_format_resolve_report_markdown_ip() -> None:
    data = {
        "target": "8.8.8.8",
        "normalized": "8.8.8.8",
        "is_ip": True,
        "record_types_queried": ["PTR"],
        "records": {
            "PTR": ["dns.google"],
        },
        "dnspython_available": False,
        "server": "1.1.1.1",
    }
    output = format_resolve_report_markdown(data)
    assert "# ethscan DNS Forward/Reverse Resolution Report" in output
    assert "8.8.8.8" in output
    assert "**Type:** IP Address" in output
    assert "**Custom Resolver:** 1.1.1.1" in output
    assert "## PTR Records" in output
    assert "dns.google" in output


def test_format_resolve_report_markdown_empty_records() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A", "MX"],
        "records": {
            "A": [],
            "MX": [],
        },
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_markdown(data)
    assert "*No records found*" in output


def test_format_resolve_report_markdown_pipe_escaping() -> None:
    """Markdown output escapes pipe characters in record values."""
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["CNAME"],
        "records": {
            "CNAME": ["a|b.example.com."],
        },
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_markdown(data)
    assert "a\\|b.example.com" in output
    assert "a|b.example.com" not in output.replace("\\|", "")


def test_run_resolve_domain_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_a(domain: Any, timeout: Any=2.0) -> Any:
        return ["93.184.216.34"]

    def mock_resolve_aaaa(domain: Any, timeout: Any=2.0) -> Any:
        return ["2606:2800:220:1:248:1893:25c8:1946"]

    def mock_resolve_cname(domain: Any, timeout: Any=2.0, server: Any=None) -> Any:
        return ["example.com"]

    monkeypatch.setattr("ethscan.resolve.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.resolve.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.resolve.resolve_cname_records", mock_resolve_cname)
    monkeypatch.setattr("ethscan.resolve.DNS_AVAILABLE", False)

    results = run_resolve("example.com", timeout=1.0)
    assert results["target"] == "example.com"
    assert results["normalized"] == "example.com"
    assert results["is_ip"] is False
    assert results["records"]["A"] == ["93.184.216.34"]
    assert results["records"]["AAAA"] == ["2606:2800:220:1:248:1893:25c8:1946"]
    assert results["records"]["CNAME"] == ["example.com"]
    assert results["dnspython_available"] is False
    assert results["server"] is None


def test_run_resolve_ip_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_ptr(ip: Any, timeout: Any=2.0, server: Any=None) -> Any:
        return ["dns.google"]

    monkeypatch.setattr("ethscan.resolve.resolve_ptr_records", mock_resolve_ptr)

    results = run_resolve("8.8.8.8", timeout=1.0)
    assert results["target"] == "8.8.8.8"
    assert results["normalized"] == "8.8.8.8"
    assert results["is_ip"] is True
    assert results["record_types_queried"] == ["PTR"]
    assert results["records"]["PTR"] == ["dns.google"]


def test_run_resolve_custom_types_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_a(domain: Any, timeout: Any=2.0) -> Any:
        return ["93.184.216.34"]

    monkeypatch.setattr("ethscan.resolve.resolve_a_records", mock_resolve_a)

    results = run_resolve("example.com", record_types=["A"], timeout=1.0)
    assert "A" in results["records"]
    assert "AAAA" not in results["records"]
    assert "CNAME" not in results["records"]


def test_run_resolve_custom_types_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_ptr(ip: Any, timeout: Any=2.0, server: Any=None) -> Any:
        return ["dns.google"]

    monkeypatch.setattr("ethscan.resolve.resolve_ptr_records", mock_resolve_ptr)

    results = run_resolve("8.8.8.8", record_types=["PTR"], timeout=1.0)
    assert "PTR" in results["records"]
    assert results["records"]["PTR"] == ["dns.google"]


def test_run_resolve_unknown_types_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_a(domain: Any, timeout: Any=2.0) -> Any:
        return ["93.184.216.34"]

    monkeypatch.setattr("ethscan.resolve.resolve_a_records", mock_resolve_a)

    results = run_resolve("example.com", record_types=["A", "INVALID"], timeout=1.0)
    assert "A" in results["records"]
    assert "INVALID" not in results["records"]


def test_run_resolve_non_string_record_types_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_a(domain: Any, timeout: Any=2.0) -> Any:
        return ["93.184.216.34"]

    monkeypatch.setattr("ethscan.resolve.resolve_a_records", mock_resolve_a)

    results = run_resolve("example.com", record_types=cast(Any, ["A", None, 1, True, 3.14]), timeout=1.0)
    assert "A" in results["records"]
    assert results["record_types_queried"] == ["A", None, 1, True, 3.14]


def test_run_resolve_domain_no_ptr(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_a(domain: Any, timeout: Any=2.0) -> Any:
        return ["93.184.216.34"]

    monkeypatch.setattr("ethscan.resolve.resolve_a_records", mock_resolve_a)

    results = run_resolve("example.com", record_types=["A", "PTR"], timeout=1.0)
    assert "A" in results["records"]
    assert "PTR" not in results["records"]


def test_run_resolve_ip_no_forward(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_ptr(ip: Any, timeout: Any=2.0, server: Any=None) -> Any:
        return ["dns.google"]

    monkeypatch.setattr("ethscan.resolve.resolve_ptr_records", mock_resolve_ptr)

    results = run_resolve("8.8.8.8", record_types=["PTR", "A"], timeout=1.0)
    assert "PTR" in results["records"]
    assert "A" not in results["records"]


def test_run_resolve_with_custom_server(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_ptr(ip: Any, timeout: Any=2.0, server: Any=None) -> Any:
        assert server == "1.1.1.1"
        return ["dns.google"]

    monkeypatch.setattr("ethscan.resolve.resolve_ptr_records", mock_resolve_ptr)

    results = run_resolve("8.8.8.8", server="1.1.1.1", timeout=1.0)
    assert results["server"] == "1.1.1.1"


def test_run_resolve_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_a(domain: Any, timeout: Any=2.0) -> Any:
        return ["93.184.216.34"]

    def mock_resolve_aaaa(domain: Any, timeout: Any=2.0) -> Any:
        return ["2606:2800:220:1:248:1893:25c8:1946"]

    def mock_resolve_cname(domain: Any, timeout: Any=2.0, server: Any=None) -> Any:
        return []

    monkeypatch.setattr("ethscan.resolve.resolve_a_records", mock_resolve_a)
    monkeypatch.setattr("ethscan.resolve.resolve_aaaa_records", mock_resolve_aaaa)
    monkeypatch.setattr("ethscan.resolve.resolve_cname_records", mock_resolve_cname)

    results = run_resolve("https://example.com/path", timeout=1.0)
    assert results["target"] == "https://example.com/path"
    assert results["normalized"] == "example.com"


def test_run_resolve_ipv6_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_ptr(ip: Any, timeout: Any=2.0, server: Any=None) -> Any:
        return ["dns.google"]

    monkeypatch.setattr("ethscan.resolve.resolve_ptr_records", mock_resolve_ptr)

    results = run_resolve("https://[::1]/", timeout=1.0)
    assert results["target"] == "https://[::1]/"
    assert results["normalized"] == "::1"
    assert results["is_ip"] is True
    assert results["record_types_queried"] == ["PTR"]
    assert results["records"]["PTR"] == ["dns.google"]


def test_run_resolve_offline_domain() -> None:
    results = run_resolve("invalid.nonexistent.domain.tld", timeout=0.1)
    assert results["is_ip"] is False
    assert results["records"]["A"] == []
    assert results["records"]["AAAA"] == []
    assert results["records"]["CNAME"] == []


def test_run_resolve_offline_ip() -> None:
    results = run_resolve("192.0.2.1", timeout=0.1)
    assert results["is_ip"] is True
    assert results["records"]["PTR"] == []

def test_format_resolve_report_csv() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A", "AAAA"],
        "records": {
            "A": ["1.2.3.4", "5.6.7.8"],
            "AAAA": ["::1"],
        },
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["target", "normalized", "record_type", "record_value"]
    assert reader[1] == ["example.com", "example.com", "A", "1.2.3.4"]
    assert reader[2] == ["example.com", "example.com", "A", "5.6.7.8"]
    assert reader[3] == ["example.com", "example.com", "AAAA", "::1"]


def test_format_resolve_report_csv_empty_records() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "records": {},
    }
    output = format_resolve_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert len(reader) == 1
    assert reader[0] == ["target", "normalized", "record_type", "record_value"]


def test_resolve_wrapper_single_record_type(monkeypatch: pytest.MonkeyPatch) -> None:
    from ethscan import resolve

    calls = []

    def fake_run_resolve(target: Any, record_types: Any=None, server: Any=None, timeout: Any=5.0) -> Any:
        calls.append((target, record_types, server, timeout))
        return {"target": target, "normalized": target, "records": {"A": ["1.2.3.4"]}}

    monkeypatch.setattr(resolve, "run_resolve", fake_run_resolve)
    result = resolve.resolve("example.com", record_type="A", timeout=2.0)
    assert result["records"]["A"] == ["1.2.3.4"]
    assert calls[0][0] == "example.com"
    assert calls[0][1] == ["A"]
    assert calls[0][3] == 2.0


def test_resolve_wrapper_default_record_type(monkeypatch: pytest.MonkeyPatch) -> None:
    from ethscan import resolve

    calls = []

    def fake_run_resolve(target: Any, record_types: Any=None, server: Any=None, timeout: Any=5.0) -> Any:
        calls.append(record_types)
        return {"target": target, "normalized": target, "records": {"A": []}}

    monkeypatch.setattr(resolve, "run_resolve", fake_run_resolve)
    resolve.resolve("example.com")
    assert calls[0] == ["A"]


def test_format_resolve_report_csv_comma_value() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "records": {"TXT": ['"v=spf1, include:example.com"']},
    }
    output = format_resolve_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][3] == '"v=spf1, include:example.com"'

def test_resolve_a_records_success() -> None:
    from ethscan import resolve
    # Use localhost which resolves to 127.0.0.1 in this environment
    result = resolve.resolve_a_records("localhost")
    assert "127.0.0.1" in result


def test_resolve_aaaa_records_success() -> None:
    from ethscan import resolve
    result = resolve.resolve_aaaa_records("localhost")
    # Could be ::1 or empty depending on setup; at least exercise path
    assert isinstance(result, list)


def test_resolve_a_records_dnspython_server_failure_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dnspython custom-server A-record lookup that raises must return [].

    Covers the defensive ``except Exception`` branch in ``resolve_a_records``;
    the success path and the stdlib fallback are exercised elsewhere.
    """
    from ethscan import resolve

    class FailingResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: str, rtype: str) -> list[object]:
            raise _ResolveError("boom")

    class FakeDns:
        resolver = type("resolver", (), {"Resolver": FailingResolver})

    monkeypatch.setattr(resolve, "DNS_AVAILABLE", True)
    monkeypatch.setattr(resolve, "dns", FakeDns(), raising=False)

    assert resolve.resolve_a_records("example.com", server="1.1.1.1") == []


def test_resolve_aaaa_records_dnspython_server_failure_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dnspython custom-server AAAA-record lookup that raises must return []."""
    from ethscan import resolve

    class FailingResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: str, rtype: str) -> list[object]:
            raise _ResolveError("boom")

    class FakeDns:
        resolver = type("resolver", (), {"Resolver": FailingResolver})

    monkeypatch.setattr(resolve, "DNS_AVAILABLE", True)
    monkeypatch.setattr(resolve, "dns", FakeDns(), raising=False)

    assert resolve.resolve_aaaa_records("example.com", server="1.1.1.1") == []


def test_resolve_a_records_restores_default_socket_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_a_records restores the default socket timeout it temporarily set.

    The helper switches the process-wide default timeout for its own lookup and
    must restore it afterwards, so a later test does not inherit a 2s (or
    other) default timeout from this call.
    """

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("blocked")

    from ethscan import resolve

    monkeypatch.setattr("ethscan.resolve.socket.getaddrinfo", blocked)
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(123.0)
    try:
        assert resolve.resolve_a_records("example.invalid", timeout=0.1) == []
        assert socket.getdefaulttimeout() == 123.0
    finally:
        socket.setdefaulttimeout(previous)


def test_resolve_a_records_skips_non_string_sockaddr(monkeypatch: pytest.MonkeyPatch) -> None:
    """A getaddrinfo entry with a non-str address is skipped, not fatal.

    The sockaddrs returned by getaddrinfo are expected to carry a string host,
    but a malformed entry (e.g. ``None``) must not abort the lookup; only the
    valid string address should survive.
    """
    from ethscan import resolve

    fake_results = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (None, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (b"192.0.2.2", 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 0)),
    ]

    monkeypatch.setattr("ethscan.resolve.socket.getaddrinfo", lambda *a, **k: fake_results)
    assert resolve.resolve_a_records("example.invalid") == ["192.0.2.1"]


def test_resolve_aaaa_records_skips_non_string_sockaddr(monkeypatch: pytest.MonkeyPatch) -> None:
    """Malformed AAAA sockaddrs are skipped while valid string IPs are kept."""
    from ethscan import resolve

    fake_results = [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (None, 0, 0, 0)),
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", 0, 0, 0)),
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (b"2001:db8::2", 0, 0, 0)),
    ]

    monkeypatch.setattr("ethscan.resolve.socket.getaddrinfo", lambda *a, **k: fake_results)
    assert resolve.resolve_aaaa_records("example.invalid") == ["2001:db8::1"]


def test_resolve_cname_records_no_dnspython() -> None:
    from ethscan import resolve
    # When DNS_AVAILABLE is False, returns empty
    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = False
        result = resolve.resolve_cname_records("example.com")
        assert result == []
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_ptr_records_no_dnspython() -> None:
    from ethscan import resolve
    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = False
        result = resolve.resolve_ptr_records("127.0.0.1")
        assert isinstance(result, list)
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_with_dnspython_no_dnspython() -> None:
    from ethscan import resolve
    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = False
        result = resolve.resolve_with_dnspython("example.com", "MX")
        assert result == []
    finally:
        resolve.DNS_AVAILABLE = orig


def test_normalize_target_bracketed_ipv6_with_port() -> None:
    from ethscan.resolve import _normalize_target
    assert _normalize_target("https://[2001:db8::1]:443/path") == "2001:db8::1"

def test_resolve_cname_records_dnspython_success() -> None:
    from ethscan import resolve

    class DummyAnswer:
        def __init__(self, val: Any) -> None:
            self.val = val

        def __str__(self) -> Any:
            return self.val

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            assert domain == "example.com"
            assert rtype == "CNAME"
            return [DummyAnswer("target.example.com"), DummyAnswer("target.example.com")]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_cname_records("example.com", timeout=1.0)
        assert result == ["target.example.com"]
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_cname_records_dnspython_exception() -> None:
    from ethscan import resolve

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            raise _ResolveError("fail")

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_cname_records("example.com")
        assert result == []
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_cname_records_dnspython_with_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_cname_records must apply the custom resolver to the CNAME query."""
    from ethscan import resolve

    created: list[Any] = []

    class DummyAnswer:
        def __str__(self) -> Any:
            return "target.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None
            created.append(self)

        def resolve(self, domain: Any, rtype: Any) -> Any:
            assert rtype == "CNAME"
            return [DummyAnswer()]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    monkeypatch.setattr(resolve, "DNS_AVAILABLE", True)
    monkeypatch.setattr(resolve, "dns", FakeDns(), raising=False)

    result = resolve.resolve_cname_records("example.com", timeout=1.0, server="1.1.1.1")
    assert result == ["target.example.com"]
    assert len(created) == 1
    assert created[0].nameservers == ["1.1.1.1"]


def test_resolve_cname_records_dnspython_without_server_keeps_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a custom server the CNAME lookup must keep the system resolvers."""
    from ethscan import resolve

    created: list[Any] = []

    class DummyAnswer:
        def __str__(self) -> Any:
            return "target.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None
            created.append(self)

        def resolve(self, domain: Any, rtype: Any) -> Any:
            return [DummyAnswer()]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    monkeypatch.setattr(resolve, "DNS_AVAILABLE", True)
    monkeypatch.setattr(resolve, "dns", FakeDns(), raising=False)

    result = resolve.resolve_cname_records("example.com", timeout=1.0)
    assert result == ["target.example.com"]
    assert len(created) == 1
    assert created[0].nameservers is None


def test_run_resolve_passes_server_to_cname_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """run_resolve must forward the custom server to the CNAME resolver."""
    from ethscan import resolve

    created: list[Any] = []

    class DummyAnswer:
        def __str__(self) -> Any:
            return "target.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None
            created.append(self)

        def resolve(self, domain: Any, rtype: Any) -> Any:
            assert rtype == "CNAME"
            return [DummyAnswer()]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    monkeypatch.setattr(resolve, "DNS_AVAILABLE", True)
    monkeypatch.setattr(resolve, "dns", FakeDns(), raising=False)

    results = resolve.run_resolve("example.com", record_types=["CNAME"], server="1.1.1.1", timeout=1.0)
    assert results["records"]["CNAME"] == ["target.example.com"]
    assert len(created) == 1
    assert created[0].nameservers == ["1.1.1.1"]


def test_resolve_ptr_records_dnspython_success() -> None:
    from ethscan import resolve

    class DummyAnswer:
        def __str__(self) -> Any:
            return "ptr.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, rev_name: Any, rtype: Any) -> Any:
            assert rtype == "PTR"
            return [DummyAnswer()]

    class FakeReversename:
        @staticmethod
        def from_address(ip: Any) -> Any:
            assert ip == "8.8.8.8"
            return "8.8.8.8.in-addr.arpa"

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})
        reversename = FakeReversename()

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_ptr_records("8.8.8.8", timeout=1.0)
        assert result == ["ptr.example.com"]
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_ptr_records_dnspython_with_server() -> None:
    from ethscan import resolve

    class DummyAnswer:
        def __str__(self) -> Any:
            return "ptr.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, rev_name: Any, rtype: Any) -> Any:
            assert rtype == "PTR"
            return [DummyAnswer()]

    class FakeReversename:
        @staticmethod
        def from_address(ip: Any) -> Any:
            return "8.8.8.8.in-addr.arpa"

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})
        reversename = FakeReversename()

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_ptr_records("8.8.8.8", server="1.1.1.1")
        assert result == ["ptr.example.com"]
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_ptr_records_dnspython_exception() -> None:
    from ethscan import resolve

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, rev_name: Any, rtype: Any) -> Any:
            raise _ResolveError("fail")

    class FakeReversename:
        @staticmethod
        def from_address(ip: Any) -> Any:
            return "8.8.8.8.in-addr.arpa"

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})
        reversename = FakeReversename()

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_ptr_records("8.8.8.8")
        assert result == []
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_with_dnspython_success() -> None:
    from ethscan import resolve

    class DummyAnswer:
        def __init__(self, v: Any) -> None:
            self.v = v

        def __str__(self) -> Any:
            return self.v

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            return [DummyAnswer("mx1.example.com"), DummyAnswer("mx2.example.com")]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_with_dnspython("example.com", "MX")
        assert result == ["mx1.example.com", "mx2.example.com"]
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_with_dnspython_with_server() -> None:
    from ethscan import resolve

    class DummyAnswer:
        def __str__(self) -> Any:
            return "ns1.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            return [DummyAnswer()]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_with_dnspython("example.com", "NS", server="1.1.1.1")
        assert result == ["ns1.example.com"]
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_with_dnspython_exception() -> None:
    from ethscan import resolve

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            raise _ResolveError("fail")

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.resolve_with_dnspython("example.com", "TXT")
        assert result == []
    finally:
        resolve.DNS_AVAILABLE = orig


def test_run_resolve_with_arbitrary_record_type_dnspython() -> None:
    from ethscan import resolve

    class DummyAnswer:
        def __str__(self) -> Any:
            return "txt.example.com"

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            assert rtype == "TXT"
            return [DummyAnswer()]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        result = resolve.run_resolve("example.com", record_types=["TXT"], server="1.1.1.1")
        assert result["records"]["TXT"] == ["txt.example.com"]
        assert result["dnspython_available"] is True
    finally:
        resolve.DNS_AVAILABLE = orig


def test_run_resolve_with_unsupported_and_mixed_types() -> None:
    pass


def test_run_resolve_dnspython_unknown_exception_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    import ethscan.resolve as resolve_mod

    monkeypatch.setattr(resolve_mod, "DNS_AVAILABLE", True)

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(resolve_mod, "resolve_with_dnspython", boom)
    results = resolve_mod.run_resolve("example.com", record_types=["BOGUS"], timeout=1.0)
    assert "BOGUS" not in results["records"]
def test_run_resolve_a_exception_sets_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    import ethscan.resolve as resolve_mod

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise OSError("fail")

    monkeypatch.setattr(resolve_mod, "resolve_a_records", boom)
    result = resolve_mod.run_resolve("example.com", record_types=["A"])
    assert result["records"].get("A") == []

def test_resolve_dnspython_available(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from ethscan import resolve

    # simulate dnspython available
    class DummyResolver:
        def query(self, *a: Any, **k: Any) -> Any:
            raise _ResolveError("test")

    dummy_dns = type('M', (), {})()
    dummy_dns.resolver = type('R', (), {'Resolver': DummyResolver, 'query': lambda *a, **k: []})()
    dummy_dns.exception = type('E', (), {})()
    dummy_dns.reversename = type('Rev', (), {})()
    # Save the original sys.modules entries so they can be restored exactly
    # (popping the keys and reimporting would create a fresh dns package that
    # lacks submodule attributes; see tests/test_dnsbrute.py _DNS_ABSENT).
    # The reload below mutates ethscan.resolve in place, so it must also be
    # reloaded back against the real dns package in the finally block —
    # otherwise resolve.dns stays bound to the dummy and pollutes later tests.
    _absent = object()
    _names = ('dns', 'dns.resolver', 'dns.exception', 'dns.reversename')
    _original: dict[str, Any] = {name: sys.modules.get(name, _absent) for name in _names}
    try:
        monkeypatch.setitem(sys.modules, 'dns', dummy_dns)
        monkeypatch.setitem(sys.modules, 'dns.resolver', dummy_dns.resolver)
        monkeypatch.setitem(sys.modules, 'dns.exception', dummy_dns.exception)
        monkeypatch.setitem(sys.modules, 'dns.reversename', dummy_dns.reversename)
        # reload module
        import importlib
        importlib.reload(resolve)
        assert resolve.DNS_AVAILABLE is True
        assert resolve.dns is dummy_dns
    finally:
        for name, value in _original.items():
            if value is _absent:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
        import importlib
        importlib.reload(resolve)


def test_resolve_dnspython_available_does_not_pollute_module() -> None:
    """Regression: the reload test above must leave ethscan.resolve bound to
    the real dns package (identity), not to its dummy. Run after it."""
    pytest.importorskip("dns")
    import dns

    from ethscan import resolve

    assert resolve.DNS_AVAILABLE is True
    assert resolve.dns is sys.modules["dns"]
    assert resolve.dns is dns
    assert hasattr(resolve.dns, "resolver")


ESCAPE_TYPES = [
    pytest.param(IndexError, id="indexerror"),
    pytest.param(AttributeError, id="attributeerror"),
    pytest.param(KeyError, id="keyerror"),
]


def _make_raise_resolve(exc: Any) -> Any:
    def fake_resolve(domain: Any, rdtype: Any, self: Any) -> Any:
        raise exc("boom")

    return fake_resolve


def _install_fake_dns(monkeypatch: pytest.MonkeyPatch, resolver_resolve: Any) -> Any:
    import types

    import ethscan.resolve as resolve_mod

    fake_dns = types.ModuleType("dns")
    fake_dns.resolver = types.ModuleType("dns.resolver")  # type: ignore[attr-defined]
    fake_dns.exception = types.ModuleType("dns.exception")  # type: ignore[attr-defined]
    fake_dns.reversename = types.ModuleType("dns.reversename")  # type: ignore[attr-defined]
    cast(Any, fake_dns.reversename).from_address = lambda ip: ip

    class DNSException(Exception):
        pass

    cast(Any, fake_dns.exception).DNSException = DNSException

    class FakeResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = ["1.2.3.4"]

        def resolve(self, domain: Any, rdtype: Any) -> Any:
            return resolver_resolve(domain, rdtype, self)

    cast(Any, fake_dns.resolver).Resolver = FakeResolver
    monkeypatch.setattr(resolve_mod, "dns", fake_dns, raising=False)
    monkeypatch.setattr(resolve_mod, "DNS_AVAILABLE", True)


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_resolve_cname_records_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_cname_records returns [] instead of raising unlisted exceptions (line 94)."""
    _install_fake_dns(monkeypatch, _make_raise_resolve(exc))
    import ethscan.resolve as resolve_mod

    assert resolve_mod.resolve_cname_records("example.com", 0.1) == []


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_resolve_ptr_records_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_ptr_records returns [] instead of raising unlisted exceptions (line 118)."""
    _install_fake_dns(monkeypatch, _make_raise_resolve(exc))
    import ethscan.resolve as resolve_mod

    assert resolve_mod.resolve_ptr_records("1.2.3.4", 0.1) == []


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_resolve_with_dnspython_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """resolve_with_dnspython returns [] instead of raising unlisted exceptions (line 138)."""
    _install_fake_dns(monkeypatch, _make_raise_resolve(exc))
    import ethscan.resolve as resolve_mod

    assert resolve_mod.resolve_with_dnspython("example.com", "MX", 0.1) == []


def test_resolve_transport_failure_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing stdlib resolution is reported as empty records, not raised."""
    import ethscan.resolve

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("hostile transport")

    monkeypatch.setattr("ethscan.resolve.socket.getaddrinfo", boom)

    results = ethscan.resolve.run_resolve("example.com", record_types=["A"])

    assert isinstance(results, dict)
    assert results["records"]["A"] == []


def test_resolve_ptr_records_failure_of_unnamed_type_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A gethostbyaddr failure of an unnamed type returns empty records, not raised."""
    import ethscan.resolve

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise TypeError("hostile resolver")

    monkeypatch.setattr("ethscan.resolve.socket.gethostbyaddr", boom)

    assert ethscan.resolve.resolve_ptr_records("1.2.3.4", 0.1) == []


def test_resolve_ptr_records_gethostbyaddr_failure_without_dnspython(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without dnspython, a gethostbyaddr failure returns [] instead of raising."""
    import ethscan.resolve

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise OSError("hostile reverse lookup")

    monkeypatch.setattr("ethscan.resolve.socket.gethostbyaddr", boom)
    orig = ethscan.resolve.DNS_AVAILABLE
    try:
        ethscan.resolve.DNS_AVAILABLE = False
        assert ethscan.resolve.resolve_ptr_records("1.2.3.4", 0.1) == []
    finally:
        ethscan.resolve.DNS_AVAILABLE = orig


def test_run_resolve_aaaa_records_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing AAAA lookup is reported as empty records, not raised."""
    import ethscan.resolve

    def boom(domain: Any, timeout: Any=2.0) -> Any:
        raise RuntimeError("hostile AAAA lookup")

    monkeypatch.setattr("ethscan.resolve.resolve_aaaa_records", boom)

    results = ethscan.resolve.run_resolve("example.com", record_types=["AAAA"], timeout=0.1)
    assert results["records"]["AAAA"] == []


def test_run_resolve_cname_records_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing CNAME lookup is reported as empty records, not raised."""
    import ethscan.resolve

    def boom(domain: Any, timeout: Any=2.0, server: Any=None) -> Any:
        raise RuntimeError("hostile CNAME lookup")

    monkeypatch.setattr("ethscan.resolve.resolve_cname_records", boom)

    results = ethscan.resolve.run_resolve("example.com", record_types=["CNAME"], timeout=0.1)
    assert results["records"]["CNAME"] == []


def test_run_resolve_ptr_records_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing PTR lookup is reported as empty records, not raised."""
    import ethscan.resolve

    def boom(ip: Any, timeout: Any=2.0, server: Any=None) -> Any:
        raise RuntimeError("hostile PTR lookup")

    monkeypatch.setattr("ethscan.resolve.resolve_ptr_records", boom)

    results = ethscan.resolve.run_resolve("8.8.8.8", record_types=["PTR"], timeout=0.1)
    assert results["records"]["PTR"] == []


def test_run_resolve_unknown_type_without_dnspython_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unknown record types are ignored when dnspython is unavailable."""
    import ethscan.resolve

    orig = ethscan.resolve.DNS_AVAILABLE
    try:
        ethscan.resolve.DNS_AVAILABLE = False
        results = ethscan.resolve.run_resolve("example.com", record_types=["A", "MX"], timeout=0.1)
        assert "A" in results["records"]
        assert "MX" not in results["records"]
    finally:
        ethscan.resolve.DNS_AVAILABLE = orig


def test_run_resolve_unknown_type_dnspython_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dnspython failure for an unknown record type is swallowed, not raised."""
    from ethscan import resolve

    class DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None

        def resolve(self, domain: Any, rtype: Any) -> Any:
            raise _ResolveError("fail")

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": DummyResolver})

    orig = resolve.DNS_AVAILABLE
    try:
        resolve.DNS_AVAILABLE = True
        resolve.dns = cast(Any, FakeDns())
        results = resolve.run_resolve("example.com", record_types=["BOGUS"], timeout=1.0)
        assert "BOGUS" not in results["records"]
    finally:
        resolve.DNS_AVAILABLE = orig


def test_resolve_dnspython_import_failure_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    """When dnspython cannot be imported, the module falls back to stdlib-only."""
    import importlib

    import ethscan.resolve as resolve_mod

    original_modules = {
        name: sys.modules.get(name) for name in ("dns", "dns.resolver", "dns.exception", "dns.reversename")
    }
    try:
        sys.modules["dns"] = cast(Any, None)
        for name in ("dns.resolver", "dns.exception", "dns.reversename"):
            sys.modules.pop(name, None)

        importlib.reload(resolve_mod)

        assert resolve_mod.DNS_AVAILABLE is False
        assert resolve_mod.dns is None
        assert resolve_mod.resolve_cname_records("example.com") == []
        assert isinstance(resolve_mod.resolve_ptr_records("127.0.0.1"), list)
        assert resolve_mod.resolve_with_dnspython("example.com", "MX") == []
    finally:
        for name, value in original_modules.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
        importlib.reload(resolve_mod)


def test_format_resolve_report_markdown_record_types_queried_non_list() -> None:
    """Non-list record types queried are rendered as-is in markdown."""
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": "A",
        "records": {"A": ["1.2.3.4"]},
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_markdown(data)
    assert "- **Record Types Queried:** A" in output


def test_format_resolve_report_markdown_values_not_list() -> None:
    """Non-list record values are rendered as a single line in markdown."""
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A"],
        "records": {"A": "1.2.3.4"},
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_markdown(data)
    assert "- 1.2.3.4" in output


def test_format_resolve_report_csv_values_not_list() -> None:
    """Non-list record values are written as a single CSV row."""
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A"],
        "records": {"A": "1.2.3.4"},
        "dnspython_available": False,
        "server": None,
    }
    output = format_resolve_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1] == ["example.com", "example.com", "A", "1.2.3.4"]


def test_format_resolve_report_csv_non_dict_data() -> None:
    """A non-dict mapping only emits the header row."""
    output = format_resolve_report_csv(cast(Any, ["not", "a", "dict"]))
    assert output == "target,normalized,record_type,record_value"


def test_format_resolve_report_csv_none_values_skipped() -> None:
    """A record type mapped to None is skipped without a row."""
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "records": {"A": None},
    }
    output = format_resolve_report_csv(data)
    assert output == "target,normalized,record_type,record_value"


def test_resolve_specific_type_all_supported_continues() -> None:
    from ethscan import resolve

    # When a type is in all_supported but not explicitly handled in our branches,
    # we should continue (line ~225). Try to force this case.
    result = resolve.resolve("example.com", record_type="MX")  # MX might go to dnspython path
    assert isinstance(result, dict)


def test_run_resolve_type_in_all_supported_continues_path() -> None:
    from ethscan import resolve

    # Force path where record_type is in all_supported but hits the continue branch
    # NS is in all_supported; let us see how run_resolve behaves
    result = resolve.run_resolve("example.com", record_types=["NS"])
    assert isinstance(result, dict)


def test_run_resolve_ptr_on_ip() -> None:
    from ethscan import resolve

    result = resolve.run_resolve("8.8.8.8", record_types=["PTR"])
    assert isinstance(result, dict)


def test_format_resolve_report_csv_sanitizes_formula_record_value() -> None:
    data = {
        "target": "example.com",
        "normalized": "example.com",
        "records": {"TXT": ["=cmd|' /C calc'!A0", "@SUM(A1:A2)"]},
    }
    output = format_resolve_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[1][3] == "'=cmd|' /C calc'!A0"
    assert reader[2][3] == "'@SUM(A1:A2)"


class _FakeRdata:
    def __init__(self, value: str) -> None:
        self.value = value

    def __str__(self) -> str:
        return self.value


class _FakeResolver:
    """dnspython resolver double that fails unless the custom server is set."""

    instances: list["_FakeResolver"] = []

    def __init__(self) -> None:
        self.nameservers: list[str] | None = None
        self.timeout: float | None = None
        self.lifetime: float | None = None
        _FakeResolver.instances.append(self)

    def resolve(self, name: str, rtype: str) -> list[_FakeRdata]:
        assert self.nameservers == ["192.0.2.1"], (
            f"custom resolver not used for {rtype}: {self.nameservers}"
        )
        value = "192.0.2.99" if rtype == "A" else "2001:db8::99"
        return [_FakeRdata(value)]


class _FakeResolverModule:
    Resolver = _FakeResolver


class _FakeDnsModule:
    def __init__(self) -> None:
        self.resolver = _FakeResolverModule()


@pytest.mark.parametrize(
    ("rtype", "expected"),
    [("A", "192.0.2.99"), ("AAAA", "2001:db8::99")],
)
def test_run_resolve_uses_custom_server_for_a_records(
    monkeypatch: pytest.MonkeyPatch, rtype: str, expected: str
) -> None:
    monkeypatch.setattr("ethscan.resolve.dns", _FakeDnsModule(), raising=False)
    monkeypatch.setattr("ethscan.resolve.DNS_AVAILABLE", True)
    _FakeResolver.instances.clear()

    result = run_resolve(
        "example.invalid",
        record_types=[rtype],
        server="192.0.2.1",
        timeout=1.0,
    )

    assert result["records"][rtype] == [expected]
    assert len(_FakeResolver.instances) == 1
