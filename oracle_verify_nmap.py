#!/usr/bin/env python3
"""Independent oracle verification for ethscan.nmap pure helpers.

This script verifies the pure XML-parsing helpers in ethscan.nmap against an
independently written oracle that uses ``xml.dom.minidom`` (a different parser
than the ``xml.etree.ElementTree`` used by the implementation) over a hostile
input matrix.

Functions verified:
- parse_nmap_xml (and, transitively, _parse_host / _parse_port)

The script runs silently on success, prints mismatches on failure, and exits
with a non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import sys
import xml.dom.minidom as minidom

from ethscan.nmap import NmapParseError, parse_nmap_xml

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementation using xml.dom.minidom (independent of ElementTree)
# ──────────────────────────────────────────────────────────────────────────────


def _child_elements(node: minidom.Node) -> list[minidom.Element]:
    """Return the direct child *elements* of ``node`` (ignoring text/comments)."""
    return [
        child
        for child in node.childNodes
        if child.nodeType == minidom.Node.ELEMENT_NODE
    ]


def _first_child(node: minidom.Node, tag: str) -> minidom.Element | None:
    """Return the first direct child element named ``tag`` (or None)."""
    for child in _child_elements(node):
        if child.tagName == tag:
            return child
    return None


def _children_named(node: minidom.Node, tag: str) -> list[minidom.Element]:
    """Return all direct child elements named ``tag``."""
    return [child for child in _child_elements(node) if child.tagName == tag]


def _attr(elem: minidom.Element, name: str, default: str) -> str:
    """Return an attribute value, or ``default`` when it is absent."""
    if elem.hasAttribute(name):
        return elem.getAttribute(name)
    return default


def _oracle_parse_port(port_elem: minidom.Element) -> dict[str, object] | None:
    """Oracle for _parse_port using minidom."""
    raw_id = port_elem.getAttribute("portid") if port_elem.hasAttribute("portid") else "0"
    try:
        port_id = int(raw_id)
    except (TypeError, ValueError):
        return None
    if not 1 <= port_id <= 65535:
        return None

    protocol = _attr(port_elem, "protocol", "tcp")

    state_elem = _first_child(port_elem, "state")
    state = _attr(state_elem, "state", "unknown") if state_elem is not None else "unknown"
    reason = _attr(state_elem, "reason", "") if state_elem is not None else ""

    service_elem = _first_child(port_elem, "service")
    service_name = product = version = extrainfo = ostype = method = conf = ""
    banner_parts: list[str] = []
    if service_elem is not None:
        service_name = _attr(service_elem, "name", "")
        product = _attr(service_elem, "product", "")
        version = _attr(service_elem, "version", "")
        extrainfo = _attr(service_elem, "extrainfo", "")
        ostype = _attr(service_elem, "ostype", "")
        method = _attr(service_elem, "method", "")
        conf = _attr(service_elem, "conf", "")
        for part in (product, version, extrainfo, ostype):
            if part:
                banner_parts.append(part)

    banner = " ".join(banner_parts).strip()

    return {
        "port": port_id,
        "protocol": protocol,
        "state": state,
        "reason": reason,
        "service_name": service_name,
        "product": product,
        "version": version,
        "extrainfo": extrainfo,
        "ostype": ostype,
        "method": method,
        "conf": conf,
        "banner": banner,
    }


def _oracle_parse_host(host_elem: minidom.Element) -> dict[str, object]:
    """Oracle for _parse_host using minidom."""
    address_elem = _first_child(host_elem, "address")
    addr = _attr(address_elem, "addr", "") if address_elem is not None else ""
    addr_type = _attr(address_elem, "addrtype", "ipv4") if address_elem is not None else "ipv4"

    hostnames: list[str] = []
    hostnames_elem = _first_child(host_elem, "hostnames")
    if hostnames_elem is not None:
        for hn_elem in _children_named(hostnames_elem, "hostname"):
            name = _attr(hn_elem, "name", "")
            if name:
                hostnames.append(name)

    status_elem = _first_child(host_elem, "status")
    status = _attr(status_elem, "state", "unknown") if status_elem is not None else "unknown"

    ports: list[dict[str, object]] = []
    ports_elem = _first_child(host_elem, "ports")
    if ports_elem is not None:
        for port_elem in _children_named(ports_elem, "port"):
            parsed = _oracle_parse_port(port_elem)
            if parsed is not None:
                ports.append(parsed)

    return {
        "address": addr,
        "address_type": addr_type,
        "hostnames": hostnames,
        "status": status,
        "ports": ports,
    }


def oracle_parse_nmap_xml(xml_content: str) -> tuple[str, object]:
    """Oracle for parse_nmap_xml.

    Returns ``("ok", hosts)`` on success or ``("error", None)`` when the input
    is not well-formed XML (mirroring the implementation's NmapParseError).
    """
    try:
        document = minidom.parseString(xml_content)
    except Exception:  # noqa: BLE001 - any minidom parse failure is "invalid XML"
        return ("error", None)

    root = document.documentElement
    assert root is not None  # valid XML always has a document element
    hosts = [
        _oracle_parse_host(child)
        for child in _child_elements(root)
        if child.tagName == "host"
    ]
    return ("ok", hosts)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────


def _port_xml(
    portid: str | None,
    protocol: str | None = "tcp",
    state: str | None = "open",
    reason: str | None = "syn-ack",
    service: dict[str, str] | None = None,
) -> str:
    attrs = ""
    if portid is not None:
        attrs += f' portid="{portid}"'
    if protocol is not None:
        attrs += f' protocol="{protocol}"'
    inner = ""
    if state is not None or reason is not None:
        s_attrs = ""
        if state is not None:
            s_attrs += f' state="{state}"'
        if reason is not None:
            s_attrs += f' reason="{reason}"'
        inner += f"<state{s_attrs}/>"
    if service is not None:
        svc_attrs = "".join(f' {k}="{v}"' for k, v in service.items())
        inner += f"<service{svc_attrs}/>"
    return f"<port{attrs}>{inner}</port>"


def _host_xml(
    addr: str | None = "192.0.2.1",
    addrtype: str | None = "ipv4",
    hostnames: list[str] | None = None,
    status: str | None = "up",
    ports: list[str] | None = None,
) -> str:
    inner = ""
    if addr is not None or addrtype is not None:
        a_attrs = ""
        if addr is not None:
            a_attrs += f' addr="{addr}"'
        if addrtype is not None:
            a_attrs += f' addrtype="{addrtype}"'
        inner += f"<address{a_attrs}/>"
    if hostnames is not None:
        hn = "".join(f'<hostname name="{n}"/>' for n in hostnames)
        inner += f"<hostnames>{hn}</hostnames>"
    if status is not None:
        inner += f'<status state="{status}"/>'
    if ports is not None:
        inner += "<ports>" + "".join(ports) + "</ports>"
    return f"<host>{inner}</host>"


def generate_hostile_xml() -> list[str]:
    """Generate a comprehensive matrix of hostile Nmap XML strings."""
    cases: list[str] = []

    # Empty / malformed roots
    cases.extend([
        "",
        "   ",
        "<nmaprun></nmaprun>",
        "<nmaprun/>",
        "<foo><host/></foo>",
        "<nmaprun><host>",  # unclosed
        "<nmaprun><host></host>",
        "not xml at all",
        "<nmaprun><host><address addr=\"1.2.3.4\"/></host></nmaprun>",
    ])

    # Port id edge cases
    for pid in [
        "1", "80", "443", "65535", "0", "65536", "-1", "999999999999999999999",
        "abc", "", "  ", " 80 ", "+80", "0x10", "8.0", "٨٠",
    ]:
        cases.append(
            f"<nmaprun><host><ports>{_port_xml(pid)}</ports></host></nmaprun>"
        )

    # Missing portid attribute entirely
    cases.append(
        "<nmaprun><host><ports>"
        + _port_xml(None)
        + "</ports></host></nmaprun>"
    )

    # Protocol variants
    for proto in [None, "tcp", "udp", "sctp", ""]:
        cases.append(
            f"<nmaprun><host><ports>{_port_xml('80', protocol=proto)}</ports></host></nmaprun>"
        )

    # State / reason variants
    for st, rs in [(None, None), ("open", None), (None, "no-response"), ("filtered", "no-response"), ("", "")]:
        cases.append(
            f"<nmaprun><host><ports>{_port_xml('80', state=st, reason=rs)}</ports></host></nmaprun>"
        )

    # Service variants
    service_variants = [
        None,
        {},
        {"name": "http"},
        {"name": "http", "product": "nginx", "version": "1.18.0"},
        {"product": "OpenSSH", "version": "8.2p1", "extrainfo": "Ubuntu", "ostype": "Linux"},
        {"name": "ssl", "product": "", "version": "", "extrainfo": "", "ostype": ""},
        {"name": "mysql", "method": "probed", "conf": "10"},
    ]
    for svc in service_variants:
        cases.append(
            f"<nmaprun><host><ports>{_port_xml('3306', service=svc)}</ports></host></nmaprun>"
        )

    # Hostname variants
    for hns in [None, [], [""], ["example.com"], ["a.example.com", "b.example.com"], ["", "x"]]:
        cases.append(
            f"<nmaprun>{_host_xml(hostnames=hns)}</nmaprun>"
        )

    # Address / status variants
    for addr, atype in [(None, None), ("10.0.0.1", None), (None, "ipv6"), ("2001:db8::1", "ipv6"), ("", "")]:
        cases.append(
            f"<nmaprun>{_host_xml(addr=addr, addrtype=atype)}</nmaprun>"
        )
    for status in [None, "up", "down", ""]:
        cases.append(f"<nmaprun>{_host_xml(status=status)}</nmaprun>")

    # Multiple hosts / ports, mixed validity
    multi_ports = [
        _port_xml("22", service={"name": "ssh", "product": "OpenSSH", "version": "8.2"}),
        _port_xml("0"),
        _port_xml("notaport"),
        _port_xml("80", protocol="tcp", state="open", service={"name": "http"}),
        _port_xml("65535", state="filtered", reason="no-response"),
    ]
    cases.append(
        "<nmaprun>"
        + _host_xml(addr="192.0.2.1", hostnames=["a.example.com"], ports=multi_ports)
        + _host_xml(addr="192.0.2.2", addrtype="ipv4", status="down")
        + "</nmaprun>"
    )

    # Extra nested / unexpected elements should be ignored
    cases.append(
        "<nmaprun><host>"
        "<address addr=\"1.1.1.1\" addrtype=\"ipv4\"/>"
        "<extra><nested/></extra>"
        "<ports><port portid=\"443\"><unexpected/></port></ports>"
        "</host></nmaprun>"
    )

    # Randomized structured generation
    rng = random.Random(20261205)
    rand_portids = ["1", "22", "80", "443", "8080", "65535", "0", "70000", "x", "", " 53 "]
    rand_protos = ["tcp", "udp", None]
    rand_states = ["open", "closed", "filtered", None]
    rand_products = ["nginx", "OpenSSH", "Apache", "", "Microsoft-HTTPAPI"]
    rand_versions = ["1.0", "8.2p1", "", "2.4.49"]
    for _ in range(3000):
        n_hosts = rng.randint(0, 3)
        host_parts = []
        for _ in range(n_hosts):
            n_ports = rng.randint(0, 4)
            ports = []
            for _ in range(n_ports):
                svc = None
                if rng.random() < 0.6:
                    svc = {
                        "name": rng.choice(["http", "ssh", "mysql", ""]),
                        "product": rng.choice(rand_products),
                        "version": rng.choice(rand_versions),
                    }
                ports.append(
                    _port_xml(
                        rng.choice(rand_portids),
                        protocol=rng.choice(rand_protos),
                        state=rng.choice(rand_states),
                        reason=rng.choice(["syn-ack", "no-response", None]),
                        service=svc,
                    )
                )
            host_parts.append(
                _host_xml(
                    addr=rng.choice(["192.0.2.1", "10.0.0.5", None]),
                    hostnames=rng.choice([None, [], ["h.example.com"]]),
                    status=rng.choice(["up", "down", None]),
                    ports=ports,
                )
            )
        cases.append("<nmaprun>" + "".join(host_parts) + "</nmaprun>")

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification
# ──────────────────────────────────────────────────────────────────────────────


def verify_parse_nmap_xml() -> list[tuple[str, str, str]]:
    """Verify parse_nmap_xml against the minidom oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for xml_content in generate_hostile_xml():
        oracle_status, oracle_hosts = oracle_parse_nmap_xml(xml_content)

        try:
            our_hosts = parse_nmap_xml(xml_content)
            our_status = "ok"
        except NmapParseError:
            our_status = "error"
        except Exception as exc:  # noqa: BLE001 - unexpected exception type is a defect
            mismatches.append(
                (xml_content, f"UNEXPECTED {type(exc).__name__}: {exc}", oracle_status)
            )
            continue

        if our_status != oracle_status:
            mismatches.append((xml_content, our_status, oracle_status))
            continue

        if our_status == "ok" and our_hosts != oracle_hosts:
            mismatches.append(
                (xml_content, f"hosts={our_hosts!r}", f"oracle_hosts={oracle_hosts!r}")
            )

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    print("Verifying parse_nmap_xml...", file=sys.stderr)
    mismatches = verify_parse_nmap_xml()
    if mismatches:
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
        print(f"\n=== TOTAL MISMATCHES: {len(mismatches)} ===", file=sys.stderr)
        for inp, ours, oracle in mismatches[:20]:
            print(f"  input={inp!r}\n    ours={ours!r}\n    oracle={oracle!r}", file=sys.stderr)
        if len(mismatches) > 20:
            print(f"  ... and {len(mismatches) - 20} more", file=sys.stderr)
        return 1

    print("  OK", file=sys.stderr)
    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())