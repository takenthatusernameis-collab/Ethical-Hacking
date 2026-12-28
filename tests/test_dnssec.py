"""Tests for the ethscan dnssec module."""

import csv
import io
import json
import socket
import struct
from typing import Any, cast

from unittest.mock import ANY, MagicMock, call, patch

import pytest

from ethscan.dnssec import (
    ALGORITHM_NAMES,
    DEFAULT_TIMEOUT,
    DIGEST_TYPE_NAMES,
    DNSKEY_QTYPE,
    DS_QTYPE,
    _accepts_parameter,
    _build_dns_query,
    _call_transport,
    _call_with_port,
    _is_truncated_response,
    _markdown_escape,
    _parse_dns_name,
    _parse_dnskey_response,
    _parse_ds_response,
    _query_dnskey_dnspython,
    _query_dnskey_raw,
    _query_ds_dnspython,
    _query_ds_raw,
    _query_raw_with_seams,
    _query_udp,
    _resolve_nameservers,
    format_dnssec_report_csv,
    format_dnssec_report_json,
    format_dnssec_report_markdown,
    run_dnssec,
)


def test_default_timeout() -> None:
    assert DEFAULT_TIMEOUT == 5.0


def test_algorithm_names() -> None:
    assert ALGORITHM_NAMES[8] == "RSASHA256"
    assert ALGORITHM_NAMES[13] == "ED25519"
    assert 1 in ALGORITHM_NAMES


def test_digest_type_names() -> None:
    assert DIGEST_TYPE_NAMES[1] == "SHA-1"
    assert DIGEST_TYPE_NAMES[2] == "SHA-256"
    assert 4 in DIGEST_TYPE_NAMES


def test_normalize_domain_bare() -> None:
    from ethscan.dnssec import _normalize_domain
    assert _normalize_domain("example.com") == "example.com"
    assert _normalize_domain("EXAMPLE.COM") == "example.com"


def test_normalize_domain_url() -> None:
    from ethscan.dnssec import _normalize_domain
    assert _normalize_domain("https://example.com/path") == "example.com"
    assert _normalize_domain("http://sub.example.com:8080/foo") == "sub.example.com"


def test_normalize_domain_ipv6_url_strips_brackets_and_port() -> None:
    from ethscan.dnssec import _normalize_domain
    assert _normalize_domain("https://[::1]/") == "::1"
    assert _normalize_domain("https://[2001:db8::1]:8080/path") == "2001:db8::1"


def test_normalize_domain_rejects_empty_target() -> None:
    """An empty, whitespace, or scheme-only domain raises TargetSpecError."""
    from ethscan.target import TargetSpecError

    from ethscan.dnssec import _normalize_domain

    for bad in ("", "   ", "https://"):
        with pytest.raises(
            TargetSpecError, match="Could not parse host from target"
        ):
            _normalize_domain(bad)


def test_get_parent_zone() -> None:
    from ethscan.dnssec import _get_parent_zone
    assert _get_parent_zone("example.com") == "com."
    assert _get_parent_zone("sub.example.com") == "example.com."
    assert _get_parent_zone("com") == "."
    assert _get_parent_zone(".") == "."


def test_format_dnssec_report_json() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": True, "records": [], "error": None},
        "chain": [],
        "notes": [],
        "dnspython_available": False,
    }
    output = format_dnssec_report_json(data)
    assert "example.com" in output
    assert "validated" in output
    assert "true" in output.lower()


def test_format_dnssec_report_markdown_validated() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {
                    "name": "example.com.",
                    "flags": 257,
                    "protocol": 3,
                    "algorithm": 8,
                    "algorithm_name": "RSASHA256",
                    "key_tag": 12345,
                    "key_data": "abc123",
                }
            ],
            "error": None,
        },
        "ds": {
            "success": True,
            "records": [
                {
                    "name": "example.com.",
                    "key_tag": 12345,
                    "algorithm": 8,
                    "algorithm_name": "RSASHA256",
                    "digest_type": 2,
                    "digest_type_name": "SHA-256",
                    "digest": "abcdef123456",
                }
            ],
            "error": None,
        },
        "chain": [
            {"zone": "example.com", "dnskey": {"success": True, "keys": [{}], "error": None}},
            {"zone": "com", "ds": {"success": True, "records": [{}], "error": None}},
        ],
        "notes": ["Test note"],
        "dnspython_available": False,
    }
    output = format_dnssec_report_markdown(data)
    assert "# ethscan DNSSEC Validation Report" in output
    assert "example.com" in output
    assert "**Validated:** Yes" in output
    assert "## DNSKEY Records" in output
    assert "RSASHA256" in output
    assert "## DS Records (Parent Zone)" in output
    assert "SHA-256" in output
    assert "## Chain of Trust" in output
    assert "## Notes" in output
    assert "Test note" in output


def test_format_dnssec_report_markdown_unvalidated() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": True, "records": [], "error": None},
        "chain": [],
        "notes": ["No DNSKEY records found (unsigned zone)", "No DS records found at parent zone"],
        "dnspython_available": False,
    }
    output = format_dnssec_report_markdown(data)
    assert "**Validated:** No" in output
    assert "*No DNSKEY records found (unsigned zone)*" in output
    assert "*No DS records found at parent zone*" in output


def test_format_dnssec_report_markdown_query_failed() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "keys": [], "error": "no response"},
        "ds": {"success": False, "records": [], "error": "no response"},
        "chain": [],
        "notes": ["DNSKEY query failed: no response", "DS query failed: no response"],
        "dnspython_available": False,
    }
    output = format_dnssec_report_markdown(data)
    assert "*Query failed: no response*" in output


def test_run_dnssec_offline_basic(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_query_dnskey_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        return {"success": True, "keys": [{"name": "example.com.", "flags": 257, "protocol": 3, "algorithm": 8, "algorithm_name": "RSASHA256", "key_tag": 12345, "key_data": "abc123"}], "error": None}

    def mock_query_ds_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        return {"success": True, "records": [{"name": "example.com.", "key_tag": 12345, "algorithm": 8, "algorithm_name": "RSASHA256", "digest_type": 2, "digest_type_name": "SHA-256", "digest": "abcdef123456"}], "error": None}

    def mock_resolve_nameservers(domain: Any, timeout: Any) -> Any:
        return ["8.8.8.8"]

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_raw", mock_query_dnskey_raw)
    monkeypatch.setattr("ethscan.dnssec._query_ds_raw", mock_query_ds_raw)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", mock_resolve_nameservers)
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)

    results = run_dnssec("example.com", timeout=1.0)
    assert results["target"] == "example.com"
    assert results["domain"] == "example.com"
    assert results["validated"] is True
    dnskey = cast("dict[str, object]", results["dnskey"])
    assert dnskey["success"] is True
    assert len(cast("list[object]", dnskey["keys"])) == 1
    ds = cast("dict[str, object]", results["ds"])
    assert ds["success"] is True
    assert len(cast("list[object]", ds["records"])) == 1
    assert results["dnspython_available"] is False
    assert len(cast("list[object]", results["notes"])) > 0


def test_run_dnssec_no_dnspython_no_server(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_resolve_nameservers(domain: Any, timeout: Any) -> Any:
        return []

    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", mock_resolve_nameservers)
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)

    results = run_dnssec("example.com", timeout=1.0)
    assert results["target"] == "example.com"
    assert results["domain"] == "example.com"
    assert results["validated"] is False
    dnskey = cast("dict[str, object]", results["dnskey"])
    assert not dnskey["success"]
    assert "no nameservers found" in cast("str", dnskey["error"])
    assert results["dnspython_available"] is False


def test_run_dnssec_stdlib_custom_server(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[tuple[str, str, str]] = []

    def mock_query_dnskey_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        received.append(("dnskey", nameserver, domain))
        return {"success": True, "keys": [{"name": "example.com."}], "error": None}

    def mock_query_ds_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        received.append(("ds", nameserver, domain))
        return {"success": True, "records": [{"name": "example.com."}], "error": None}

    def mock_resolve_nameservers(domain: Any, timeout: Any) -> Any:
        raise AssertionError("resolver must not be used when a custom server is supplied")

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_raw", mock_query_dnskey_raw)
    monkeypatch.setattr("ethscan.dnssec._query_ds_raw", mock_query_ds_raw)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", mock_resolve_nameservers)
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)

    results = run_dnssec("example.com", server="203.0.113.5", timeout=1.0)
    assert results["validated"] is True
    assert received == [
        ("dnskey", "203.0.113.5", "example.com"),
        ("ds", "203.0.113.5", "com"),
    ]
    chain = cast("list[object]", results["chain"])
    assert len(chain) == 2
    assert cast("dict[str, object]", chain[1])["zone"] == "com"


def test_run_dnssec_with_dnspython_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_query_dnskey_dnspython(domain: Any, server: Any, timeout: Any) -> Any:
        return {"success": True, "keys": [{"name": "example.com.", "flags": 257, "protocol": 3, "algorithm": 8, "algorithm_name": "RSASHA256", "key_tag": 12345, "key_data": "abc123"}], "error": None}

    def mock_query_ds_dnspython(domain: Any, server: Any, timeout: Any) -> Any:
        return {"success": True, "records": [{"name": "example.com.", "key_tag": 12345, "algorithm": 8, "algorithm_name": "RSASHA256", "digest_type": 2, "digest_type_name": "SHA-256", "digest": "abcdef123456"}], "error": None}

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_dnspython", mock_query_dnskey_dnspython)
    monkeypatch.setattr("ethscan.dnssec._query_ds_dnspython", mock_query_ds_dnspython)
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", True)

    results = run_dnssec("example.com", server="8.8.8.8", timeout=1.0)
    assert results["target"] == "example.com"
    assert results["domain"] == "example.com"
    assert results["validated"] is True
    dnskey = cast("dict[str, object]", results["dnskey"])
    assert dnskey["success"] is True
    assert len(cast("list[object]", dnskey["keys"])) == 1
    ds = cast("dict[str, object]", results["ds"])
    assert ds["success"] is True
    assert len(cast("list[object]", ds["records"])) == 1


def test_run_dnssec_stdlib_skips_ds_for_parent_zone_dot(monkeypatch: pytest.MonkeyPatch) -> None:
    # _get_parent_zone("com") == ".", so the parent-zone DS lookup must be
    # skipped (the false branch of the ``if parent != "."`` guard) when
    # dnspython is unavailable and a custom server is supplied.
    received: list[tuple[str, str, str]] = []

    def mock_query_dnskey_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        received.append(("dnskey", nameserver, domain))
        return {"success": True, "keys": [{"name": "com."}], "error": None}

    def mock_query_ds_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        received.append(("ds", nameserver, domain))
        raise AssertionError("DS query must not be issued for parent zone '.'")

    def mock_resolve_nameservers(domain: Any, timeout: Any) -> Any:
        raise AssertionError("resolver must not be used when a custom server is supplied")

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_raw", mock_query_dnskey_raw)
    monkeypatch.setattr("ethscan.dnssec._query_ds_raw", mock_query_ds_raw)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", mock_resolve_nameservers)
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)

    results = run_dnssec("com", server="203.0.113.5", timeout=1.0)
    assert results["target"] == "com"
    assert received == [("dnskey", "203.0.113.5", "com")]
    ds = cast("dict[str, object]", results["ds"])
    assert ds["records"] == []
    assert ds["error"] is None


def test_run_dnssec_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_query_dnskey_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        return {"success": True, "keys": [], "error": None}

    def mock_query_ds_raw(nameserver: Any, domain: Any, timeout: Any) -> Any:
        return {"success": True, "records": [], "error": None}

    def mock_resolve_nameservers(domain: Any, timeout: Any) -> Any:
        return ["8.8.8.8"]

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_raw", mock_query_dnskey_raw)
    monkeypatch.setattr("ethscan.dnssec._query_ds_raw", mock_query_ds_raw)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", mock_resolve_nameservers)
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)

    results = run_dnssec("https://example.com/path", timeout=1.0)
    assert results["target"] == "https://example.com/path"
    assert results["domain"] == "example.com"

def test_format_dnssec_report_csv() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {
                    "name": "example.com.",
                    "flags": 257,
                    "protocol": 3,
                    "algorithm": 8,
                    "algorithm_name": "RSASHA256",
                    "key_tag": 12345,
                    "key_data": "abc123",
                }
            ],
            "error": None,
        },
        "ds": {
            "success": True,
            "records": [
                {
                    "name": "example.com.",
                    "key_tag": 12345,
                    "algorithm": 8,
                    "algorithm_name": "RSASHA256",
                    "digest_type": 2,
                    "digest_type_name": "SHA-256",
                    "digest": "abcdef123456",
                }
            ],
            "error": None,
        },
        "chain": [],
        "dnspython_available": False,
    }
    output = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == [
        "target",
        "domain",
        "validated",
        "record_type",
        "name",
        "flags",
        "protocol",
        "algorithm",
        "key_tag",
        "digest_type",
        "digest",
        "count",
        "success",
        "error",
    ]
    # DNSKEY record row preserves flags, protocol, algorithm and key tag
    assert reader[1] == [
        "example.com",
        "example.com",
        "true",
        "dnskey",
        "example.com.",
        "257",
        "3",
        "RSASHA256",
        "12345",
        "",
        "",
        "",
        "",
        "",
    ]
    # DS record row preserves key tag, algorithm, digest type and digest
    assert reader[2] == [
        "example.com",
        "example.com",
        "true",
        "ds",
        "example.com.",
        "",
        "",
        "RSASHA256",
        "12345",
        "SHA-256",
        "abcdef123456",
        "",
        "",
        "",
    ]
    assert len(reader) == 3


def test_format_dnssec_report_csv_unsigned() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "keys": [], "error": "no response"},
        "ds": {"success": False, "records": [], "error": "no response"},
    }
    output = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0][3] == "record_type"
    # Failed DNSKEY query still emits a status row carrying the error
    assert reader[1] == [
        "example.com",
        "example.com",
        "false",
        "dnskey",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "0",
        "false",
        "no response",
    ]
    assert reader[2] == [
        "example.com",
        "example.com",
        "false",
        "ds",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "0",
        "false",
        "no response",
    ]
    assert len(reader) == 3


def test_format_dnssec_report_csv_success_no_records() -> None:
    """A successful query that returned no records emits a status row, not a blank."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": True, "records": [], "error": None},
    }
    output = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # dnskey status row: count 0, success true, no error (unsigned zone)
    assert reader[1][3] == "dnskey"
    assert reader[1][11] == "0"
    assert reader[1][12] == "true"
    assert reader[1][13] == ""
    # ds status row
    assert reader[2][3] == "ds"
    assert reader[2][11] == "0"
    assert reader[2][12] == "true"
    assert reader[2][13] == ""
    assert len(reader) == 3


def test_format_dnssec_report_csv_chain_of_trust() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": True, "records": [], "error": None},
        "chain": [
            {
                "zone": "example.com",
                "dnskey": {"success": True, "keys": [{}], "error": None},
            },
            {
                "zone": "com",
                "ds": {"success": True, "records": [{}], "error": None},
            },
        ],
        "dnspython_available": False,
    }
    output = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # header + dnskey status + ds status + 2 chain rows
    assert len(reader) == 5
    chain_rows = [r for r in reader[1:] if r[3] == "chain"]
    assert len(chain_rows) == 2
    assert chain_rows[0][4] == "example.com"
    assert chain_rows[0][11] == "1"
    assert chain_rows[0][12] == "true"
    assert chain_rows[1][4] == "com"
    assert chain_rows[1][11] == "1"
    assert chain_rows[1][12] == "true"


def test_format_dnssec_report_csv_multiple_records() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {"name": "example.com.", "flags": 256, "protocol": 3, "algorithm_name": "RSASHA256", "key_tag": 1},
                {"name": "example.com.", "flags": 257, "protocol": 3, "algorithm_name": "RSASHA256", "key_tag": 2},
            ],
            "error": None,
        },
        "ds": {
            "success": True,
            "records": [
                {"name": "example.com.", "key_tag": 1, "algorithm_name": "RSASHA256", "digest_type_name": "SHA-256", "digest": "aaa"},
                {"name": "example.com.", "key_tag": 2, "algorithm_name": "RSASHA256", "digest_type_name": "SHA-256", "digest": "bbb"},
            ],
            "error": None,
        },
    }
    output = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # header + 2 dnskey rows + 2 ds rows
    assert len(reader) == 5
    assert [r[3] for r in reader[1:]] == ["dnskey", "dnskey", "ds", "ds"]
    assert reader[1][8] == "1"
    assert reader[2][8] == "2"
    assert reader[3][10] == "aaa"
    assert reader[4][10] == "bbb"


def test_format_dnssec_report_csv_escaping() -> None:
    """Record fields containing commas/quotes are properly escaped by csv.writer."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {
                    "name": 'ex,am"ple.com.',
                    "flags": 257,
                    "protocol": 3,
                    "algorithm_name": "RSASHA256",
                    "key_tag": 12345,
                }
            ],
            "error": None,
        },
        "ds": {
            "success": True,
            "records": [
                {
                    "name": "example.com.",
                    "key_tag": 12345,
                    "algorithm_name": "RSASHA256",
                    "digest_type_name": "SHA-256",
                    "digest": 'ab,cd"ef',
                }
            ],
            "error": None,
        },
    }
    output = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    # csv.reader un-escapes; verify round-trip preserves the original values
    assert reader[1][4] == 'ex,am"ple.com.'
    assert reader[2][10] == 'ab,cd"ef'


# EDNS0 OPT record appended to a DNSSEC-requesting query: root name, type 41,
# UDP payload size 4096, flags field with DO (0x8000) set, empty RDATA.
_OPT_DO_RECORD = b"\x00" + struct.pack(">HHIH", 41, 4096, 0x8000, 0)


def _skip_question(data: bytes, offset: int = 12) -> int:
    """Return the offset just past the single question starting at ``offset``."""
    while data[offset] != 0:
        offset += 1 + data[offset]
    return offset + 1 + 4  # root label + qtype + qclass


def test_build_dns_query() -> None:
    q = _build_dns_query("example.com", DNSKEY_QTYPE, True)
    assert struct.unpack(">H", q[2:4])[0] == 0x0100
    assert struct.unpack(">H", q[10:12])[0] == 1  # ARCOUNT
    assert q[12:] == (
        b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1) + _OPT_DO_RECORD
    )
    q2 = _build_dns_query("example.com", DS_QTYPE, False)
    assert struct.unpack(">H", q2[2:4])[0] == 0x0100
    assert struct.unpack(">H", q2[10:12])[0] == 0  # no OPT when DNSSEC not requested
    assert q2[12:] == b"\x07example\x03com\x00" + struct.pack(">HH", DS_QTYPE, 1)
    q3 = _build_dns_query("com", DNSKEY_QTYPE, True)
    assert q3[12:] == b"\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1) + _OPT_DO_RECORD
    q4 = _build_dns_query("sub.example.com", DS_QTYPE, True)
    assert q4[12:] == (
        b"\x03sub\x07example\x03com\x00" + struct.pack(">HH", DS_QTYPE, 1) + _OPT_DO_RECORD
    )


def test_build_dns_query_sets_do_bit_not_qr() -> None:
    q = _build_dns_query("example.com", DNSKEY_QTYPE, want_dnssec=True)
    _qid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", q[:12])
    # A query must never set QR (0x8000); the DO bit is carried by EDNS0.
    assert flags & 0x8000 == 0
    assert flags & 0x0100 == 0x0100  # RD set
    assert (qd, an, ns, ar) == (1, 0, 0, 1)

    offset = _skip_question(q)
    assert q[offset] == 0  # OPT owner name is the root
    rtype, udp_size, ttl, rdlen = struct.unpack(">HHIH", q[offset + 1 : offset + 11])
    assert rtype == 41  # OPT
    assert udp_size == 4096
    assert ttl & 0x8000 == 0x8000  # DO bit set
    assert rdlen == 0


def test_build_dns_query_without_dnssec_has_no_opt() -> None:
    q = _build_dns_query("example.com", DNSKEY_QTYPE, want_dnssec=False)
    _qid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", q[:12])
    assert flags == 0x0100
    assert (qd, an, ns, ar) == (1, 0, 0, 0)
    assert q[12:] == b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)


def test_parse_dns_name_basic() -> None:
    name, off = _parse_dns_name(b"\x07example\x03com\x00rest", 0)
    assert name == "example.com"
    assert off == 13
    name, off = _parse_dns_name(b"\x07example\x03com\x00", 0)
    assert name == "example.com"
    assert off == 13


def test_parse_dns_name_single_label() -> None:
    name, off = _parse_dns_name(b"\x03com\x00tail", 0)
    assert name == "com"
    assert off == 5


def test_parse_dns_name_compression() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", DNSKEY_QTYPE, 1, 3600, 10) + b"\x00" * 10
    data = header + question + answer
    name, _ = _parse_dns_name(data, 12)
    assert name == "example.com"


def test_parse_dns_name_truncated() -> None:
    name, _ = _parse_dns_name(b"\x07exa", 0)
    assert name == ""
    name, _ = _parse_dns_name(b"", 0)
    assert name == ""


def test_parse_dns_name_pointer_out_of_range() -> None:
    data = b"\xc0\xff"
    name, _ = _parse_dns_name(data, 0)
    assert name == ""


def _dnskey_response_with_key(key_data: bytes = b"\xde\xad\xbe\xef") -> bytes:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0)
    rdlen = 4 + len(key_data)
    answer = (
        b"\xc0\x0c"
        + struct.pack(">HHIH", DNSKEY_QTYPE, 1, 3600, rdlen)
        + struct.pack(">HBB", 0x0101, 3, 8)
        + key_data
    )
    return header + question + answer


def test_parse_dnskey_response_full() -> None:
    try:
        import dns  # noqa: F401
    except ImportError:
        pytest.skip("dnspython not installed")
    data = _dnskey_response_with_key()
    res = _parse_dnskey_response(data, "example.com")
    assert res["success"] is True
    assert res["error"] is None
    key = cast("list[dict[str, object]]", res["keys"])[0]
    assert key["name"] == "example.com"
    assert key["flags"] == 257
    assert key["protocol"] == 3
    assert key["algorithm"] == 8
    assert key["algorithm_name"] == "RSASHA256"
    assert key["key_tag"] == 41382
    assert key["key_data"] == "deadbeef"


def test_parse_dnskey_response_empty_key_data() -> None:
    data = _dnskey_response_with_key(b"")
    res: dict[str, Any] = _parse_dnskey_response(data, "example.com")
    assert res["success"] is True
    assert res["keys"][0]["key_data"] == ""


def test_parse_dnskey_response_response_code_error() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    data = struct.pack(">HHHHHH", 0x1234, 0x8101, 1, 0, 0, 0) + question
    res = _parse_dnskey_response(data, "example.com")
    assert res["success"] is False
    assert res["error"] == "response code 1"


def test_parse_dnskey_response_too_short() -> None:
    res = _parse_dnskey_response(b"\x00\x00", "example.com")
    assert res["success"] is False
    assert res["error"] == "response too short"


def test_parse_dnskey_response_no_answers() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    data = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0) + question
    res = _parse_dnskey_response(data, "example.com")
    assert res["success"] is True
    assert res["keys"] == []


def test_parse_dnskey_response_truncated_answer() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    # rdlength claims 20 bytes but only 4 are present; the parser slices
    # available data and still emits a key with the bytes it could read.
    ans = b"\xc0\x0c" + struct.pack(">HHIH", DNSKEY_QTYPE, 1, 3600, 20) + b"\x00\x01\x03\x08"
    data = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0) + question + ans
    res: dict[str, Any] = _parse_dnskey_response(data, "example.com")
    assert res["success"] is True
    assert len(res["keys"]) == 1
    assert res["keys"][0]["flags"] == 1
    assert res["keys"][0]["protocol"] == 3
    assert res["keys"][0]["algorithm"] == 8


def _ds_response_with_digest(digest: bytes = b"\xaa\xbb\xcc") -> bytes:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DS_QTYPE, 1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0)
    rdlen = 4 + len(digest)
    answer = (
        b"\xc0\x0c"
        + struct.pack(">HHIH", DS_QTYPE, 1, 3600, rdlen)
        + struct.pack(">HBB", 0x1234, 8, 2)
        + digest
    )
    return header + question + answer


def test_parse_ds_response_full() -> None:
    data = _ds_response_with_digest()
    res: dict[str, Any] = _parse_ds_response(data, "example.com")
    assert res["success"] is True
    rec = res["records"][0]
    assert rec["name"] == "example.com"
    assert rec["key_tag"] == 0x1234
    assert rec["algorithm"] == 8
    assert rec["algorithm_name"] == "RSASHA256"
    assert rec["digest_type"] == 2
    assert rec["digest_type_name"] == "SHA-256"
    assert rec["digest"] == "aabbcc"


def test_parse_ds_response_response_code_error() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DS_QTYPE, 1)
    data = struct.pack(">HHHHHH", 0x1234, 0x8102, 1, 0, 0, 0) + question
    res = _parse_ds_response(data, "example.com")
    assert res["success"] is False
    assert res["error"] == "response code 2"


def test_parse_ds_response_too_short() -> None:
    res = _parse_ds_response(b"\x00\x00", "example.com")
    assert res["success"] is False
    assert res["error"] == "response too short"


def test_parse_ds_response_no_answers() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DS_QTYPE, 1)
    data = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0) + question
    res = _parse_ds_response(data, "example.com")
    assert res["success"] is True
    assert res["records"] == []


def test_parse_ds_response_wrong_record_type() -> None:
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0)
    digest = b"\xaa\xbb\xcc"
    rdlen = 4 + len(digest)
    answer = (
        b"\xc0\x0c"
        + struct.pack(">HHIH", DNSKEY_QTYPE, 1, 3600, rdlen)
        + struct.pack(">HHB", 0x1234, 8, 2)
        + digest
    )
    data = header + question + answer
    res = _parse_ds_response(data, "example.com")
    assert res["success"] is True
    assert res["records"] == []


def _mock_udp_sock(recvfrom_ret: Any=None, recvfrom_exc: Any=None) -> Any:
    inst = MagicMock()
    inst.__enter__.return_value = inst
    if recvfrom_exc is not None:
        inst.recvfrom.side_effect = recvfrom_exc
    else:
        inst.recvfrom.return_value = recvfrom_ret
    return inst


def test_query_udp_success() -> None:
    with patch("ethscan.dnssec.socket.socket") as msock:
        inst = _mock_udp_sock(recvfrom_ret=(b"resp", ("1.2.3.4", 53)))
        msock.return_value = inst
        r = _query_udp("1.2.3.4", b"q", 1.0)
        assert r == b"resp"
        inst.sendto.assert_called_once_with(b"q", ("1.2.3.4", 53))
        inst.settimeout.assert_called_once_with(1.0)


def test_query_udp_timeout() -> None:
    with patch("ethscan.dnssec.socket.socket") as msock:
        inst = _mock_udp_sock(recvfrom_exc=socket.timeout())
        msock.return_value = inst
        assert _query_udp("1.2.3.4", b"q", 1.0) is None


def test_query_udp_gaierror() -> None:
    with patch("ethscan.dnssec.socket.socket") as msock:
        inst = _mock_udp_sock(recvfrom_exc=socket.gaierror())
        msock.return_value = inst
        assert _query_udp("1.2.3.4", b"q", 1.0) is None


def test_query_udp_oserror() -> None:
    with patch("ethscan.dnssec.socket.socket") as msock:
        inst = _mock_udp_sock(recvfrom_exc=OSError("boom"))
        msock.return_value = inst
        assert _query_udp("1.2.3.4", b"q", 1.0) is None


def _mock_tcp_sock(recv_side_effect: Any) -> Any:
    inst = MagicMock()
    inst.__enter__.return_value = inst
    inst.recv.side_effect = recv_side_effect
    return inst


def test_query_tcp_success(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import ethscan.dnssec as dnssec_mod

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            pass

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if n == 2:
                return struct.pack(">H", 5)
            return b"hello"

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 53))
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    r = dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0)
    assert r == b"hello"


def test_query_tcp_short_length_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import ethscan.dnssec as dnssec_mod

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            pass

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b"\x00"

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 53))
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    assert dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0) is None


def test_query_tcp_truncated_data(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import ethscan.dnssec as dnssec_mod

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            pass

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if n == 2:
                return struct.pack(">H", 10)
            if not hasattr(self, "_recv_called"):
                self._recv_called = True
                return b"ab"
            return b""

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 53))
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    assert dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0) == b"ab"


def test_query_tcp_connection_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import ethscan.dnssec as dnssec_mod

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            raise ConnectionRefusedError()

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b""

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 53))
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    assert dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0) is None


def test_query_tcp_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import ethscan.dnssec as dnssec_mod

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            raise socket.timeout()

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b""

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 53))
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    assert dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0) is None


def test_query_tcp_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    import ethscan.dnssec as dnssec_mod

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            pass

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            raise OSError("unreachable")

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            return b""

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.2.3.4", 53))
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    assert dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0) is None


# --- Family-aware transport tests for _query_udp ---


def test_query_udp_ipv6_uses_af_inet6(monkeypatch: pytest.MonkeyPatch) -> None:
    """An IPv6 nameserver resolves to an AF_INET6 UDP socket."""
    import socket

    import ethscan.dnssec as dnssec_mod

    captured: dict[str, object] = {}

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            captured["family"] = family
            captured["socktype"] = socktype
            captured["proto"] = proto

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def sendto(self, data: Any, addr: Any) -> Any:
            captured["sent"] = data
            captured["sockaddr"] = addr

        def recvfrom(self, n: Any) -> Any:
            return b"resp", ("::1", 53, 0, 0)

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET6,
                socket.SOCK_DGRAM,
                socket.IPPROTO_UDP,
                "",
                ("::1", 53, 0, 0),
            )
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    r = dnssec_mod._query_udp("::1", b"q", 1.0)
    assert r == b"resp"
    assert captured["family"] == socket.AF_INET6
    assert captured["sockaddr"] == ("::1", 53, 0, 0)


def test_query_udp_ipv4_uses_af_inet(monkeypatch: pytest.MonkeyPatch) -> None:
    """An IPv4 nameserver resolves to an AF_INET UDP socket."""
    import socket

    import ethscan.dnssec as dnssec_mod

    captured: dict[str, object] = {}

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            captured["family"] = family

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def sendto(self, data: Any, addr: Any) -> Any:
            captured["sockaddr"] = addr

        def recvfrom(self, n: Any) -> Any:
            return b"resp", ("1.2.3.4", 53)

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET,
                socket.SOCK_DGRAM,
                socket.IPPROTO_UDP,
                "",
                ("1.2.3.4", 53),
            )
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    r = dnssec_mod._query_udp("1.2.3.4", b"q", 1.0)
    assert r == b"resp"
    assert captured["family"] == socket.AF_INET
    assert captured["sockaddr"] == ("1.2.3.4", 53)


def test_query_udp_getaddrinfo_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """getaddrinfo OSError is reported as None."""
    import socket

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: (_ for _ in ()).throw(socket.gaierror("name resolution failed")),
    )

    r = dnssec_mod._query_udp("bad.host", b"q", 1.0)
    assert r is None


def test_query_udp_empty_getaddrinfo_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty getaddrinfo result is reported as None."""
    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [],
    )

    r = dnssec_mod._query_udp("bad.host", b"q", 1.0)
    assert r is None


# --- Family-aware transport tests for _query_tcp ---


def test_query_tcp_ipv6_uses_af_inet6(monkeypatch: pytest.MonkeyPatch) -> None:
    """An IPv6 nameserver resolves to an AF_INET6 TCP socket via getaddrinfo."""
    import socket

    import ethscan.dnssec as dnssec_mod

    captured: dict[str, object] = {}

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            captured["family"] = family
            captured["socktype"] = socktype
            captured["proto"] = proto

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            captured["sockaddr"] = addr

        def sendall(self, data: Any) -> Any:
            captured["sent"] = data

        def recv(self, n: Any) -> Any:
            if n == 2:
                return struct.pack(">H", 5)
            return b"hello"

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("::1", 53, 0, 0),
            )
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    r = dnssec_mod._query_tcp("::1", b"q", 1.0)
    assert r == b"hello"
    assert captured["family"] == socket.AF_INET6


def test_query_tcp_ipv4_uses_af_inet(monkeypatch: pytest.MonkeyPatch) -> None:
    """An IPv4 nameserver resolves to an AF_INET TCP socket via getaddrinfo."""
    import socket

    import ethscan.dnssec as dnssec_mod

    captured: dict[str, object] = {}

    class FakeSock:
        def __init__(self, family: Any, socktype: Any, proto: Any) -> None:
            captured["family"] = family

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            pass

        def settimeout(self, timeout: Any) -> Any:
            pass

        def connect(self, addr: Any) -> Any:
            pass

        def sendall(self, data: Any) -> Any:
            pass

        def recv(self, n: Any) -> Any:
            if n == 2:
                return struct.pack(">H", 5)
            return b"hello"

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("1.2.3.4", 53),
            )
        ],
    )
    monkeypatch.setattr("ethscan.dnssec.socket.socket", FakeSock)

    r = dnssec_mod._query_tcp("1.2.3.4", b"q", 1.0)
    assert r == b"hello"
    assert captured["family"] == socket.AF_INET


def test_query_tcp_getaddrinfo_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """getaddrinfo OSError is reported as None."""
    import socket

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: (_ for _ in ()).throw(socket.gaierror("name resolution failed")),
    )

    r = dnssec_mod._query_tcp("bad.host", b"q", 1.0)
    assert r is None


def test_query_tcp_empty_getaddrinfo_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty getaddrinfo result is reported as None."""
    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(
        "ethscan.dnssec.socket.getaddrinfo",
        lambda *a, **kw: [],
    )

    r = dnssec_mod._query_tcp("bad.host", b"q", 1.0)
    assert r is None


def test_resolve_nameservers_success() -> None:
    previous = socket.getdefaulttimeout()
    with patch("ethscan.dnssec.socket.getaddrinfo") as m, \
         patch("ethscan.dnssec.socket.setdefaulttimeout") as mset:
        m.return_value = [
            (2, 1, 6, "", ("9.9.9.9", 53)),
            (2, 1, 6, "", ("8.8.8.8", 53)),
            (2, 1, 6, "", ("9.9.9.9", 53)),
        ]
        r = _resolve_nameservers("example.com", 1.0)
        assert sorted(r) == ["8.8.8.8", "9.9.9.9"]
        assert mset.call_args_list == [call(1.0), call(previous)]


def test_resolve_nameservers_gaierror() -> None:
    with patch("ethscan.dnssec.socket.getaddrinfo", side_effect=socket.gaierror()):
        assert _resolve_nameservers("bad.invalid", 1.0) == []


def test_resolve_nameservers_timeout() -> None:
    with patch("ethscan.dnssec.socket.getaddrinfo", side_effect=socket.timeout()):
        assert _resolve_nameservers("bad.invalid", 1.0) == []


def test_resolve_nameservers_restores_default_socket_timeout() -> None:
    """_resolve_nameservers restores the default socket timeout it temporarily set.

    The helper switches the process-wide default timeout for its own lookup and
    must restore it afterwards, so a later test does not inherit a 2s (or
    other) default timeout from this call.
    """

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("blocked")

    with patch("ethscan.dnssec.socket.getaddrinfo", blocked):
        previous = socket.getdefaulttimeout()
        socket.setdefaulttimeout(123.0)
        try:
            assert _resolve_nameservers("example.invalid", 1.0) == []
            assert socket.getdefaulttimeout() == 123.0
        finally:
            socket.setdefaulttimeout(previous)


_MINIMAL_DNS_RESPONSE = struct.pack(">HHHHHH", 0x1234, 0x8180, 0, 0, 0, 0)
_TRUNCATED_DNS_RESPONSE = _MINIMAL_DNS_RESPONSE[:2] + b"\x83\x80" + _MINIMAL_DNS_RESPONSE[4:]


def test_query_dnskey_raw_udp_success() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=_MINIMAL_DNS_RESPONSE) as mudp, \
         patch("ethscan.dnssec._parse_dnskey_response", return_value={"success": True, "keys": [], "error": None}) as mp:
        r = _query_dnskey_raw("1.2.3.4", "example.com", 1.0)
        assert r == {"success": True, "keys": [], "error": None}
        mudp.assert_called_once_with("1.2.3.4", ANY, 1.0)
        mp.assert_called_once_with(_MINIMAL_DNS_RESPONSE, "example.com")


def test_query_dnskey_raw_udp_truncated_falls_back_to_tcp() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=_TRUNCATED_DNS_RESPONSE) as mudp, \
         patch("ethscan.dnssec._query_tcp", return_value=_MINIMAL_DNS_RESPONSE) as mtcp, \
         patch("ethscan.dnssec._parse_dnskey_response", return_value={"success": True, "keys": [1], "error": None}) as mp:
        r = _query_dnskey_raw("1.2.3.4", "example.com", 1.0)
        assert r == {"success": True, "keys": [1], "error": None}
        mudp.assert_called_once_with("1.2.3.4", ANY, 1.0)
        mtcp.assert_called_once_with("1.2.3.4", ANY, 1.0)
        mp.assert_called_once_with(_MINIMAL_DNS_RESPONSE, "example.com")


def test_is_truncated_response() -> None:
    assert _is_truncated_response(_TRUNCATED_DNS_RESPONSE) is True
    assert _is_truncated_response(_MINIMAL_DNS_RESPONSE) is False
    assert _is_truncated_response(None) is False
    assert _is_truncated_response(b"ab") is False
    assert _is_truncated_response(b"abc") is False


def test_query_dnskey_raw_udp_none_falls_back_to_tcp() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=None), \
         patch("ethscan.dnssec._query_tcp", return_value=b"tcPresp") as mtcp, \
         patch("ethscan.dnssec._parse_dnskey_response", return_value={"success": True, "keys": [1], "error": None}):
        r = _query_dnskey_raw("1.2.3.4", "example.com", 1.0)
        assert r["success"] is True
        mtcp.assert_called_once_with("1.2.3.4", ANY, 1.0)


def test_query_dnskey_raw_udp_oversize_falls_back_to_tcp() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=b"x" * 600), \
         patch("ethscan.dnssec._query_tcp", return_value=b"tcPresp") as mtcp, \
         patch("ethscan.dnssec._parse_dnskey_response", return_value={"success": True, "keys": [], "error": None}):
        _query_dnskey_raw("1.2.3.4", "example.com", 1.0)
        mtcp.assert_called_once()


def test_query_dnskey_raw_both_none() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=None), \
         patch("ethscan.dnssec._query_tcp", return_value=None):
        r = _query_dnskey_raw("1.2.3.4", "example.com", 1.0)
        assert r == {"success": False, "keys": [], "error": "no response"}


def test_query_ds_raw_udp_success() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=_MINIMAL_DNS_RESPONSE) as mudp, \
         patch("ethscan.dnssec._parse_ds_response", return_value={"success": True, "records": [], "error": None}) as mp:
        r = _query_ds_raw("1.2.3.4", "example.com", 1.0)
        assert r == {"success": True, "records": [], "error": None}
        mudp.assert_called_once_with("1.2.3.4", ANY, 1.0)
        mp.assert_called_once_with(_MINIMAL_DNS_RESPONSE, "example.com")


def test_query_ds_raw_udp_truncated_falls_back_to_tcp() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=_TRUNCATED_DNS_RESPONSE) as mudp, \
         patch("ethscan.dnssec._query_tcp", return_value=_MINIMAL_DNS_RESPONSE) as mtcp, \
         patch("ethscan.dnssec._parse_ds_response", return_value={"success": True, "records": [1], "error": None}) as mp:
        r = _query_ds_raw("1.2.3.4", "example.com", 1.0)
        assert r == {"success": True, "records": [1], "error": None}
        mudp.assert_called_once_with("1.2.3.4", ANY, 1.0)
        mtcp.assert_called_once_with("1.2.3.4", ANY, 1.0)
        mp.assert_called_once_with(_MINIMAL_DNS_RESPONSE, "example.com")


def test_query_ds_raw_udp_none_falls_back_to_tcp() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=None), \
         patch("ethscan.dnssec._query_tcp", return_value=b"tcPresp") as mtcp, \
         patch("ethscan.dnssec._parse_ds_response", return_value={"success": True, "records": [1], "error": None}):
        r = _query_ds_raw("1.2.3.4", "example.com", 1.0)
        assert r["success"] is True
        mtcp.assert_called_once()


def test_query_ds_raw_both_none() -> None:
    with patch("ethscan.dnssec._query_udp", return_value=None), \
         patch("ethscan.dnssec._query_tcp", return_value=None):
        r = _query_ds_raw("1.2.3.4", "example.com", 1.0)
        assert r == {"success": False, "records": [], "error": "no response"}


def test_run_dnssec_dnspython_dnskey_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", True)
    monkeypatch.setattr(
        "ethscan.dnssec._query_dnskey_dnspython",
        lambda domain, server, timeout: {"success": False, "keys": [], "error": "boom"},
    )
    monkeypatch.setattr(
        "ethscan.dnssec._query_ds_dnspython",
        lambda domain, server, timeout: {"success": False, "records": [], "error": "boom"},
    )
    results: dict[str, Any] = run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is False
    assert results["dnspython_available"] is True
    assert any("DNSKEY query failed: boom" in n for n in results["notes"])
    assert any("DS query failed: boom" in n for n in results["notes"])
    assert len(results["chain"]) == 1


def test_run_dnssec_dnspython_unsigned_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", True)
    monkeypatch.setattr(
        "ethscan.dnssec._query_dnskey_dnspython",
        lambda domain, server, timeout: {"success": True, "keys": [], "error": None},
    )
    monkeypatch.setattr(
        "ethscan.dnssec._query_ds_dnspython",
        lambda domain, server, timeout: {"success": True, "records": [], "error": None},
    )
    results: dict[str, Any] = run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is False
    assert any("No DNSKEY records found (unsigned zone)" in n for n in results["notes"])
    assert any("No DS records found at parent" in n for n in results["notes"])
    assert len(results["chain"]) == 1


def test_run_dnssec_single_label_no_ds_query(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", True)
    called = {"ds": False}

    def fake_dnskey(domain: Any, server: Any, timeout: Any) -> Any:
        return {"success": True, "keys": [{"name": "com."}], "error": None}

    def fake_ds(domain: Any, server: Any, timeout: Any) -> Any:
        called["ds"] = True
        return {"success": True, "records": [], "error": None}

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_dnspython", fake_dnskey)
    monkeypatch.setattr("ethscan.dnssec._query_ds_dnspython", fake_ds)
    results: dict[str, Any] = run_dnssec("com", timeout=1.0)
    assert results["validated"] is True
    assert results["domain"] == "com"
    assert called["ds"] is False
    assert len(results["chain"]) == 1


def test_run_dnssec_stdlib_nameservers_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", lambda domain, timeout: ["8.8.8.8"])
    monkeypatch.setattr(
        "ethscan.dnssec._query_dnskey_raw",
        lambda ns, domain, timeout: {"success": True, "keys": [1], "error": None},
    )
    monkeypatch.setattr(
        "ethscan.dnssec._query_ds_raw",
        lambda ns, domain, timeout: {"success": True, "records": [1], "error": None},
    )
    results: dict[str, Any] = run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is True
    assert results["dnspython_available"] is False
    assert any("dnspython not installed" in n for n in results["notes"])
    assert len(results["chain"]) == 2


def test_run_dnssec_stdlib_ds_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", lambda domain, timeout: ["8.8.8.8"])
    monkeypatch.setattr(
        "ethscan.dnssec._query_dnskey_raw",
        lambda ns, domain, timeout: {"success": True, "keys": [1], "error": None},
    )
    monkeypatch.setattr(
        "ethscan.dnssec._query_ds_raw",
        lambda ns, domain, timeout: {"success": False, "records": [], "error": "no parent"},
    )
    results: dict[str, Any] = run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is True
    assert any("DS query failed: no parent" in n for n in results["notes"])
    assert len(results["chain"]) == 1


def test_run_dnssec_no_nameservers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", False)
    monkeypatch.setattr("ethscan.dnssec._resolve_nameservers", lambda domain, timeout: [])
    results: dict[str, Any] = run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is False
    assert results["dnskey"]["error"] == "no nameservers found"
    assert results["ds"]["error"] == "no nameservers found"
    assert any("no nameservers found" in n for n in results["notes"])


def test_run_dnssec_custom_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.dnssec.DNS_AVAILABLE", True)
    received = {}

    def fake_dnskey(domain: Any, server: Any, timeout: Any) -> Any:
        received["server"] = server
        return {"success": True, "keys": [{"name": "example.com."}], "error": None}

    def fake_ds(domain: Any, server: Any, timeout: Any) -> Any:
        received["ds_server"] = server
        return {"success": True, "records": [{"name": "example.com."}], "error": None}

    monkeypatch.setattr("ethscan.dnssec._query_dnskey_dnspython", fake_dnskey)
    monkeypatch.setattr("ethscan.dnssec._query_ds_dnspython", fake_ds)
    run_dnssec("example.com", server="9.9.9.9", timeout=1.0)
    assert received["server"] == "9.9.9.9"
    assert received["ds_server"] == "9.9.9.9"


def test_markdown_escape() -> None:
    assert _markdown_escape("a|b") == "a\\|b"
    assert _markdown_escape("a\nb") == "a b"
    assert _markdown_escape(None) == "None"
    assert _markdown_escape(42) == "42"
    assert _markdown_escape("plain") == "plain"


def test_format_dnssec_report_markdown_dnskey_unsigned() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": False, "records": [], "error": "no response"},
        "chain": [],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_markdown(data)
    assert "*No DNSKEY records found (unsigned zone)*" in out
    assert "*Query failed: no response*" in out


def test_format_dnssec_report_markdown_ds_no_records() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": True, "records": [], "error": None},
        "chain": [],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_markdown(data)
    assert "*No DS records found at parent zone*" in out


def test_format_dnssec_report_markdown_chain_errors() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "keys": [], "error": "boom"},
        "ds": {"success": False, "records": [], "error": "boom"},
        "chain": [
            {"zone": "example.com", "dnskey": {"success": False, "keys": [], "error": "boom"}},
            {"zone": "com", "ds": {"success": False, "records": [], "error": "boom"}},
        ],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_markdown(data)
    assert "**DNSKEY Error:** boom" in out
    assert "**DS Error:** boom" in out


def test_format_dnssec_report_markdown_chain_unsigned() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "keys": [], "error": "boom"},
        "ds": {"success": False, "records": [], "error": "boom"},
        "chain": [
            {"zone": "example.com", "dnskey": {"success": True, "keys": [], "error": None}},
            {"zone": "com", "ds": {"success": True, "records": [], "error": None}},
        ],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_markdown(data)
    assert "**DNSKEYs:** None (unsigned)" in out
    assert "**DS Records:** None" in out


def test_format_dnssec_report_markdown_key_tag_none_and_pipe_escape() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {
                    "name": "ex|am.com.",
                    "flags": 256,
                    "protocol": 3,
                    "algorithm_name": "RSASHA256",
                    "key_tag": None,
                }
            ],
            "error": None,
        },
        "ds": {"success": True, "records": [], "error": None},
        "chain": [],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_markdown(data)
    assert "ex\\|am.com." in out
    assert "| None |" in out


def test_format_dnssec_report_csv_chain_rows() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": True, "records": [], "error": None},
        "chain": [
            {"zone": "example.com", "dnskey": {"success": True, "keys": [{"name": "x"}], "error": None}},
            {"zone": "com", "ds": {"success": True, "records": [{"name": "y"}], "error": None}},
        ],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(out)))
    assert len(reader) == 5
    assert [r[3] for r in reader[1:]] == ["dnskey", "ds", "chain", "chain"]
    assert reader[3][4] == "example.com"
    assert reader[3][11] == "1"
    assert reader[3][12] == "true"
    assert reader[4][4] == "com"
    assert reader[4][11] == "1"
    assert reader[4][12] == "true"


def test_format_dnssec_report_csv_dnskey_no_key_tag() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {
                    "name": "ex,am.com.",
                    "flags": 256,
                    "protocol": 3,
                    "algorithm_name": "RSASHA256",
                    "key_tag": None,
                }
            ],
            "error": None,
        },
        "ds": {"success": True, "records": [], "error": None},
        "chain": [],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_csv(data)
    reader = list(csv.reader(io.StringIO(out)))
    assert reader[1][4] == "ex,am.com."
    assert reader[1][8] == "None"


def test_format_dnssec_report_json_with_chain() -> None:
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {"success": True, "keys": [{"name": "example.com."}], "error": None},
        "ds": {"success": True, "records": [{"name": "example.com."}], "error": None},
        "chain": [
            {"zone": "example.com", "dnskey": {"success": True, "keys": [{}], "error": None}},
            {"zone": "com", "ds": {"success": True, "records": [{}], "error": None}},
        ],
        "notes": ["note"],
        "dnspython_available": False,
    }
    out = format_dnssec_report_json(data)
    parsed = json.loads(out)
    assert parsed["validated"] is True
    assert len(parsed["chain"]) == 2
    assert parsed["notes"] == ["note"]


def test_parse_dns_name_pointer_truncated() -> None:
    """Compression pointer with only one byte remaining hits the truncated break."""
    name, off = _parse_dns_name(b"\xc0", 0)
    assert name == ""
    assert off == 2


def test_parse_dns_name_invalid_length_bits() -> None:
    """Label length with high bits set but not a pointer stops parsing."""
    name, off = _parse_dns_name(b"\x40\x00", 0)
    assert name == ""
    assert off == 1


def test_parse_dnskey_response_truncated_key_data() -> None:
    """DNSKEY answer claiming more rdlength bytes than present stops at line 283."""
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DNSKEY_QTYPE, 1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0)
    # Compressed name, type DNSKEY, class IN, ttl 3600, rdlength 100, but 1 byte follows.
    answer = b"\xc0\x0c" + struct.pack(">HHIH", DNSKEY_QTYPE, 1, 3600, 100) + b"\x00"
    data = header + question + answer
    res = _parse_dnskey_response(data, "example.com")
    assert res["success"] is True
    assert res["keys"] == []


def test_parse_ds_response_truncated_key_data() -> None:
    """DS answer claiming more rdlength bytes than present stops at line 348."""
    question = b"\x07example\x03com\x00" + struct.pack(">HH", DS_QTYPE, 1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8000, 1, 1, 0, 0)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", DS_QTYPE, 1, 3600, 100) + b"\x00"
    data = header + question + answer
    res = _parse_ds_response(data, "example.com")
    assert res["success"] is True
    assert res["records"] == []


def test_query_dnskey_dnspython_success(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_dns = MagicMock()
    mock_rdata = MagicMock()
    mock_rdata.rdtype = mock_dns.rdatatype.DNSKEY
    mock_rdata.flags = 257
    mock_rdata.protocol = 3
    mock_rdata.algorithm = 8
    cast(Any, mock_rdata.__str__).return_value = "dummy deadbeef"
    mock_answer = MagicMock()
    mock_answer.__iter__.return_value = [mock_rdata]
    mock_answer.name = "example.com."
    mock_response = MagicMock()
    mock_response.flags = 0
    mock_response.answer = [mock_answer]
    mock_dns.query.udp.return_value = mock_response
    mock_dns.dnssec.key_id.return_value = 4242

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = _query_dnskey_dnspython("example.com", "1.2.3.4", 1.0)
    assert r["success"] is True
    assert r["error"] is None
    assert len(r["keys"]) == 1
    assert r["keys"][0]["key_tag"] == 4242
    assert r["keys"][0]["algorithm_name"] == "RSASHA256"


def test_query_dnskey_dnspython_error(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = FakeDNSException("network down")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = _query_dnskey_dnspython("example.com", None, 1.0)
    assert r["success"] is False
    assert r["keys"] == []
    assert "network down" in r["error"]


def test_query_ds_dnspython_success(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_dns = MagicMock()
    mock_rdata = MagicMock()
    mock_rdata.rdtype = mock_dns.rdatatype.DS
    mock_rdata.key_tag = 54321
    mock_rdata.algorithm = 8
    mock_rdata.digest_type = 2
    mock_rdata.digest = b"\xaa\xbb\xcc"
    mock_answer = MagicMock()
    mock_answer.__iter__.return_value = [mock_rdata]
    mock_answer.name = "example.com."
    mock_response = MagicMock()
    mock_response.flags = 0
    mock_response.answer = [mock_answer]
    mock_dns.query.udp.return_value = mock_response

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = _query_ds_dnspython("example.com", "1.2.3.4", 1.0)
    assert r["success"] is True
    assert r["error"] is None
    assert len(r["records"]) == 1
    rec = r["records"][0]
    assert rec["key_tag"] == 54321
    assert rec["digest"] == "aabbcc"
    assert rec["digest_type_name"] == "SHA-256"


def test_query_ds_dnspython_error(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = FakeDNSException("servfail")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = _query_ds_dnspython("example.com", None, 1.0)
    assert r["success"] is False
    assert r["records"] == []
    assert "servfail" in r["error"]


def test_query_dnskey_dnspython_tcp_fallback_on_truncated_udp(monkeypatch: pytest.MonkeyPatch) -> None:
    """A UDP reply with the TC flag 0x0200 triggers a TCP retry and uses TCP data."""
    mock_dns = MagicMock()
    mock_dns.resolver.Resolver.return_value.nameservers = ["1.2.3.4"]

    def make_answer() -> MagicMock:
        rdata = MagicMock()
        rdata.rdtype = mock_dns.rdatatype.DNSKEY
        rdata.flags = 257
        rdata.protocol = 3
        rdata.algorithm = 8
        cast(Any, rdata.__str__).return_value = "dummy deadbeef"
        answer = MagicMock()
        answer.__iter__.return_value = [rdata]
        answer.name = "example.com."
        return answer

    truncated = MagicMock()
    truncated.flags = 0x0200
    truncated.answer = []

    tcp_response = MagicMock()
    tcp_response.flags = 0
    tcp_response.answer = [make_answer()]

    mock_dns.query.udp.return_value = truncated
    mock_dns.query.tcp.return_value = tcp_response
    mock_dns.dnssec.key_id.return_value = 4242

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = _query_dnskey_dnspython("example.com", "1.2.3.4", 1.0, port=5353)
    assert r["success"] is True
    assert r["error"] is None
    assert len(r["keys"]) == 1
    assert r["keys"][0]["key_tag"] == 4242
    # The truncated UDP answer is never used; TCP supplied the records.
    mock_dns.query.udp.assert_called_once()
    mock_dns.query.tcp.assert_called_once()
    args, kwargs = mock_dns.query.tcp.call_args
    assert args[1] == "1.2.3.4"
    assert kwargs["timeout"] == 1.0
    assert kwargs["port"] == 5353


def test_query_ds_dnspython_tcp_fallback_on_truncated_udp(monkeypatch: pytest.MonkeyPatch) -> None:
    """A UDP reply with the TC flag 0x0200 triggers a TCP retry and uses TCP data."""
    mock_dns = MagicMock()
    mock_dns.resolver.Resolver.return_value.nameservers = ["1.2.3.4"]

    def make_answer() -> MagicMock:
        rdata = MagicMock()
        rdata.rdtype = mock_dns.rdatatype.DS
        rdata.key_tag = 54321
        rdata.algorithm = 8
        rdata.digest_type = 2
        rdata.digest = b"\xaa\xbb\xcc"
        answer = MagicMock()
        answer.__iter__.return_value = [rdata]
        answer.name = "example.com."
        return answer

    truncated = MagicMock()
    truncated.flags = 0x0200
    truncated.answer = []

    tcp_response = MagicMock()
    tcp_response.flags = 0
    tcp_response.answer = [make_answer()]

    mock_dns.query.udp.return_value = truncated
    mock_dns.query.tcp.return_value = tcp_response

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = _query_ds_dnspython("example.com", "1.2.3.4", 1.0, port=5353)
    assert r["success"] is True
    assert r["error"] is None
    assert len(r["records"]) == 1
    rec = r["records"][0]
    assert rec["key_tag"] == 54321
    assert rec["digest"] == "aabbcc"
    # The truncated UDP answer is never used; TCP supplied the records.
    mock_dns.query.udp.assert_called_once()
    mock_dns.query.tcp.assert_called_once()
    args, kwargs = mock_dns.query.tcp.call_args
    assert args[1] == "1.2.3.4"
    assert kwargs["timeout"] == 1.0
    assert kwargs["port"] == 5353




def _build_dnskey_tcp_fallback_mocks() -> tuple[Any, Any]:
    """Shared mocked `dns` for the DNSKEY TCP-fallback control/mutation tests."""
    mock_dns = MagicMock()
    mock_dns.resolver.Resolver.return_value.nameservers = ["1.2.3.4"]

    def make_answer() -> MagicMock:
        rdata = MagicMock()
        rdata.rdtype = mock_dns.rdatatype.DNSKEY
        rdata.flags = 257
        rdata.protocol = 3
        rdata.algorithm = 8
        cast(Any, rdata.__str__).return_value = "dummy deadbeef"
        answer = MagicMock()
        answer.__iter__.return_value = [rdata]
        answer.name = "example.com."
        return answer

    truncated = MagicMock()
    truncated.flags = 0x0200
    truncated.answer = []

    tcp_response = MagicMock()
    tcp_response.flags = 0
    tcp_response.answer = [make_answer()]

    mock_dns.query.udp.return_value = truncated
    mock_dns.query.tcp.return_value = tcp_response
    mock_dns.dnssec.key_id.return_value = 4242
    return mock_dns, truncated


def test_query_dnskey_dnspython_tcp_fallback_detects_dropped_tcp_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: TCP retry supplies the key; mutation (tcp=udp) drops it."""
    mock_dns, truncated = _build_dnskey_tcp_fallback_mocks()
    import ethscan.dnssec as dnssec_mod

    # Control: normal TCP path → TCP-derived key present.
    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r_ctrl: dict[str, Any] = _query_dnskey_dnspython("example.com", "1.2.3.4", 1.0, port=5353)
    assert r_ctrl["success"] is True
    assert len(r_ctrl["keys"]) == 1
    assert r_ctrl["keys"][0]["key_tag"] == 4242

    # Mutation: drop the TCP retry (tcp returns the truncated UDP response).
    mock_dns.query.tcp.return_value = truncated
    r_mut: dict[str, Any] = _query_dnskey_dnspython("example.com", "1.2.3.4", 1.0, port=5353)
    # The TCP-derived key must be absent when the retry is dropped.
    assert not (r_mut.get("success") is True and len(r_mut.get("keys", [])) == 1
                and r_mut["keys"][0].get("key_tag") == 4242)


def _build_ds_tcp_fallback_mocks() -> tuple[Any, Any]:
    """Shared mocked `dns` for the DS TCP-fallback control/mutation tests."""
    mock_dns = MagicMock()
    mock_dns.resolver.Resolver.return_value.nameservers = ["1.2.3.4"]

    def make_answer() -> MagicMock:
        rdata = MagicMock()
        rdata.rdtype = mock_dns.rdatatype.DS
        rdata.key_tag = 54321
        rdata.algorithm = 8
        rdata.digest_type = 2
        rdata.digest = b"\xaa\xbb\xcc"
        answer = MagicMock()
        answer.__iter__.return_value = [rdata]
        answer.name = "example.com."
        return answer

    truncated = MagicMock()
    truncated.flags = 0x0200
    truncated.answer = []

    tcp_response = MagicMock()
    tcp_response.flags = 0
    tcp_response.answer = [make_answer()]

    mock_dns.query.udp.return_value = truncated
    mock_dns.query.tcp.return_value = tcp_response
    return mock_dns, truncated


def test_query_ds_dnspython_tcp_fallback_detects_dropped_tcp_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: TCP retry supplies the record; mutation (tcp=udp) drops it."""
    mock_dns, truncated = _build_ds_tcp_fallback_mocks()
    import ethscan.dnssec as dnssec_mod

    # Control: normal TCP path → TCP-derived record present.
    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r_ctrl: dict[str, Any] = _query_ds_dnspython("example.com", "1.2.3.4", 1.0, port=5353)
    assert r_ctrl["success"] is True
    assert len(r_ctrl["records"]) == 1
    assert r_ctrl["records"][0]["key_tag"] == 54321
    assert r_ctrl["records"][0]["digest"] == "aabbcc"

    # Mutation: drop the TCP retry (tcp returns the truncated UDP response).
    mock_dns.query.tcp.return_value = truncated
    r_mut: dict[str, Any] = _query_ds_dnspython("example.com", "1.2.3.4", 1.0, port=5353)
    # The TCP-derived record must be absent when the retry is dropped.
    assert not (r_mut.get("success") is True and len(r_mut.get("records", [])) == 1
                and r_mut["records"][0].get("key_tag") == 54321
                and r_mut["records"][0].get("digest") == "aabbcc")



def test_format_dnssec_report_markdown_ds_query_failed_unknown_error() -> None:
    """DS failure with no error string emits 'unknown error'."""
    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": [], "error": None},
        "ds": {"success": False, "records": [], "error": None},
        "chain": [],
        "notes": [],
        "dnspython_available": False,
    }
    out = format_dnssec_report_markdown(data)
    assert "*Query failed: unknown error*" in out


def test_dnssec_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test DNS_AVAILABLE is False when dns modules are missing."""
    import sys
    from importlib import reload

    # Remove dns modules if present
    for mod in list(sys.modules):
        if mod.startswith("dns."):
            monkeypatch.delitem(sys.modules, mod, raising=False)
    monkeypatch.setitem(sys.modules, "dns", None)
    sys.modules.pop("ethscan.dnssec", None)

    try:
        import ethscan.dnssec as dnssec_mod
        reload(dnssec_mod)
        assert dnssec_mod.DNS_AVAILABLE is False
    finally:
        sys.modules.pop("ethscan.dnssec", None)


ESCAPE_TYPES = [
    pytest.param(IndexError, id="indexerror"),
    pytest.param(AttributeError, id="attributeerror"),
    pytest.param(KeyError, id="keyerror"),
]


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_query_dnskey_dnspython_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """_query_dnskey_dnspython returns a failure dict instead of raising unlisted exceptions (line 404)."""
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = exc("boom")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = dnssec_mod._query_dnskey_dnspython("example.com", None, 1.0)
    assert r["success"] is False
    assert r["keys"] == []
    assert "boom" in r["error"]


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_query_ds_dnspython_swallows_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """_query_ds_dnspython returns a failure dict instead of raising unlisted exceptions (line 436)."""
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = exc("boom")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = dnssec_mod._query_ds_dnspython("example.com", None, 1.0)
    assert r["success"] is False
    assert r["records"] == []
    assert "boom" in r["error"]


@pytest.mark.parametrize("exc", ESCAPE_TYPES)
def test_run_dnssec_does_not_crash_on_unlisted_exceptions(monkeypatch: pytest.MonkeyPatch, exc: Any) -> None:
    """run_dnssec reports a failed DNSKEY/DS query instead of crashing on unlisted exceptions."""
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = exc("boom")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    monkeypatch.setattr(dnssec_mod, "DNS_AVAILABLE", True)

    results: dict[str, Any] = dnssec_mod.run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is False
    assert any("DNSKEY query failed" in n for n in results["notes"])


class Hostile(Exception):
    """An exception type the resolver tuple does not name.

    ``IndexError``/``AttributeError``/``KeyError`` are all members of the
    tuple the guards used to list, so a test that raises one of them passes
    trivially and never demonstrates the seam. A hostile resolver/server can
    raise any type at all, so the regression is demonstrated with a type that
    was never in the tuple.
    """


def test_query_dnskey_dnspython_swallows_hostile_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    """_query_dnskey_dnspython returns a failure dict when the transport raises an unlisted type."""
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = Hostile("hostile")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = dnssec_mod._query_dnskey_dnspython("example.com", None, 1.0)
    assert r["success"] is False
    assert r["keys"] == []
    assert "hostile" in r["error"]


def test_query_ds_dnspython_swallows_hostile_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    """_query_ds_dnspython returns a failure dict when the transport raises an unlisted type."""
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = Hostile("hostile")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    r: dict[str, Any] = dnssec_mod._query_ds_dnspython("example.com", None, 1.0)
    assert r["success"] is False
    assert r["records"] == []
    assert "hostile" in r["error"]


def test_run_dnssec_does_not_crash_on_hostile_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    """run_dnssec reports a failed DNSKEY/DS query instead of crashing on an unlisted exception."""
    mock_dns = MagicMock()

    class FakeDNSException(Exception):
        pass

    mock_dns.exception.DNSException = FakeDNSException
    mock_dns.query.udp.side_effect = Hostile("hostile")

    import ethscan.dnssec as dnssec_mod

    monkeypatch.setattr(dnssec_mod, "dns", mock_dns, raising=False)
    monkeypatch.setattr(dnssec_mod, "DNS_AVAILABLE", True)

    results: dict[str, Any] = dnssec_mod.run_dnssec("example.com", timeout=1.0)
    assert results["validated"] is False
    assert any("DNSKEY query failed" in n for n in results["notes"])


def test_dnssec_dns_availability_flag_false(monkeypatch: pytest.MonkeyPatch) -> None:
    """DNS_AVAILABLE is False when dns is not importable (the except branch)."""
    import sys
    from importlib import reload

    _absent = object()
    _original_dns = sys.modules.get("dns", _absent)
    monkeypatch.setitem(sys.modules, "dns", None)
    import ethscan.dnssec as dnssec_mod
    reload(dnssec_mod)
    try:
        assert dnssec_mod.DNS_AVAILABLE is False
    finally:
        if _original_dns is _absent:
            sys.modules.pop("dns", None)
        else:
            sys.modules["dns"] = cast(Any, _original_dns)
        reload(dnssec_mod)


def test_dnssec_inner_dns_import_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inner try/except when dns.enum or dns.message fail to import."""
    import sys
    from importlib import reload

    for k in list(sys.modules):
        if k.startswith("ethscan.dnssec") or k == "dnssec":
            monkeypatch.delitem(sys.modules, k, raising=False)

    import types
    fake_dns = types.ModuleType("dns")
    cast(Any, fake_dns).dnssec = types.ModuleType("dns.dnssec")
    cast(Any, fake_dns).exception = Exception
    cast(Any, fake_dns).flags = types.ModuleType("dns.flags")
    cast(Any, fake_dns).message = None  # fail inner import
    cast(Any, fake_dns).query = types.ModuleType("dns.query")
    cast(Any, fake_dns).resolver = types.SimpleNamespace()
    _absent = object()
    _dns_keys = (
        "dns",
        "dns.enum",
        "dns.message",
        "dns.dnssec",
        "dns.exception",
        "dns.flags",
        "dns.query",
        "dns.resolver",
    )
    _original: dict[str, Any] = {k: sys.modules.get(k, _absent) for k in _dns_keys}
    monkeypatch.setitem(sys.modules, "dns", fake_dns)
    monkeypatch.setitem(sys.modules, "dns.enum", types.ModuleType("dns.enum"))
    monkeypatch.setitem(sys.modules, "dns.message", None)
    monkeypatch.setitem(sys.modules, "dns.dnssec", fake_dns.dnssec)
    monkeypatch.setitem(sys.modules, "dns.exception", fake_dns.exception)
    monkeypatch.setitem(sys.modules, "dns.flags", fake_dns.flags)
    monkeypatch.setitem(sys.modules, "dns.query", fake_dns.query)
    monkeypatch.setitem(sys.modules, "dns.resolver", fake_dns.resolver)
    import ethscan.dnssec as dnssec_mod
    reload(dnssec_mod)
    try:
        assert dnssec_mod.DNS_AVAILABLE is True
    finally:
        for k in _dns_keys:
            if _original[k] is _absent:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = _original[k]
        reload(dnssec_mod)


def test_format_dnssec_report_markdown_skips_non_dicts_and_branches() -> None:
    from ethscan import dnssec

    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": ["bad", {"name": "x", "flags": 256, "protocol": 3, "algorithm_name": "RSASHA256", "key_tag": 12345}]},
        "ds": {"success": False, "error": "no ds"},
        "chain": [
            "bad",
            {
                "zone": "example.com.",
                "dnskey": {"success": True, "keys": 2},  # not a list
                "ds": {"success": True, "records": "x"},  # not a list
            },
            {
                "zone": "com.",
                "dnskey": {"success": True, "keys": [{"bad": 1}]},  # keys list has non-dict? keys is list of dicts but let us see - in our code we check if each key is dict in markdown? Looking up markdown again: in markdown for DNSKEY (line ~588-597 in our earlier view), we do iterate keys_list and if not isinstance(key,dict): continue. Also we just added a non-dict "bad" to keys_list - so we need to test that. Also in the chain case at line ~649-652, if keys_list is list we do len; else say "key(s) found" - so passing keys as int 2 hits line ~651. Similarly ds records as non-list string hits ~664.
            },
        ],
        "notes": ["note1", 123],
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "*No DNSKEY records found" not in md  # has keys
    assert "Query failed" in md


def test_format_dnssec_report_markdown_dnskey_not_dict_and_ds_not_dict() -> None:
    from ethscan import dnssec

    data = {
        "target": "t",
        "domain": "d",
        "validated": True,
        "dnskey": "bad",
        "ds": "bad",
        "chain": None,
        "notes": None,
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "unknown error" in md


def test_format_dnssec_report_csv_branches() -> None:
    from ethscan import dnssec

    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": True, "keys": ["bad", {"name": "x", "flags": 256, "protocol": 3, "algorithm_name": "RSASHA256", "key_tag": 12345}]},
        "ds": {"success": False, "error": "no ds"},
        "chain": [
            "bad",
            {
                "zone": "example.com.",
                "dnskey": {"success": True, "keys": 2},
                "ds": {"success": True, "records": "x"},
            },
        ],
    }
    csv_out = dnssec.format_dnssec_report_csv(data)
    assert "chain" in csv_out


def test_format_dnssec_report_csv_missing_keys() -> None:
    from ethscan import dnssec

    data = {
        "target": "t",
        "domain": "d",
        "validated": True,
        "dnskey": "bad",
        "ds": "bad",
        "chain": [],
    }
    csv_out = dnssec.format_dnssec_report_csv(data)
    assert "dnskey" in csv_out


def test_format_dnssec_report_csv_dnskey_non_list_keys_empty() -> None:
    from ethscan import dnssec

    data = {
        "target": "t",
        "domain": "d",
        "validated": True,
        "dnskey": {"success": False, "keys": [], "error": "fail"},
        "ds": {"success": True, "records": None},
        "chain": [{"zone": "z.", "dnskey": {"success": True}, "ds": {"success": False, "error": "x"}}],
    }
    csv_out = dnssec.format_dnssec_report_csv(data)
    assert csv_out


class HostileExc(Exception):
    pass


def test_run_dnssec_catches_hostile_exception_in_main_try(monkeypatch: pytest.MonkeyPatch) -> None:
    import ethscan.dnssec as dnssec_mod

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise HostileExc("boom")

    monkeypatch.setattr(dnssec_mod, "_query_dnskey_dnspython", boom)
    monkeypatch.setattr(dnssec_mod, "DNS_AVAILABLE", True)
    results: dict[str, Any] = dnssec_mod.run_dnssec("example.com")
    assert results["validated"] is False
    assert results["dnskey"]["success"] is False
    assert "dnssec probe failed" in str(results["dnskey"]["error"])


def test_format_dnssec_report_markdown_dnskey_success_no_keys() -> None:
    from ethscan import dnssec
    data = {
        "target": "t",
        "domain": "d",
        "validated": False,
        "dnskey": {"success": True, "keys": []},
        "ds": {"success": False},
        "chain": [],
        "notes": [],
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "*No DNSKEY records found" in md


def test_format_dnssec_report_markdown_ds_success_no_records() -> None:
    from ethscan import dnssec
    data = {
        "target": "t",
        "domain": "d",
        "validated": False,
        "dnskey": {"success": False, "error": "err"},
        "ds": {"success": True, "records": []},
        "chain": [],
        "notes": [],
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "*No DS records found" in md


def test_format_dnssec_report_markdown_chain_dnskey_keys_list_int() -> None:
    from ethscan import dnssec
    data = {
        "target": "t",
        "domain": "d",
        "validated": False,
        "dnskey": {"success": False},
        "ds": {"success": False},
        "chain": [{"zone": "com.", "dnskey": {"success": True, "keys": 3}}],
        "notes": [],
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "key(s) found" in md


def test_format_dnssec_report_markdown_chain_ds_records_not_list() -> None:
    from ethscan import dnssec
    data = {
        "target": "t",
        "domain": "d",
        "validated": False,
        "dnskey": {"success": False},
        "ds": {"success": False},
        "chain": [{"zone": "com.", "ds": {"success": True, "records": "x"}}],
        "notes": [],
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "record(s) found" in md


def test_dnssec_outer_except_on_later_import_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from importlib import reload

    for k in list(sys.modules):
        if k.startswith("ethscan.dnssec") or k == "dnssec":
            monkeypatch.delitem(sys.modules, k, raising=False)

    import types
    fake_dns = types.ModuleType("dns")
    _absent = object()
    _dns_keys = (
        "dns",
        "dns.enum",
        "dns.message",
        "dns.dnssec",
        "dns.exception",
        "dns.flags",
        "dns.query",
        "dns.resolver",
    )
    _original: dict[str, Any] = {k: sys.modules.get(k, _absent) for k in _dns_keys}
    # inner imports succeed
    monkeypatch.setitem(sys.modules, "dns", fake_dns)
    monkeypatch.setitem(sys.modules, "dns.enum", types.ModuleType("dns.enum"))
    monkeypatch.setitem(sys.modules, "dns.message", types.ModuleType("dns.message"))
    # make later import fail
    monkeypatch.setitem(sys.modules, "dns.dnssec", None)
    monkeypatch.setitem(sys.modules, "dns.exception", Exception)
    monkeypatch.setitem(sys.modules, "dns.flags", types.ModuleType("dns.flags"))
    monkeypatch.setitem(sys.modules, "dns.query", types.ModuleType("dns.query"))
    monkeypatch.setitem(sys.modules, "dns.resolver", types.SimpleNamespace())
    import ethscan.dnssec as dnssec_mod
    reload(dnssec_mod)
    try:
        assert dnssec_mod.DNS_AVAILABLE is False
    finally:
        for k in _dns_keys:
            if _original[k] is _absent:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = _original[k]
        reload(dnssec_mod)


def test_dns_reload_tests_do_not_pollute_module() -> None:
    """Regression: the reload tests above must leave ethscan.dnssec bound
    to the real dns package (identity), not a fresh reimport. Run after them."""
    pytest.importorskip("dns")
    import sys

    import ethscan.dnssec as dnssec_mod

    assert dnssec_mod.DNS_AVAILABLE is True
    assert dnssec_mod.dns is sys.modules["dns"]


def test_format_dnssec_report_markdown_ds_records_skip_non_dict() -> None:
    from ethscan import dnssec

    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "error": "no dnskey"},
        "ds": {
            "success": True,
            "records": ["not-a-dict", 42, None],
        },
        "chain": [],
        "notes": [],
    }
    md = dnssec.format_dnssec_report_markdown(data)
    assert "## DS Records (Parent Zone)" in md
    assert "| Name |" in md


def test_format_dnssec_report_csv_ds_records_skip_non_dict() -> None:
    from ethscan import dnssec

    data = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "error": "no dnskey"},
        "ds": {
            "success": True,
            "records": ["not-a-dict", {"name": "x", "key_tag": 1, "algorithm": 5, "digest_type": 2, "digest_type_name": "SHA-256", "digest": "ab"}, 42],
        },
        "chain": [],
    }
    csv_out = dnssec.format_dnssec_report_csv(data)
    assert "ds,x," in csv_out


def test_format_dnssec_report_markdown_non_dict() -> None:
    """A non-dict input to the markdown formatter is normalized to {} (ethscan/dnssec.py:615)."""
    output = format_dnssec_report_markdown(cast(Any, "not a dict"))
    assert "# ethscan DNSSEC Validation Report" in output
    assert "No" in output


def test_format_dnssec_report_csv_non_dict() -> None:
    """A non-dict input to the CSV formatter is normalized to {} (ethscan/dnssec.py:822)."""
    output = format_dnssec_report_csv(cast(Any, ["not", "a", "dict"]))
    assert "target,domain,validated,record_type,name" in output


def test_run_dnssec_forwards_port_to_dnspython(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, tuple[str | None, int]] = {}
    module_globals = run_dnssec.__globals__

    def fake_dk(domain: Any, server: Any=None, timeout: Any=DEFAULT_TIMEOUT, port: Any=53) -> Any:
        calls["dnskey"] = (server, port)
        return {"success": True, "keys": [{"flags": 257}], "error": None}

    def fake_ds(domain: Any, server: Any=None, timeout: Any=DEFAULT_TIMEOUT, port: Any=53) -> Any:
        calls["ds"] = (server, port)
        return {"success": True, "records": [{"key_tag": 1}], "error": None}

    monkeypatch.setitem(module_globals, "_query_dnskey_dnspython", fake_dk)
    monkeypatch.setitem(module_globals, "_query_ds_dnspython", fake_ds)
    monkeypatch.setitem(module_globals, "DNS_AVAILABLE", True)

    results = run_dnssec("example.com", server="::1", timeout=1.0, port=12345)
    assert calls == {"dnskey": ("::1", 12345), "ds": ("::1", 12345)}
    assert results["validated"] is True


def test_run_dnssec_3arg_dnspython_seams_still_work_with_port(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, tuple[str | None, float]] = {}
    module_globals = run_dnssec.__globals__

    def fake_dk(domain: Any, server: Any=None, timeout: Any=DEFAULT_TIMEOUT) -> Any:
        calls["dnskey"] = (server, timeout)
        return {"success": True, "keys": [{"flags": 257}], "error": None}

    def fake_ds(domain: Any, server: Any=None, timeout: Any=DEFAULT_TIMEOUT) -> Any:
        calls["ds"] = (server, timeout)
        return {"success": True, "records": [{"key_tag": 1}], "error": None}

    monkeypatch.setitem(module_globals, "_query_dnskey_dnspython", fake_dk)
    monkeypatch.setitem(module_globals, "_query_ds_dnspython", fake_ds)
    monkeypatch.setitem(module_globals, "DNS_AVAILABLE", True)

    results = run_dnssec("example.com", server="::1", timeout=1.0, port=12345)
    assert calls == {"dnskey": ("::1", 1.0), "ds": ("::1", 1.0)}
    assert results["validated"] is True


def test_run_dnssec_3arg_raw_seams_still_work_with_port(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, str, float]] = []
    module_globals = run_dnssec.__globals__

    def fake_dk(nameserver: Any, domain: Any, timeout: Any) -> Any:
        calls.append(("dnskey", nameserver, domain, timeout))
        return {"success": True, "keys": [{"flags": 257}], "error": None}

    def fake_ds(nameserver: Any, domain: Any, timeout: Any) -> Any:
        calls.append(("ds", nameserver, domain, timeout))
        return {"success": True, "records": [{"key_tag": 1}], "error": None}

    monkeypatch.setitem(module_globals, "_query_dnskey_raw", fake_dk)
    monkeypatch.setitem(module_globals, "_query_ds_raw", fake_ds)
    monkeypatch.setitem(module_globals, "DNS_AVAILABLE", False)

    results = run_dnssec("example.com", server="::1", timeout=1.0, port=12345)
    assert results["validated"] is True
    assert calls == [
        ("dnskey", "::1", "example.com", 1.0),
        ("ds", "::1", "com", 1.0),
    ]


def test_query_dnskey_dnspython_passes_port(monkeypatch: pytest.MonkeyPatch) -> None:
    dns = pytest.importorskip("dns")
    from ethscan import dnssec

    captured: dict[str, object] = {}

    def fake_udp(request: Any, host: Any, port: Any=53, timeout: Any=None, **kwargs: Any) -> Any:
        captured["host"] = host
        captured["port"] = port
        response = dns.message.make_response(request)
        rdata = dns.rdata.from_text(dns.rdataclass.IN, dns.rdatatype.DNSKEY, "257 3 8 AQIDBA==")
        rrset = dns.rrset.from_rdata(request.question[0].name, 300, rdata)
        response.answer.append(rrset)
        return response

    monkeypatch.setattr(dnssec.dns.query, "udp", fake_udp)
    result = _query_dnskey_dnspython("example.com", "::1", 1.0, port=12345)
    assert captured["host"] == "::1"
    assert captured["port"] == 12345
    assert result["success"] is True
    assert len(cast("list[object]", result["keys"])) == 1


def test_query_ds_dnspython_passes_port(monkeypatch: pytest.MonkeyPatch) -> None:
    dns = pytest.importorskip("dns")
    from ethscan import dnssec

    captured: dict[str, object] = {}

    def fake_udp(request: Any, host: Any, port: Any=53, timeout: Any=None, **kwargs: Any) -> Any:
        captured["host"] = host
        captured["port"] = port
        response = dns.message.make_response(request)
        rdata = dns.rdata.from_text(dns.rdataclass.IN, dns.rdatatype.DS, "4660 8 2 " + "aabbccdd" * 8)
        rrset = dns.rrset.from_rdata(request.question[0].name, 300, rdata)
        response.answer.append(rrset)
        return response

    monkeypatch.setattr(dnssec.dns.query, "udp", fake_udp)
    result = _query_ds_dnspython("example.com", "::1", 1.0, port=12345)
    assert captured["host"] == "::1"
    assert captured["port"] == 12345
    assert result["success"] is True
    assert len(cast("list[object]", result["records"])) == 1


def test_accepts_parameter_falls_back_when_signature_raises() -> None:
    """inspect.signature failures count as "no such parameter"."""
    assert _accepts_parameter(memoryview.cast, "port") is False


def test_accepts_parameter_detects_port_parameter() -> None:
    def with_port(nameserver: str, query: bytes, timeout: float, port: int = 53) -> None:
        return None

    def without_port(nameserver: str, query: bytes, timeout: float) -> None:
        return None

    assert _accepts_parameter(with_port, "port") is True
    assert _accepts_parameter(without_port, "port") is False
    assert _accepts_parameter(with_port, "host") is False


def test_call_transport_uses_port_when_accepted() -> None:
    captured: dict[str, object] = {}

    def fn(nameserver: str, query: bytes, timeout: float, port: int = 53) -> bytes:
        captured["port"] = port
        return b"reply"

    assert _call_transport(fn, "::1", b"query", 1.0, 12345) == b"reply"
    assert captured["port"] == 12345


def test_call_transport_omits_port_when_not_accepted() -> None:
    captured: dict[str, object] = {}

    def fn(nameserver: str, query: bytes, timeout: float) -> bytes:
        captured["args"] = (nameserver, query, timeout)
        return b"reply"

    assert _call_transport(fn, "::1", b"query", 1.0, 12345) == b"reply"
    assert captured["args"] == ("::1", b"query", 1.0)


def test_call_with_port_uses_port_when_accepted() -> None:
    captured: dict[str, object] = {}

    def fn(nameserver: str, zone: str, timeout: float, port: int = 53) -> dict[str, object]:
        captured["port"] = port
        return {"success": True}

    assert _call_with_port(fn, "::1", "example.com", 1.0, port=12345)["success"] is True
    assert captured["port"] == 12345


def test_call_with_port_omits_port_when_not_accepted() -> None:
    captured: dict[str, object] = {}

    def fn(nameserver: str, zone: str, timeout: float) -> dict[str, object]:
        captured["args"] = (nameserver, zone, timeout)
        return {"success": True}

    assert _call_with_port(fn, "::1", "example.com", 1.0, port=12345)["success"] is True
    assert captured["args"] == ("::1", "example.com", 1.0)


def test_query_raw_with_seams_retries_with_port_on_type_error() -> None:
    """The except branch re-adds ``port`` when the callable accepts it."""
    calls: list[int] = []

    def fn(nameserver: str, zone: str, timeout: float, port: int = 53) -> dict[str, object]:
        calls.append(port)
        raise TypeError("boom")
        return {}

    with pytest.raises(TypeError):
        _query_raw_with_seams(
            fn,
            "ns",
            "zone",
            1.0,
            lambda *args, **kwargs: None,
            lambda *args, **kwargs: None,
            53,
        )
    # The first attempt fails at argument binding (``udp_query``/``tcp_query``
    # are unexpected keywords), so only the retry that re-adds ``port`` runs
    # the body -- that retry is what line 374 guards.
    assert calls == [53]


def test_run_dnssec_skips_ds_when_parent_zone_is_root() -> None:
    """A TLD target has parent zone ".", so the DS lookup is skipped."""
    result = run_dnssec("com", server="127.0.0.1", timeout=0.2)
    assert result["domain"] == "com"
    assert result["validated"] is False
    chain = cast("list[dict[str, object]]", result["chain"])
    assert len(chain) == 1
    assert chain[0]["zone"] == "com"
    assert "dnskey" in chain[0]
    assert "ds" not in chain[0]
    dnskey = cast("dict[str, object]", result["dnskey"])
    assert dnskey["success"] is False
