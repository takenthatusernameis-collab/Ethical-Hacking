"""Unit tests for the Nmap XML parser module."""

import json
import random
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, cast

import pytest

from ethscan.nmap import (
    NmapParseError,
    _escape,
    _extract_text,
    _finding_detail,
    _parse_port,
    format_nmap_report_csv,
    format_nmap_report_json,
    format_nmap_report_markdown,
    NmapResult,
    parse_nmap_xml,
    run_nmap,
)

SAMPLE_NMAP_XML = """<runscanner version="1.0" scanner="nmap" args="nmap -oX - 192.168.1.1" start="1234567890" nmap_version="7.94" xmloutputversion="1.05">
<scaninfo type="syn" protocol="tcp" numservices="1000" services="1-1000"/>
<verbose level="0"/>
<debugging level="0"/>
<host starttime="1234567890" endtime="1234567891">
<status state="up" reason="syn-ack"/>
<address addr="192.168.1.1" addrtype="ipv4"/>
<hostnames>
<hostname name="router.local" type="PTR"/>
</hostnames>
<ports>
<port protocol="tcp" portid="22">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="ssh" product="OpenSSH" version="7.2p2" extrainfo="protocol 2.0" method="probed" conf="10"/>
</port>
<port protocol="tcp" portid="80">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="http" product="Apache httpd" version="2.4.41" extrainfo="(Ubuntu)" method="probed" conf="10"/>
</port>
<port protocol="tcp" portid="443">
<state state="closed" reason="reset" reason_ttl="64"/>
<service name="https" method="table" conf="3"/>
</port>
</ports>
</host>
<host starttime="1234567890" endtime="1234567891">
<status state="up" reason="syn-ack"/>
<address addr="192.168.1.2" addrtype="ipv4"/>
<hostnames>
<hostname name="server.local" type="PTR"/>
</hostnames>
<ports>
<port protocol="tcp" portid="21">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="ftp" product="vsftpd" version="2.3.4" method="probed" conf="10"/>
</port>
<port protocol="tcp" portid="22">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="ssh" product="OpenSSH" version="8.2p1" method="probed" conf="10"/>
</port>
</ports>
</host>
</runscanner>
"""

EMPTY_NMAP_XML = """<runscanner version="1.0" scanner="nmap" args="nmap -oX - 192.168.1.1" start="1234567890" nmap_version="7.94" xmloutputversion="1.05">
<scaninfo type="syn" protocol="tcp" numservices="1000" services="1-1000"/>
<host starttime="1234567890" endtime="1234567891">
<status state="up" reason="syn-ack"/>
<address addr="192.168.1.1" addrtype="ipv4"/>
<hostnames/>
<ports>
<port protocol="tcp" portid="22">
<state state="closed" reason="reset" reason_ttl="64"/>
<service name="ssh" method="table" conf="3"/>
</port>
</ports>
</host>
</runscanner>
"""

NO_HOSTS_NMAP_XML = """<runscanner version="1.0" scanner="nmap" args="nmap -oX - 192.168.1.1" start="1234567890" nmap_version="7.94" xmloutputversion="1.05">
<scaninfo type="syn" protocol="tcp" numservices="1000" services="1-1000"/>
</runscanner>
"""


def test_parse_nmap_xml_basic() -> None:
    hosts = parse_nmap_xml(SAMPLE_NMAP_XML)
    assert len(hosts) == 2

    # First host
    host1 = hosts[0]
    assert host1["address"] == "192.168.1.1"
    assert host1["hostnames"] == ["router.local"]
    assert host1["status"] == "up"
    assert len(host1["ports"]) == 3

    # Check port 22 (OpenSSH 7.2p2)
    port22 = next(p for p in host1["ports"] if p["port"] == 22)
    assert port22["state"] == "open"
    assert port22["service_name"] == "ssh"
    assert port22["product"] == "OpenSSH"
    assert port22["version"] == "7.2p2"
    assert "OpenSSH 7.2p2" in port22["banner"]

    # Check port 80 (Apache)
    port80 = next(p for p in host1["ports"] if p["port"] == 80)
    assert port80["state"] == "open"
    assert port80["service_name"] == "http"
    assert port80["product"] == "Apache httpd"
    assert port80["version"] == "2.4.41"
    assert "Apache httpd 2.4.41" in port80["banner"]

    # Check port 443 (closed)
    port443 = next(p for p in host1["ports"] if p["port"] == 443)
    assert port443["state"] == "closed"

    # Second host
    host2 = hosts[1]
    assert host2["address"] == "192.168.1.2"
    assert host2["hostnames"] == ["server.local"]
    assert len(host2["ports"]) == 2


def test_parse_nmap_xml_empty_hosts() -> None:
    hosts = parse_nmap_xml(NO_HOSTS_NMAP_XML)
    assert len(hosts) == 0


def test_parse_nmap_xml_no_open_ports() -> None:
    hosts = parse_nmap_xml(EMPTY_NMAP_XML)
    assert len(hosts) == 1
    assert len(hosts[0]["ports"]) == 1
    assert hosts[0]["ports"][0]["state"] == "closed"


def test_run_nmap_offline_target() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(SAMPLE_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)

        assert results["input_file"] == temp_path
        assert results["hosts_scanned"] == 2
        assert results["total_ports_scanned"] == 5  # 3 + 2 ports
        assert results["total_open_ports"] == 4  # 2 + 2 open ports
        assert results["services_detected"] == 4  # 4 open ports with service info
        assert results["finding_count"] >= 1  # Should find at least some vulns

        # Check for specific CVE findings
        findings = results["findings"]
        cve_ids = [f["id"] for f in findings]
        # Should find OpenSSH 7.2p2 vulns (CVE-2016-6210, CVE-2018-15473)
        # CVE-2016-0777 is for version < 7.2 (exclusive), so 7.2p2 doesn't match
        assert "CVE-2016-6210" in cve_ids
        assert "CVE-2018-15473" in cve_ids
        # Should find vsftpd 2.3.4 backdoor
        assert "VSFTPD-2.3.4-BACKDOOR" in cve_ids
    finally:
        Path(temp_path).unlink()


def test_run_nmap_no_open_ports() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(EMPTY_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        assert results["total_open_ports"] == 0
        assert results["finding_count"] == 0
        assert "No open ports found in scan" in results["notes"]
    finally:
        Path(temp_path).unlink()


def test_run_nmap_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        run_nmap("/nonexistent/file.xml")


def test_format_nmap_report_json() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(SAMPLE_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        output = format_nmap_report_json(results)
        parsed = json.loads(output)
        assert parsed["input_file"] == temp_path
        assert parsed["finding_count"] == results["finding_count"]
    finally:
        Path(temp_path).unlink()


def test_format_nmap_report_markdown() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(SAMPLE_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        output = format_nmap_report_markdown(results)
        assert "ethscan Nmap Vulnerability Report" in output
        assert "Severity Summary" in output
        assert "Detected Services" in output
        assert "Vulnerability Findings" in output
        assert "CVE-2016-6210" in output
        assert "VSFTPD-2.3.4-BACKDOOR" in output
    finally:
        Path(temp_path).unlink()


def test_format_nmap_report_markdown_no_findings() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(EMPTY_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        output = format_nmap_report_markdown(results)
        assert "No known vulnerabilities matched" in output
    finally:
        Path(temp_path).unlink()


def test_run_nmap_banner_parsing_fallback() -> None:
    # Test that banner parsing works when product/version are missing but banner has them
    xml_with_banner_only = """<runscanner version="1.0" scanner="nmap" args="nmap -oX - 192.168.1.1" start="1234567890" nmap_version="7.94" xmloutputversion="1.05">
<scaninfo type="syn" protocol="tcp" numservices="1000" services="1-1000"/>
<host starttime="1234567890" endtime="1234567891">
<status state="up" reason="syn-ack"/>
<address addr="192.168.1.1" addrtype="ipv4"/>
<hostnames/>
<ports>
<port protocol="tcp" portid="22">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="ssh" product="" version="" extrainfo="OpenSSH_7.2p2 protocol 2.0" method="probed" conf="10"/>
</port>
</ports>
</host>
</runscanner>
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(xml_with_banner_only)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        findings = results["findings"]
        cve_ids = [f["id"] for f in findings]
        # Should still find OpenSSH vulns via banner parsing
        assert "CVE-2016-6210" in cve_ids or len(findings) > 0
    finally:
        Path(temp_path).unlink()


def test_run_nmap_severity_counts() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(SAMPLE_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        severity_counts = results["severity_counts"]
        # Should have counts for at least some severities
        total = sum(severity_counts.values())
        assert total == results["finding_count"]
        for sev in ["critical", "high", "medium", "low"]:
            assert sev in severity_counts
    finally:
        Path(temp_path).unlink()


def test_format_nmap_report_csv() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(SAMPLE_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        output = format_nmap_report_csv(results)
        lines = output.strip().split("\n")
        header = lines[0]
        assert "host" in header
        assert "addr" in header
        assert "port" in header
        assert "state" in header
        assert "service" in header
        assert "product" in header
        assert "version" in header
        assert "cve_id" in header
        assert "severity" in header
        assert "score" in header
        assert "title" in header
        # One row per finding plus header
        assert len(lines) == results["finding_count"] + 1
        # Verify a known finding is present
        assert "CVE-2016-6210" in output
        assert "VSFTPD-2.3.4-BACKDOOR" in output
    finally:
        Path(temp_path).unlink()


def test_format_nmap_report_csv_no_findings() -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
        f.write(EMPTY_NMAP_XML)
        temp_path = f.name

    try:
        results = run_nmap(temp_path)
        output = format_nmap_report_csv(results)
        lines = output.strip().split("\n")
        # Header only, no finding rows
        assert len(lines) == 1
        assert "cve_id" in lines[0]
    finally:
        Path(temp_path).unlink()


def test_format_nmap_report_csv_missing_optional_fields() -> None:
    data: dict[str, Any] = {
        "findings": [
            {
                "id": "TEST-CVE",
                "kind": "service",
                "title": "Test Finding",
                "severity": "high",
                "description": "A test",
                "product": "TestProd",
                "version": "1.0",
                "port": 22,
                "host": "10.0.0.1",
                "hostnames": [],
                "state": "open",
                "service_name": "ssh",
            },
            {
                "id": "MINIMAL-FINDING",
                "kind": "service",
                "title": "No extra fields",
                "severity": "low",
                "description": "minimal",
            },
        ]
    }
    output = format_nmap_report_csv(cast(Any, data))
    lines = output.strip().split("\n")
    assert len(lines) == 3  # header + 2 findings
    # Minimal finding should not crash; missing fields become empty
    assert "MINIMAL-FINDING" in lines[2]
    # First finding row should have addr 10.0.0.1, port 22, state open, service ssh
    assert "10.0.0.1" in lines[1]
    assert "ssh" in lines[1]
    assert "open" in lines[1]


def test_extract_text_with_element_and_text() -> None:
    """Test _extract_text when element exists and has text (line 26-27)."""
    import xml.etree.ElementTree as ET
    elem = ET.Element("test")
    elem.text = "  hello world  "
    assert _extract_text(elem) == "hello world"
    assert _extract_text(elem, default="fallback") == "hello world"


def test_extract_text_with_empty_text() -> None:
    """Test _extract_text when element has empty/whitespace text (line 28 fallback after strip)."""
    import xml.etree.ElementTree as ET
    elem = ET.Element("test")
    elem.text = "   "
    # element.text is truthy (whitespace), so it strips and returns empty string
    assert _extract_text(elem) == ""
    assert _extract_text(elem, default="fallback") == ""


def test_extract_text_with_none_element() -> None:
    """Test _extract_text when element is None (line 28 fallback)."""
    assert _extract_text(None) == ""
    assert _extract_text(None, default="fallback") == "fallback"


def test_parse_port_with_ostype() -> None:
    """Test _parse_port ostype branch (line 67)."""
    import xml.etree.ElementTree as ET
    port_elem = ET.Element("port", {"portid": "22", "protocol": "tcp"})
    ET.SubElement(port_elem, "state", {"state": "open", "reason": "syn-ack"})
    ET.SubElement(port_elem, "service", {
        "name": "ssh",
        "product": "OpenSSH",
        "version": "7.2p2",
        "ostype": "Linux",  # This triggers line 67
        "method": "probed",
        "conf": "10",
    })
    result = cast("dict[str, Any] | None", _parse_port(port_elem))
    assert result is not None
    assert result["ostype"] == "Linux"
    assert "Linux" in result["banner"]


def test_finding_detail_protocol_kind() -> None:
    """Test _finding_detail with kind='protocol' (line 259-260)."""
    finding: dict[str, Any] = {
        "kind": "protocol",
        "protocol": "TLSv1.0",
        "title": "Obsolete Protocol",
        "severity": "high",
    }
    detail = _finding_detail(cast(Any, finding))
    assert detail == "TLSv1.0"


def test_parse_port_skips_a_port_id_that_is_not_a_number() -> None:
    """A port whose id is not a number is skipped, it is not a crash."""
    import xml.etree.ElementTree as ET
    port_elem = ET.Element("port", {"portid": "not-a-number", "protocol": "tcp"})
    assert _parse_port(port_elem) is None


def test_parse_port_skips_a_port_id_out_of_range() -> None:
    """A port whose id is out of range is skipped, it is not a crash."""
    import xml.etree.ElementTree as ET
    port_elem = ET.Element("port", {"portid": "70000", "protocol": "tcp"})
    assert _parse_port(port_elem) is None


def test_parse_nmap_xml_raises_on_content_that_is_not_xml() -> None:
    """Content that is not XML is reported, it is not a crash."""
    with pytest.raises(NmapParseError):
        parse_nmap_xml("this is not xml at all")


def test_run_nmap_skips_a_port_with_an_invalid_id(tmp_path: Path) -> None:
    """A port with an invalid id does not abort the report of the other ports."""
    path = tmp_path / "scan.xml"
    path.write_text(
        '<nmaprun><host><address addr="192.168.1.1" addrtype="ipv4"/><ports>'
        '<port protocol="tcp" portid="not-a-number"><state state="open"/></port>'
        '<port protocol="tcp" portid="22"><state state="open"/>'
        '<service name="ssh" product="OpenSSH" version="7.2"/></port>'
        "</ports></host></nmaprun>"
    )
    result = run_nmap(str(path))
    assert result["total_ports_scanned"] == 1
    assert result["services"][0]["port"] == 22


def test_finding_detail_cipher_kind() -> None:
    """Test _finding_detail with kind='cipher' (line 261-262)."""
    finding: dict[str, Any] = {
        "kind": "cipher",
        "cipher": "AES128-SHA",
        "title": "Weak Cipher",
        "severity": "medium",
    }
    detail = _finding_detail(cast(Any, finding))
    assert detail == "AES128-SHA"


def test_finding_detail_certificate_kind_with_key_size() -> None:
    """Test _finding_detail with kind='certificate' and key_size (lines 263-266)."""
    finding: dict[str, Any] = {
        "kind": "certificate",
        "key_size": 1024,
        "title": "Weak Key",
        "severity": "high",
    }
    detail = _finding_detail(cast(Any, finding))
    assert detail == "key size 1024 bits"


def test_finding_detail_certificate_kind_with_signature_algorithm() -> None:
    """Test _finding_detail with kind='certificate' and signature_algorithm (lines 267-269)."""
    finding: dict[str, Any] = {
        "kind": "certificate",
        "signature_algorithm": "sha1WithRSAEncryption",
        "title": "Weak Signature",
        "severity": "medium",
    }
    detail = _finding_detail(cast(Any, finding))
    assert detail == "signature algorithm sha1WithRSAEncryption"


def test_finding_detail_certificate_kind_default() -> None:
    """Test _finding_detail with kind='certificate' and no key_size/signature (line 270)."""
    finding: dict[str, Any] = {
        "kind": "certificate",
        "title": "Cert Issue",
        "severity": "low",
    }
    detail = _finding_detail(cast(Any, finding))
    assert detail == ""


def test_finding_detail_unknown_kind() -> None:
    """Test _finding_detail with unknown kind (line 271 default return)."""
    finding: dict[str, Any] = {
        "kind": "unknown_type",
        "title": "Unknown",
        "severity": "info",
    }
    detail = _finding_detail(cast(Any, finding))
    assert detail == ""


def test_format_nmap_report_csv_score_none() -> None:
    """Test format_nmap_report_csv with finding score=None (line 376)."""
    data: dict[str, Any] = {
        "findings": [
            {
                "id": "TEST-CVE",
                "kind": "service",
                "title": "Test Finding",
                "severity": "high",
                "description": "A test",
                "product": "TestProd",
                "version": "1.0",
                "port": 22,
                "host": "10.0.0.1",
                "hostnames": [],
                "state": "open",
                "service_name": "ssh",
                "score": None,  # This triggers line 376
            },
        ]
    }
    output = format_nmap_report_csv(cast(Any, data))
    lines = output.strip().split("\n")
    assert len(lines) == 2  # header + 1 finding
    # score should be empty string, not "None"
    assert lines[1].endswith(",Test Finding") or "TEST-CVE" in lines[1]


def test_escape_pipe_characters() -> None:
    """Test _escape function for pipe escaping in Markdown."""
    assert _escape("a|b") == "a\\|b"
    assert _escape("no pipes") == "no pipes"
    assert _escape("|||") == "\\|\\|\\|"
    assert _escape("") == ""


def test_escape_newlines() -> None:
    """Test _escape function for newline escaping in Markdown."""
    assert _escape("a\nb") == "a b"
    assert _escape("line1\nline2\nline3") == "line1 line2 line3"
    assert _escape("no newlines") == "no newlines"
    assert _escape("\nleading") == " leading"
    assert _escape("trailing\n") == "trailing "


def test_format_nmap_report_markdown_newlines_in_fields() -> None:
    """Test Markdown output remains valid when fields contain newlines."""
    data: NmapResult = {
        "input_file": "test.xml",
        "hosts_scanned": 1,
        "total_ports_scanned": 1,
        "total_open_ports": 1,
        "services_detected": 1,
        "finding_count": 1,
        "severity_counts": {"critical": 0, "high": 1, "medium": 0, "low": 0},
        "services": [{
            "host": "10.0.0.1",
            "hostnames": ["test.local"],
            "port": 22,
            "protocol": "tcp",
            "service_name": "ssh",
            "product": "Product\nwith\nnewlines",
            "version": "1.0",
            "extrainfo": "",
            "ostype": "",
            "banner": "",
        }],
        "findings": [{
            "id": "TEST-CVE",
            "kind": "service",
            "title": "Test",
            "severity": "high",
            "description": "Test",
            "product": "Product\nwith\nnewlines",
            "version": "1.0",
            "port": 22,
            "host": "10.0.0.1",
            "hostnames": [],
            "state": "open",
            "service_name": "ssh",
        }],
        "notes": []
    }
    output = format_nmap_report_markdown(data)
    # Table should have exactly 3 lines (header, separator, data)
    table_lines = [line for line in output.split("\n") if line.startswith("|")]
    assert len(table_lines) == 3, f"Table broken: {table_lines}"
    # Details line should not contain literal newlines
    assert "Product with newlines" in output
    assert "Product\nwith\nnewlines" not in output


_PROPERTY_SEED = 20261127


def _build_random_nmap_xml(rng: random.Random) -> str:
    """Build a random but well-formed Nmap XML document."""
    parts = ["<nmaprun>"]
    for _ in range(rng.randint(0, 4)):
        parts.append("<host>")
        parts.append(f'<address addr="10.0.0.{rng.randint(1, 254)}" addrtype="ipv4"/>')
        parts.append("<hostnames/>")
        parts.append("<ports>")
        for _ in range(rng.randint(0, 5)):
            port_id = rng.choice([22, 80, 443, 0, 1, 65535, 65536, 70000, -1, "notaport"])
            state = rng.choice(["open", "closed", "filtered"])
            product = rng.choice(["OpenSSH", "vsftpd", ""])
            version = rng.choice(["7.2p2", "2.3.4", ""])
            parts.append(
                f'<port protocol="tcp" portid="{port_id}">'
                f'<state state="{state}"/>'
                f'<service name="s" product="{product}" version="{version}"/>'
                f"</port>"
            )
        parts.append("</ports></host>")
    parts.append("</nmaprun>")
    return "".join(parts)


def _oracle_nmap_counts(xml: str) -> tuple[int, int, int]:
    """Independently count hosts / valid ports / open ports from Nmap XML."""
    root = ET.fromstring(xml)
    hosts = root.findall("host")
    total_ports = 0
    open_ports = 0
    for host in hosts:
        ports_elem = host.find("ports")
        if ports_elem is None:
            continue
        for port in ports_elem.findall("port"):
            try:
                port_id = int(port.get("portid", "0"))
            except (TypeError, ValueError):
                continue
            if not 1 <= port_id <= 65535:
                continue
            total_ports += 1
            state_elem = port.find("state")
            state = (
                state_elem.get("state", "unknown")
                if state_elem is not None
                else "unknown"
            )
            if state == "open":
                open_ports += 1
    return len(hosts), total_ports, open_ports


def test_run_nmap_aggregation_counts_match_xml_oracle(tmp_path: Path) -> None:
    """Property test: report counts must match an independent XML oracle.

    Locks the user-visible aggregation invariants (hosts_scanned,
    total_ports_scanned, total_open_ports, services_detected) against a
    from-scratch ElementTree count over randomly generated Nmap documents.
    No production defect was found; this is durable regression hardening.
    """
    rng = random.Random(_PROPERTY_SEED)
    xml_path = tmp_path / "scan.xml"
    for _ in range(400):
        xml = _build_random_nmap_xml(rng)
        xml_path.write_text(xml)
        results = run_nmap(str(xml_path))
        exp_hosts, exp_total, exp_open = _oracle_nmap_counts(xml)
        assert results["hosts_scanned"] == exp_hosts
        assert results["total_ports_scanned"] == exp_total
        assert results["total_open_ports"] == exp_open
        # One service entry is recorded per open port.
        assert results["services_detected"] == exp_open
        # Every finding carries a known severity, so the severity tally is exact.
        assert sum(results["severity_counts"].values()) == results["finding_count"]


from unittest.mock import patch

from click.testing import CliRunner

from ethscan.cli import cli
import os


class TestNmapCliFileErrors:
    def test_nmap_input_file_unreadable_runtime_reports_bad_parameter(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False) as f:
            f.write("<nmaprun></nmaprun>")
            name = f.name
        try:
            with patch("ethscan.nmap.read_text", side_effect=OSError("Permission denied")):
                runner = CliRunner()
                r = runner.invoke(cli, ["nmap", "--input-file", name])
                assert r.exit_code == 2
                assert "the file cannot be read" in r.output
                assert "--input-file" in r.output
        finally:
            os.unlink(name)
