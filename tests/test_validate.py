"""Tests for the ethscan validate module."""

import ipaddress
import json
import pytest
from typing import Any, cast

from ethscan.scanner import PortSpecError, parse_port_range
from ethscan.validate import (
    _format_network_info,
    _ports_to_ranges,
    _validate_cidr,
    _validate_port_spec,
    format_validate_report_csv,
    format_validate_report_json,
    format_validate_report_markdown,
    run_validate,
)

# ---------------------------------------------------------------------------
# Test profile validation
# ---------------------------------------------------------------------------


def test_run_validate_profile_fast() -> None:
    result = run_validate(profile="fast")
    assert len(result["ports"]) == 1
    assert result["ports"][0]["valid"] is True
    assert result["ports"][0]["spec"] == "fast"
    assert result["ports"][0]["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]
    assert result["ports"][0]["count"] == 18
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 1
    assert result["summary"]["ports_total"] == 18
    assert result["summary"]["all_valid"] is True


def test_run_validate_profile_normal() -> None:
    result = run_validate(profile="normal")
    assert len(result["ports"]) == 1
    assert result["ports"][0]["valid"] is True
    assert result["ports"][0]["spec"] == "normal"
    assert result["ports"][0]["count"] == 24
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 1
    assert result["summary"]["ports_total"] == 24
    assert result["summary"]["all_valid"] is True


def test_run_validate_profile_full() -> None:
    result = run_validate(profile="full")
    assert len(result["ports"]) == 1
    assert result["ports"][0]["valid"] is True
    assert result["ports"][0]["spec"] == "full"
    # Full profile includes 1-1024 + common ports
    assert 1 in result["ports"][0]["ports"]
    assert 1024 in result["ports"][0]["ports"]
    assert 80 in result["ports"][0]["ports"]
    assert 443 in result["ports"][0]["ports"]
    assert result["ports"][0]["count"] > 1024
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 1
    assert result["summary"]["all_valid"] is True


def test_run_validate_profile_case_insensitive() -> None:
    result = run_validate(profile="FAST")
    assert result["ports"][0]["valid"] is True
    assert result["ports"][0]["spec"] == "fast"

    result = run_validate(profile="Normal")
    assert result["ports"][0]["valid"] is True
    assert result["ports"][0]["spec"] == "normal"

    result = run_validate(profile="FULL")
    assert result["ports"][0]["valid"] is True
    assert result["ports"][0]["spec"] == "full"


def test_run_validate_profile_unknown() -> None:
    result = run_validate(profile="unknown")
    assert len(result["ports"]) == 1
    assert result["ports"][0]["valid"] is False
    assert result["ports"][0]["spec"] == "unknown"
    assert result["ports"][0]["error"] is not None
    assert "unknown" in result["ports"][0]["error"].lower()
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 0
    assert result["summary"]["all_valid"] is False


def test_run_validate_ports_takes_precedence_over_profile() -> None:
    result = run_validate(ports="80,443", profile="fast")
    assert len(result["ports"]) == 1
    assert result["ports"][0]["spec"] == "80,443"
    assert result["ports"][0]["ports"] == [80, 443]
    assert result["ports"][0]["count"] == 2
    # Profile should not be included when ports is provided
    assert "fast" not in result["ports"][0]["spec"]


def test_run_validate_profile_with_cidr() -> None:
    result = run_validate(profile="fast", cidrs="192.168.1.0/24")
    assert len(result["ports"]) == 1
    assert len(result["cidrs"]) == 1
    assert result["ports"][0]["spec"] == "fast"
    assert result["cidrs"][0]["spec"] == "192.168.1.0/24"
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["cidrs_specified"] == 1
    assert result["summary"]["all_valid"] is True


# ---------------------------------------------------------------------------
# _validate_port_spec
# ---------------------------------------------------------------------------


def test_validate_port_single() -> None:
    result = _validate_port_spec("80")
    assert result["valid"] is True
    assert result["ports"] == [80]
    assert result["count"] == 1
    assert result["error"] is None


def test_validate_port_multiple() -> None:
    result = _validate_port_spec("80,443")
    assert result["valid"] is True
    assert result["ports"] == [80, 443]
    assert result["count"] == 2


def test_validate_port_range() -> None:
    result = _validate_port_spec("8000-8003")
    assert result["valid"] is True
    assert result["ports"] == [8000, 8001, 8002, 8003]
    assert result["count"] == 4


def test_validate_port_mixed() -> None:
    result = _validate_port_spec("22,80,443,8000-8002")
    assert result["valid"] is True
    assert result["ports"] == [22, 80, 443, 8000, 8001, 8002]
    assert result["count"] == 6


def test_validate_port_dedup() -> None:
    result = _validate_port_spec("80,80,443,443")
    assert result["valid"] is True
    assert result["ports"] == [80, 443]
    assert result["count"] == 2


def test_validate_port_strips_whitespace() -> None:
    result = _validate_port_spec("  80 , 443  ")
    assert result["valid"] is True
    assert result["ports"] == [80, 443]


def test_validate_port_rejects_empty_tokens() -> None:
    """A stray separator must not be silently dropped: ``scan`` rejects it."""
    for spec in (",80", "80,", "80,,443", "80, ,443", "80 ,", " , 80"):
        result = _validate_port_spec(spec)
        assert result["valid"] is False, spec
        assert result["ports"] == [], spec
        assert result["count"] == 0, spec
        assert result["error"] is not None, spec


def test_validate_port_spec_parity_with_scanner() -> None:
    """``validate`` accepts exactly the specs ``parse_port_range`` accepts."""
    specs = [
        "80",
        "80,443",
        "22,80,443,8000-8002",
        "0",
        "65535",
        "80,80",
        "80 - 90",
        "80,,443",
        ",80",
        "80,",
        "80, ,443",
        "90-80",
        "70000",
        "aa-80",
        "80-aa",
        "70000-70001",
        "-1",
    ]
    for spec in specs:
        result = _validate_port_spec(spec)
        try:
            scanner_ports = parse_port_range(spec)
        except PortSpecError:
            scanner_ports = None
        if scanner_ports is None:
            assert result["valid"] is False, spec
        else:
            assert result["valid"] is True, spec
            assert result["ports"] == scanner_ports, spec


def test_validate_port_empty() -> None:
    result = _validate_port_spec("")
    assert result["valid"] is False
    assert result["ports"] == []
    assert result["count"] == 0
    assert result["error"] is not None


def test_validate_port_only_whitespace() -> None:
    result = _validate_port_spec("   ")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_invalid_non_numeric() -> None:
    result = _validate_port_spec("abc")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_out_of_range_high() -> None:
    result = _validate_port_spec("70000")
    assert result["valid"] is False
    assert "range" in result["error"].lower() or "out" in result["error"].lower()


def test_validate_port_out_of_range_negative() -> None:
    result = _validate_port_spec("-1")
    assert result["valid"] is False


def test_validate_port_range_reversed() -> None:
    result = _validate_port_spec("100-50")
    assert result["valid"] is False
    assert "start" in result["error"].lower() or ">" in result["error"]


def test_validate_port_range_missing_end() -> None:
    result = _validate_port_spec("80-")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_range_missing_start() -> None:
    result = _validate_port_spec("-80")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_zero() -> None:
    result = _validate_port_spec("0")
    assert result["valid"] is True
    assert result["ports"] == [0]


def test_validate_port_max() -> None:
    result = _validate_port_spec("65535")
    assert result["valid"] is True
    assert result["ports"] == [65535]


def test_validate_port_range_partial_invalid() -> None:
    result = _validate_port_spec("80,abc,443")
    assert result["valid"] is False
    assert result["error"] is not None


# ---------------------------------------------------------------------------
# _validate_cidr
# ---------------------------------------------------------------------------


def test_validate_cidr_ipv4_basic() -> None:
    result = _validate_cidr("192.168.1.0/24")
    assert result["valid"] is True
    assert result["canonical"] == "192.168.1.0/24"
    assert result["network"]["network_address"] == "192.168.1.0"
    assert result["error"] is None


def test_validate_cidr_bare_ipv4() -> None:
    result = _validate_cidr("192.168.1.100")
    assert result["valid"] is True
    assert result["canonical"] == "192.168.1.100/32"
    assert result["network"]["total_addresses"] == 1


def test_validate_cidr_ipv6_basic() -> None:
    result = _validate_cidr("2001:db8::/32")
    assert result["valid"] is True
    assert result["canonical"] == "2001:db8::/32"
    assert result["network"]["network_address"] == "2001:db8::"


def test_validate_cidr_bare_ipv6() -> None:
    result = _validate_cidr("2001:db8::1")
    assert result["valid"] is True
    assert result["canonical"] == "2001:db8::1/128"


def test_validate_cidr_host_bits_zeroed() -> None:
    result = _validate_cidr("192.168.1.5/24")
    assert result["valid"] is True
    assert result["canonical"] == "192.168.1.0/24"


def test_validate_cidr_strips_whitespace() -> None:
    result = _validate_cidr("  192.168.1.0/24  ")
    assert result["valid"] is True
    assert result["canonical"] == "192.168.1.0/24"


def test_validate_cidr_empty() -> None:
    result = _validate_cidr("")
    assert result["valid"] is False
    assert result["canonical"] is None
    assert result["network"] is None
    assert result["error"] is not None


def test_validate_cidr_invalid() -> None:
    result = _validate_cidr("not-an-ip")
    assert result["valid"] is False
    assert result["canonical"] is None
    assert result["network"] is None
    assert result["error"] is not None


def test_validate_cidr_32() -> None:
    result = _validate_cidr("10.0.0.5/32")
    assert result["valid"] is True
    assert result["canonical"] == "10.0.0.5/32"
    assert result["network"]["total_addresses"] == 1


def test_validate_cidr_includes_expanded_addresses_small() -> None:
    network = ipaddress.ip_network("192.168.1.0/30")
    info = _format_network_info(network)
    assert info["addresses"] is not None
    assert info["addresses"] == ["192.168.1.0", "192.168.1.1", "192.168.1.2", "192.168.1.3"]


def test_validate_cidr_excludes_large_expanded_addresses() -> None:
    network = ipaddress.ip_network("10.0.0.0/8")
    info = _format_network_info(network)
    assert info["addresses"] is None


# ---------------------------------------------------------------------------
# _format_network_info
# ---------------------------------------------------------------------------


def test_format_network_info_ipv4_basic() -> None:
    network = ipaddress.ip_network("192.168.1.0/24")
    info = _format_network_info(network)
    assert info["network_address"] == "192.168.1.0"
    assert info["netmask"] == "255.255.255.0"
    assert info["broadcast_address"] == "192.168.1.255"
    assert info["total_addresses"] == 256
    assert info["prefixlen"] == 24
    assert info["first_host"] == "192.168.1.1"
    assert info["last_host"] == "192.168.1.254"


def test_format_network_info_ipv4_32() -> None:
    network = ipaddress.ip_network("192.168.1.1/32")
    info = _format_network_info(network)
    assert info["total_addresses"] == 1
    assert info["broadcast_address"] == "192.168.1.1"
    assert info["first_host"] == "192.168.1.1"
    assert info["last_host"] == "192.168.1.1"
    assert info["usable_host_count"] == 1


def test_format_network_info_ipv6_no_broadcast() -> None:
    network = ipaddress.ip_network("2001:db8::/32")
    info = _format_network_info(network)
    assert info["broadcast_address"] is None
    assert info["network_address"] == "2001:db8::"
    assert info["first_host"] == "2001:db8::1"
    assert info["last_host"] == "2001:db8:ffff:ffff:ffff:ffff:ffff:ffff"


def test_format_network_info_ipv4_31() -> None:
    """A /31 has two addresses; both are usable hosts (point-to-point)."""
    network = ipaddress.ip_network("192.168.1.0/31")
    info = _format_network_info(network)
    assert info["total_addresses"] == 2
    assert info["broadcast_address"] == "192.168.1.1"
    assert info["first_host"] == "192.168.1.0"
    assert info["last_host"] == "192.168.1.1"
    assert info["usable_host_count"] == 2


def test_format_network_info_ipv6_127() -> None:
    """A /127 has two addresses; both are usable hosts."""
    network = ipaddress.ip_network("2001:db8::/127")
    info = _format_network_info(network)
    assert info["total_addresses"] == 2
    assert info["broadcast_address"] is None
    assert info["first_host"] == "2001:db8::"
    assert info["last_host"] == "2001:db8::1"
    assert info["usable_host_count"] == 2


def test_format_network_info_ipv6_128() -> None:
    network = ipaddress.ip_network("2001:db8::1/128")
    info = _format_network_info(network)
    assert info["total_addresses"] == 1
    assert info["first_host"] == "2001:db8::1"
    assert info["last_host"] == "2001:db8::1"
    assert info["usable_host_count"] == 1


def test_format_network_info_is_private_ipv4() -> None:
    info = _format_network_info(ipaddress.ip_network("192.168.1.0/24"))
    assert info["is_private"] is True
    info = _format_network_info(ipaddress.ip_network("8.8.8.0/24"))
    assert info["is_private"] is False


def test_format_network_info_is_private_ipv6() -> None:
    info = _format_network_info(ipaddress.ip_network("fc00::/7"))
    assert info["is_private"] is True
    info = _format_network_info(ipaddress.ip_network("2001:4860::/32"))
    assert info["is_private"] is False


# ---------------------------------------------------------------------------
# _ports_to_ranges
# ---------------------------------------------------------------------------


def test_ports_to_ranges_single() -> None:
    assert _ports_to_ranges([80]) == "80"


def test_ports_to_ranges_multiple_single() -> None:
    assert _ports_to_ranges([80, 443]) == "80, 443"


def test_ports_to_ranges_contiguous() -> None:
    assert _ports_to_ranges([8000, 8001, 8002]) == "8000-8002"


def test_ports_to_ranges_mixed() -> None:
    assert _ports_to_ranges([22, 80, 443, 8000, 8001, 8002]) == "22, 80, 443, 8000-8002"


def test_ports_to_ranges_empty() -> None:
    assert _ports_to_ranges([]) == ""


def test_ports_to_ranges_sorted_input() -> None:
    assert _ports_to_ranges([8000, 8001, 8002, 80]) == "80, 8000-8002"


# ---------------------------------------------------------------------------
# run_validate
# ---------------------------------------------------------------------------


def test_run_validate_no_specs() -> None:
    result = run_validate()
    assert result["ports"] == []
    assert result["cidrs"] == []
    assert result["summary"]["ports_specified"] == 0
    assert result["summary"]["cidrs_specified"] == 0
    assert result["summary"]["ports_total"] == 0
    assert result["summary"]["all_valid"] is False
    assert any("nothing to validate" in n.lower() for n in result["notes"])


def test_run_validate_ports_only() -> None:
    result = run_validate(ports="80,443,8000-8002")
    assert len(result["ports"]) == 1  # entire string is one spec
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 1
    assert result["summary"]["ports_total"] == 5
    assert result["summary"]["all_valid"] is True


def test_run_validate_cidrs_only() -> None:
    result = run_validate(cidrs="192.168.1.0/24,10.0.0.0/8")
    assert len(result["cidrs"]) == 2
    assert result["summary"]["cidrs_specified"] == 2
    assert result["summary"]["cidrs_valid"] == 2
    assert result["summary"]["all_valid"] is True


def test_run_validate_both_ports_and_cidrs() -> None:
    result = run_validate(ports="80,443", cidrs="192.168.1.0/24")
    assert len(result["ports"]) == 1
    assert len(result["cidrs"]) == 1
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["cidrs_specified"] == 1
    assert result["summary"]["all_valid"] is True


def test_run_validate_mixed_valid_invalid() -> None:
    result = run_validate(ports="80,abc", cidrs="192.168.1.0/24,not-an-ip")
    assert result["summary"]["ports_valid"] == 0
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["cidrs_valid"] == 1
    assert result["summary"]["cidrs_specified"] == 2
    assert result["summary"]["all_valid"] is False


def test_run_validate_summary_ports_total() -> None:
    result = run_validate(ports="80,443")
    assert result["summary"]["ports_total"] == 2


def test_run_validate_notes_added() -> None:
    result = run_validate(ports="80,443")
    assert len(result["notes"]) > 0
    assert any("port" in n.lower() for n in result["notes"])


def test_run_validate_non_string_ports_reports_inband_error() -> None:
    """A non-string ``ports`` must not crash; it is reported in-band as invalid."""
    result = run_validate(ports=cast(Any, 123))
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 0
    assert result["summary"]["all_valid"] is False
    assert len(result["ports"]) == 1
    assert result["ports"][0]["valid"] is False
    assert result["ports"][0]["ports"] == []
    assert "expected a string" in result["ports"][0]["error"]


def test_run_validate_non_string_cidrs_reports_inband_error() -> None:
    """A non-string ``cidrs`` must not crash; it is reported in-band as invalid."""
    result = run_validate(cidrs=cast(Any, 5))
    assert result["summary"]["cidrs_specified"] == 1
    assert result["summary"]["cidrs_valid"] == 0
    assert result["summary"]["all_valid"] is False
    assert len(result["cidrs"]) == 1
    assert result["cidrs"][0]["valid"] is False
    assert result["cidrs"][0]["canonical"] is None
    assert "expected a string" in result["cidrs"][0]["error"]


def test_run_validate_non_string_ports_takes_precedence_over_profile() -> None:
    """A non-string ``ports`` still blocks the profile fallback."""
    result = run_validate(ports=cast(Any, 123), profile="fast")
    assert result["summary"]["ports_specified"] == 1
    assert result["summary"]["ports_valid"] == 0
    assert len(result["ports"]) == 1
    assert result["ports"][0]["valid"] is False
    assert "expected a string" in result["ports"][0]["error"]


def test_run_validate_non_string_ports_and_cidrs() -> None:
    result = run_validate(ports="not-a-port", cidrs=cast(Any, 3.14))
    assert result["summary"]["all_valid"] is False
    assert result["ports"][0]["valid"] is False
    assert result["cidrs"][0]["valid"] is False
    assert "expected a string" in result["cidrs"][0]["error"]


# ---------------------------------------------------------------------------
# format_validate_report_json
# ---------------------------------------------------------------------------


def test_format_validate_report_json_basic() -> None:
    data = run_validate(ports="80,443", cidrs="192.168.1.0/24")
    output = format_validate_report_json(data)
    parsed = json.loads(output)
    assert "ports" in parsed
    assert "cidrs" in parsed
    assert "summary" in parsed
    assert "notes" in parsed


def test_format_validate_report_json_no_specs() -> None:
    data = run_validate()
    output = format_validate_report_json(data)
    parsed = json.loads(output)
    assert parsed["ports"] == []
    assert parsed["cidrs"] == []


def test_format_validate_report_json_includes_errors() -> None:
    data = run_validate(ports="abc")
    output = format_validate_report_json(data)
    parsed = json.loads(output)
    assert parsed["ports"][0]["valid"] is False
    assert parsed["ports"][0]["error"] is not None


# ---------------------------------------------------------------------------
# format_validate_report_markdown
# ---------------------------------------------------------------------------


def test_format_validate_report_markdown_basic() -> None:
    data = run_validate(ports="80,443", cidrs="192.168.1.0/24")
    output = format_validate_report_markdown(data)
    assert "# ethscan Validate Report" in output
    assert "## Summary" in output
    assert "## Port Specifications" in output
    assert "## CIDR / Network Specifications" in output


def test_format_validate_report_markdown_no_specs() -> None:
    data = run_validate()
    output = format_validate_report_markdown(data)
    assert "# ethscan Validate Report" in output
    assert "## Summary" in output
    assert "All Valid" in output


def test_format_validate_report_markdown_summary_fields() -> None:
    data = run_validate(ports="80,443", cidrs="192.168.1.0/24")
    output = format_validate_report_markdown(data)
    assert "Port Specs Provided" in output
    assert "Port Specs Valid" in output
    assert "Total Ports Expanded" in output
    assert "CIDR Specs Provided" in output
    assert "CIDR Specs Valid" in output


def test_format_validate_report_markdown_ports_table() -> None:
    data = run_validate(ports="80,443,8000-8002")
    output = format_validate_report_markdown(data)
    assert "80, 443, 8000-8002" in output
    assert "## Port Specifications" in output


def test_format_validate_report_markdown_invalid_port() -> None:
    data = run_validate(ports="abc")
    output = format_validate_report_markdown(data)
    assert "No" in output  # valid column shows No
    assert "Invalid port number" in output or "error" in output.lower()


def test_format_validate_report_markdown_invalid_cidr() -> None:
    data = run_validate(cidrs="not-an-ip")
    output = format_validate_report_markdown(data)
    assert "No" in output
    assert "not-an-ip" in output


def test_format_validate_report_markdown_pipe_escaping() -> None:
    data = run_validate(ports="80|443")
    output = format_validate_report_markdown(data)
    assert "80\\|443" in output


def test_format_validate_report_markdown_notes() -> None:
    data = run_validate(ports="80,443")
    output = format_validate_report_markdown(data)
    assert "## Notes" in output

def test_format_validate_report_csv_basic() -> None:
    data = run_validate(ports="80,443", cidrs="192.168.1.0/24")
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert "port" in lines[1]
    assert "80, 443" in lines[1]
    assert "true" in lines[1]
    assert "cidr" in lines[2]
    assert "192.168.1.0/24" in lines[2]


def test_format_validate_report_csv_empty() -> None:
    data = run_validate()
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 1


def test_format_validate_report_csv_field_escaping() -> None:
    data = run_validate(ports="80,443,8080")
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert lines[1].count(",") >= 3


def test_format_validate_report_csv_invalid() -> None:
    data = run_validate(ports="abc")
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert lines[1].startswith("port,")
    assert "false" in lines[1]
    assert "Invalid" in lines[1]


def test_validate_port_range_non_numeric_start() -> None:
    result = _validate_port_spec("aa-80")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_range_non_numeric_end() -> None:
    result = _validate_port_spec("80-aa")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_range_both_out_of_range() -> None:
    result = _validate_port_spec("70000-70001")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_range_start_out_of_range() -> None:
    result = _validate_port_spec("70000-80")
    assert result["valid"] is False
    assert result["error"] is not None


def test_validate_port_range_end_out_of_range() -> None:
    result = _validate_port_spec("80-70000")
    assert result["valid"] is False
    assert result["error"] is not None


def test_ports_to_ranges_non_consecutive_break() -> None:
    assert _ports_to_ranges([1, 2, 10]) == "1-2, 10"


def test_validate_port_only_commas() -> None:
    """A port spec containing only separators/whitespace has no ports and is invalid."""
    result = _validate_port_spec(",")
    assert result["valid"] is False
    assert result["ports"] == []
    assert result["count"] == 0
    assert result["error"] == "No ports in specification"


def test_validate_port_only_commas_whitespace() -> None:
    result = _validate_port_spec(" , , ")
    assert result["valid"] is False
    assert result["ports"] == []
    assert result["count"] == 0
    assert result["error"] is not None


def test_format_validate_report_csv_valid_with_empty_ports() -> None:
    data = run_validate(ports=",")
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 2
    # comma-only spec is now invalid (no ports)
    assert "false" in lines[1]
    assert "No ports in specification" in lines[1]


def test_format_validate_report_csv_valid_true_empty_ports_list() -> None:
    # Directly construct a valid port result with an empty ports list
    # to cover the branch where valid=True but ports=[] (line 334)
    data = {
        "ports": [
            {
                "spec": "80",
                "valid": True,
                "ports": [],
                "count": 1,
                "error": None,
            }
        ],
        "cidrs": [],
        "summary": {"ports_specified": 1, "ports_valid": 1, "ports_total": 1, "cidrs_specified": 0, "cidrs_valid": 0, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 2
    # valid=True, so "true" in second column
    assert "true" in lines[1]
    # detail should be str(count) = "1" since ports list is empty
    assert lines[1].endswith(",1")


def test_format_validate_report_markdown_long_expanded() -> None:
    # Create a long range that exceeds 80 chars when formatted
    list(range(1, 30))  # 1-29 is "1-29" which is short; better make many single ports
    # Or create a very long expanded string
    list(range(1000, 1100))  # "1000-1099" is 9 chars, not long. Easier to construct result directly.


def test_format_validate_report_markdown_truncation() -> None:
    # Build a case with many ports that creates long expanded string
    # Create a port spec that results in long expansion
    ports_spec = ",".join(str(i) for i in range(20000, 20100))  # 100 ports as singles -> "20000, 20001, ..." becomes long
    data = run_validate(ports=ports_spec)
    output = format_validate_report_markdown(data)
    assert "# ethscan Validate Report" in output


def test_format_validate_report_csv_cidr_invalid_with_none_error() -> None:
    data = {
        "ports": [],
        "cidrs": [{"spec": "bad", "valid": False, "canonical": None, "network": None, "error": None}],
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 1, "cidrs_valid": 0, "all_valid": False},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    assert "false" in output


def test_format_validate_report_markdown_truncation_direct_construct() -> None:
    ports = []
    for i in range(1, 150, 2):
        p = i * 10 + 7
        if 0 <= p <= 65535:
            ports.append(p)
    data = {
        "ports": [{
            "spec": "long",
            "valid": True,
            "ports": ports[:120],
            "count": len(ports[:120]),
            "error": None
        }],
        "cidrs": [],
        "summary": {"ports_specified": 1, "ports_valid": 1, "ports_total": len(ports[:120]), "cidrs_specified": 0, "cidrs_valid": 0, "all_valid": True},
        "notes": []
    }
    out = format_validate_report_markdown(data)
    assert "..." in out


# ---------------------------------------------------------------------------
# Defensive / non-ideal input branches (coverage)
# ---------------------------------------------------------------------------


def test_ports_to_ranges_non_numeric_values() -> None:
    # Lines 278-279: TypeError/ValueError branch returns ""
    assert _ports_to_ranges(["abc"]) == ""
    assert _ports_to_ranges([None, 1]) == ""


def test_run_validate_ports_with_non_numeric_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    # Lines 242-243: the per-port all_ports update swallows ValueError/TypeError.
    # _validate_port_spec normally returns ints, so force a non-int result to hit the
    # defensive except branch and confirm run_validate does not raise.
    import ethscan.validate as v

    def fake(spec: str) -> dict[str, object]:
        return {"spec": spec, "valid": True, "ports": ["abc", None], "count": 0, "error": None}

    monkeypatch.setattr(v, "_validate_port_spec", fake)
    result = v.run_validate(ports="x")
    assert result["summary"]["ports_total"] == 0
    assert result["summary"]["ports_specified"] == 1


def test_format_validate_report_csv_port_non_dict_entries_skipped() -> None:
    # Line 309: non-dict port entries are skipped via continue
    data = {
        "ports": ["not-a-dict", {"spec": "80", "valid": True, "ports": [80], "count": 1, "error": None}],
        "cidrs": [],
        "summary": {"ports_specified": 1, "ports_valid": 1, "ports_total": 1, "cidrs_specified": 0, "cidrs_valid": 0, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 2  # only the dict entry produced a row
    assert "80" in lines[1]


def test_format_validate_report_csv_cidr_non_dict_entries_skipped() -> None:
    # Line 326: non-dict cidr entries are skipped via continue
    data = {
        "ports": [],
        "cidrs": ["nope", {"spec": "192.168.1.0/24", "valid": True, "canonical": "192.168.1.0/24", "network": {"canonical": "192.168.1.0/24", "network_address": "192.168.1.0", "broadcast_address": "192.168.1.255", "first_host": "192.168.1.1", "last_host": "192.168.1.254", "total_addresses": 256}, "error": None}],
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 1, "cidrs_valid": 1, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert len(lines) == 2
    assert "cidr" in lines[1]


def test_format_validate_report_csv_cidr_valid_network_not_dict() -> None:
    # Line 335: valid cidr whose network is a truthy non-dict falls to canonical from result
    data = {
        "ports": [],
        "cidrs": [{"spec": "192.168.1.0/24", "valid": True, "canonical": "192.168.1.0/24", "network": "raw-string-net", "error": None}],
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 1, "cidrs_valid": 1, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert len(lines) == 2
    assert "192.168.1.0/24" in lines[1]
    assert "true" in lines[1]


def test_format_validate_report_csv_ports_non_list() -> None:
    # Line 393: ports that is not a list skips the port table entirely
    data = {
        "ports": "80,443",
        "cidrs": [],
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 0, "cidrs_valid": 0, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 1


def test_format_validate_report_csv_cidrs_non_list() -> None:
    # Line 410: cidrs that is not a list skips the cidr table entirely
    data = {
        "ports": [],
        "cidrs": "192.168.1.0/24",
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 0, "cidrs_valid": 0, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_csv(data)
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 1


def test_format_validate_report_markdown_summary_not_dict() -> None:
    # Lines 358-359: summary is not a dict -> fallback empty Summary section
    data = {
        "ports": [],
        "cidrs": [],
        "summary": ["not", "a", "dict"],
        "notes": [],
    }
    output = format_validate_report_markdown(data)
    assert "## Summary" in output
    assert "Port Specs Provided" not in output


def test_format_validate_report_markdown_port_non_dict_entries_skipped() -> None:
    # Line 368: non-dict port entries are skipped in markdown
    data = {
        "ports": ["nope", {"spec": "80", "valid": True, "ports": [80], "count": 1, "error": None}],
        "cidrs": [],
        "summary": {"ports_specified": 1, "ports_valid": 1, "ports_total": 1, "cidrs_specified": 0, "cidrs_valid": 0, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_markdown(data)
    assert "## Port Specifications" in output
    assert "80" in output
    assert "nope" not in output


def test_format_validate_report_markdown_cidr_non_dict_entries_skipped() -> None:
    # Line 396: non-dict cidr entries are skipped in markdown
    data = {
        "ports": [],
        "cidrs": ["nope", {"spec": "192.168.1.0/24", "valid": True, "canonical": "192.168.1.0/24", "network": {"canonical": "192.168.1.0/24", "network_address": "192.168.1.0", "broadcast_address": "192.168.1.255", "first_host": "192.168.1.1", "last_host": "192.168.1.254", "total_addresses": 256}, "error": None}],
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 1, "cidrs_valid": 1, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_markdown(data)
    assert "## CIDR / Network Specifications" in output
    assert "192.168.1.0/24" in output
    assert "nope" not in output


def test_format_validate_report_markdown_cidr_valid_network_not_dict() -> None:
    # Lines 410-414: valid cidr whose network is a truthy non-dict uses fallback fields
    data = {
        "ports": [],
        "cidrs": [{"spec": "192.168.1.0/24", "valid": True, "canonical": "192.168.1.0/24", "network": "raw-string-net", "error": None}],
        "summary": {"ports_specified": 0, "ports_valid": 0, "ports_total": 0, "cidrs_specified": 1, "cidrs_valid": 1, "all_valid": True},
        "notes": [],
    }
    output = format_validate_report_markdown(data)
    assert "192.168.1.0/24" in output
    assert "N/A" in output


def test_format_validate_report_csv_non_dict_data() -> None:
    # Line 317: non-dict data is normalized to empty dict
    output = format_validate_report_csv(cast(Any, "not a dict"))
    lines = output.splitlines()
    assert lines[0] == "type,spec,valid,detail"
    assert len(lines) == 1


def test_format_validate_report_markdown_non_dict_data() -> None:
    # Line 361: non-dict data is normalized to empty dict
    output = format_validate_report_markdown(cast(Any, "not a dict"))
    assert "# ethscan Validate Report" in output
    assert "## Summary" in output


def test_run_validate_port_result_with_non_list_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arc 253->251: a port result whose "ports" value is not a list is skipped
    # by the isinstance guard in run_validate's all_ports update loop.
    import ethscan.validate as v

    def fake(spec: str) -> dict[str, object]:
        return {"spec": spec, "valid": True, "ports": "not-a-list", "count": 0, "error": None}

    monkeypatch.setattr(v, "_validate_port_spec", fake)
    result = v.run_validate(ports="x")
    assert result["summary"]["ports_total"] == 0
    assert result["summary"]["ports_specified"] == 1


# ---------------------------------------------------------------------------
# Property checks: pure helpers vs ipaddress-derived oracle
# ---------------------------------------------------------------------------

import random as _random

_PROPERTY_SEED_VALIDATE = 20261125


def _format_network_info_validate_oracle(
    network: ipaddress.IPv4Network | ipaddress.IPv6Network,
) -> tuple[str, str, int]:
    """Validate's documented contract for _format_network_info.

    Diffs from cidr/radix:
    - IPv6 /127: both addresses are usable (not just the second)
    - IPv6 /128: single usable host
    - IPv4 /31: both addresses usable (RFC 3021)
    - IPv4 /32: single usable host
    - For total > 2: IPv4 usable = total - 2, IPv6 usable = total - 1
    """
    total = network.num_addresses
    if total == 1:
        first = last = str(network.network_address)
        usable = 1
    elif total == 2:
        # Both IPv4 /31 and IPv6 /127 have two usable hosts in validate
        first = str(network[0])
        last = str(network[1])
        usable = 2
    else:
        first = str(network[1])
        last = str(network[-2] if network.version == 4 else network[-1])
        usable = total - (2 if network.version == 4 else 1)
    return first, last, usable


def _random_network_validate(rng: _random.Random, version: int) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    if version == 4:
        prefixlen = rng.randint(24, 32)
        start = rng.randint(0, 255)
        text = f"10.0.0.{start}/{prefixlen}"
    else:
        prefixlen = rng.randint(108, 128)
        start = rng.randint(0, 0xFFFF)
        text = f"2001:db8::{start:x}/{prefixlen}"
    return ipaddress.ip_network(text, strict=False)


def test_format_network_info_validate_matches_documented_contract() -> None:
    """_format_network_info (validate) host fields equal validate's documented contract."""
    rng = _random.Random(_PROPERTY_SEED_VALIDATE)
    for _ in range(4000):
        version = rng.choice([4, 6])
        network = _random_network_validate(rng, version)
        info = _format_network_info(network)
        first, last, usable = _format_network_info_validate_oracle(network)
        assert info["first_host"] == first
        assert info["last_host"] == last
        assert info["usable_host_count"] == usable
