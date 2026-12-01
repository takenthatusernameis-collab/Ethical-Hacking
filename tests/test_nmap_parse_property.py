"""Property tests locking the ``nmap`` XML *parser* (``parse_nmap_xml``).

The parser turns Nmap ``-oX`` XML into a list of :class:`NmapHost` dicts. The
existing ``test_nmap*`` modules cover it with a handful of fixed examples plus a
few branch-gap cases, and the ``*_hostile_sweep`` modules only exercise the
report *formatters*. A regression in port-id filtering, service-field defaults,
banner assembly, hostname collection, or host ordering would still pass all of
those.

These tests use an *independent* from-scratch oracle: a generator builds random
Nmap documents from a plain Python model, and a separate spec oracle derives the
expected ``list[NmapHost]`` directly from that model (the documented parsing
rules) without ever calling ``parse_nmap_xml`` or any other ``ethscan`` helper.
Thousands of generated documents are asserted to round-trip exactly, an
adversarial port-id matrix pins the ``1..65535`` filter, and a seeded fuzz
proves arbitrary text never raises anything but the documented
``NmapParseError``.
"""

from __future__ import annotations

import random
import string
from dataclasses import dataclass

import pytest

from ethscan.nmap import (
    NmapHost,
    NmapParseError,
    NmapPort,
    parse_nmap_xml,
)

_PROPERTY_SEED = 20261201

# Alphabet for generated attribute values. XML 1.0 forbids raw control chars
# and normalises literal whitespace (space/tab/newline) inside attributes, so
# the generator only emits printable non-whitespace plus a plain space; the
# XML metacharacters ``& < > "`` are included on purpose to exercise escaping.
_VALUE_ALPHABET = (
    string.ascii_letters
    + string.digits
    + " .-_/@:&<>\"'"
    + "áéüñ"
)


# ---------------------------------------------------------------------------
# Independent model + generator + spec oracle (no ethscan logic involved)
# ---------------------------------------------------------------------------


@dataclass
class _State:
    state: str | None = None
    reason: str | None = None


@dataclass
class _Service:
    name: str | None = None
    product: str | None = None
    version: str | None = None
    extrainfo: str | None = None
    ostype: str | None = None
    method: str | None = None
    conf: str | None = None


@dataclass
class _Port:
    portid: str | None = None
    protocol: str | None = None
    state: _State | None = None
    service: _Service | None = None


@dataclass
class _Host:
    address: tuple[str | None, str | None] | None = None
    status: str | None = None
    hostnames: list[str | None] | None = None
    ports: list[_Port] | None = None


def _esc(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _build_xml(hosts: list[_Host]) -> str:
    parts: list[str] = ['<?xml version="1.0"?>', "<nmaprun>"]
    for host in hosts:
        parts.append("<host>")
        if host.address is not None:
            addr, atype = host.address
            attrs = ""
            if addr is not None:
                attrs += f' addr="{_esc(addr)}"'
            if atype is not None:
                attrs += f' addrtype="{_esc(atype)}"'
            parts.append(f"<address{attrs}/>")
        if host.status is not None:
            parts.append(f'<status state="{_esc(host.status)}"/>')
        if host.hostnames is not None:
            parts.append("<hostnames>")
            for name in host.hostnames:
                if name is None:
                    parts.append("<hostname/>")
                else:
                    parts.append(f'<hostname name="{_esc(name)}"/>')
            parts.append("</hostnames>")
        if host.ports is not None:
            parts.append("<ports>")
            for port in host.ports:
                attrs = ""
                if port.portid is not None:
                    attrs += f' portid="{_esc(port.portid)}"'
                if port.protocol is not None:
                    attrs += f' protocol="{_esc(port.protocol)}"'
                parts.append(f"<port{attrs}>")
                if port.state is not None:
                    sattrs = ""
                    if port.state.state is not None:
                        sattrs += f' state="{_esc(port.state.state)}"'
                    if port.state.reason is not None:
                        sattrs += f' reason="{_esc(port.state.reason)}"'
                    parts.append(f"<state{sattrs}/>")
                if port.service is not None:
                    svattrs = ""
                    for attr in (
                        "name",
                        "product",
                        "version",
                        "extrainfo",
                        "ostype",
                        "method",
                        "conf",
                    ):
                        val = getattr(port.service, attr)
                        if val is not None:
                            svattrs += f' {attr}="{_esc(val)}"'
                    parts.append(f"<service{svattrs}/>")
                parts.append("</port>")
            parts.append("</ports>")
        parts.append("</host>")
    parts.append("</nmaprun>")
    return "".join(parts)


def _oracle(hosts: list[_Host]) -> list[NmapHost]:
    """Derive the expected parse result straight from the model/spec."""
    out: list[NmapHost] = []
    for host in hosts:
        if host.address is None:
            addr, addr_type = "", "ipv4"
        else:
            raw_addr, raw_type = host.address
            addr = raw_addr if raw_addr is not None else ""
            addr_type = raw_type if raw_type is not None else "ipv4"

        status = host.status if host.status is not None else "unknown"

        hostnames: list[str] = []
        if host.hostnames is not None:
            for name in host.hostnames:
                if name:
                    hostnames.append(name)

        ports: list[NmapPort] = []
        if host.ports is not None:
            for port in host.ports:
                if port.portid is None:
                    keep = False
                else:
                    try:
                        port_id = int(port.portid)
                    except (TypeError, ValueError):
                        keep = False
                    else:
                        keep = 1 <= port_id <= 65535
                if not keep:
                    continue

                protocol = port.protocol if port.protocol is not None else "tcp"

                if port.state is None:
                    p_state, p_reason = "unknown", ""
                else:
                    p_state = (
                        port.state.state
                        if port.state.state is not None
                        else "unknown"
                    )
                    p_reason = port.state.reason if port.state.reason is not None else ""

                if port.service is None:
                    s_name = s_product = s_version = ""
                    s_extrainfo = s_ostype = s_method = s_conf = ""
                else:
                    svc = port.service
                    s_name = svc.name or ""
                    s_product = svc.product or ""
                    s_version = svc.version or ""
                    s_extrainfo = svc.extrainfo or ""
                    s_ostype = svc.ostype or ""
                    s_method = svc.method or ""
                    s_conf = svc.conf or ""

                banner = " ".join(
                    part
                    for part in (s_product, s_version, s_extrainfo, s_ostype)
                    if part
                ).strip()

                ports.append(
                    NmapPort(
                        port=port_id,
                        protocol=protocol,
                        state=p_state,
                        reason=p_reason,
                        service_name=s_name,
                        product=s_product,
                        version=s_version,
                        extrainfo=s_extrainfo,
                        ostype=s_ostype,
                        method=s_method,
                        conf=s_conf,
                        banner=banner,
                    )
                )

        out.append(
            NmapHost(
                address=addr,
                address_type=addr_type,
                hostnames=hostnames,
                status=status,
                ports=ports,
            )
        )
    return out


def _rand_value(rng: random.Random, allow_empty: bool = True) -> str | None:
    """Random attribute value, or ``None`` to omit the attribute entirely."""
    roll = rng.random()
    if roll < 0.15:
        return None
    if allow_empty and roll < 0.25:
        return ""
    length = rng.randint(1, 8)
    return "".join(rng.choice(_VALUE_ALPHABET) for _ in range(length))


def _rand_portid(rng: random.Random) -> str | None:
    roll = rng.random()
    if roll < 0.12:
        return None
    if roll < 0.30:
        return str(rng.randint(1, 65535))
    if roll < 0.45:
        return str(rng.randint(-10, 70000))
    if roll < 0.55:
        return rng.choice(["abc", "", " 80 ", "8_0", "0x50", "+80", "80.5", "  "])
    length = rng.randint(1, 6)
    return "".join(rng.choice(string.digits) for _ in range(length))


def _rand_host(rng: random.Random) -> _Host:
    address: tuple[str | None, str | None] | None
    if rng.random() < 0.15:
        address = None
    else:
        address = (_rand_value(rng), _rand_value(rng))

    status = None if rng.random() < 0.2 else _rand_value(rng)

    hostnames: list[str | None] | None
    if rng.random() < 0.2:
        hostnames = None
    else:
        hostnames = [_rand_value(rng) for _ in range(rng.randint(0, 4))]

    ports: list[_Port] | None
    if rng.random() < 0.15:
        ports = None
    else:
        ports = []
        for _ in range(rng.randint(0, 4)):
            state: _State | None
            if rng.random() < 0.2:
                state = None
            else:
                state = _State(_rand_value(rng), _rand_value(rng))
            service: _Service | None
            if rng.random() < 0.25:
                service = None
            else:
                service = _Service(
                    name=_rand_value(rng),
                    product=_rand_value(rng),
                    version=_rand_value(rng),
                    extrainfo=_rand_value(rng),
                    ostype=_rand_value(rng),
                    method=_rand_value(rng),
                    conf=_rand_value(rng),
                )
            ports.append(
                _Port(
                    portid=_rand_portid(rng),
                    protocol=_rand_value(rng),
                    state=state,
                    service=service,
                )
            )

    return _Host(address=address, status=status, hostnames=hostnames, ports=ports)


# ---------------------------------------------------------------------------
# Core round-trip property
# ---------------------------------------------------------------------------


def test_generated_documents_round_trip_exactly() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(3000):
        hosts = [_rand_host(rng) for _ in range(rng.randint(0, 4))]
        xml = _build_xml(hosts)
        assert parse_nmap_xml(xml) == _oracle(hosts)


def test_host_count_and_order_are_preserved() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(500):
        hosts = [_rand_host(rng) for _ in range(rng.randint(1, 6))]
        parsed = parse_nmap_xml(_build_xml(hosts))
        assert len(parsed) == len(hosts)
        expected = _oracle(hosts)
        assert [h["address"] for h in parsed] == [h["address"] for h in expected]


# ---------------------------------------------------------------------------
# Adversarial port-id filtering (the 1..65535 rule)
# ---------------------------------------------------------------------------


_PORTID_CASES = [
    "1",
    "65535",
    "0",
    "65536",
    "-1",
    "70000",
    "80",
    " 80 ",
    "8_0",
    "0x50",
    "+80",
    "80.5",
    "abc",
    "",
    "  ",
    "٨٠",  # Arabic-Indic digits: accepted by int() -> 80
    "８０",  # Fullwidth digits: accepted by int() -> 80
]


@pytest.mark.parametrize("portid", _PORTID_CASES)
def test_port_id_filter_matches_spec(portid: str) -> None:
    host = _Host(ports=[_Port(portid=portid)])
    xml = _build_xml([host])
    assert parse_nmap_xml(xml) == _oracle([host])


def test_port_id_absent_attribute_is_dropped() -> None:
    # No portid attribute -> default 0 -> outside 1..65535 -> dropped.
    host = _Host(ports=[_Port(portid=None)])
    parsed = parse_nmap_xml(_build_xml([host]))
    assert parsed[0]["ports"] == []


# ---------------------------------------------------------------------------
# Service defaults + banner assembly
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("service", "expected_banner"),
    [
        (None, ""),
        (_Service(), ""),
        (_Service(product="nginx"), "nginx"),
        (_Service(product="OpenSSH", version="7.2p2"), "OpenSSH 7.2p2"),
        (
            _Service(
                product="Apache httpd",
                version="2.4.41",
                extrainfo="(Ubuntu)",
                ostype="Linux",
            ),
            "Apache httpd 2.4.41 (Ubuntu) Linux",
        ),
        (_Service(version="1.0", ostype="Windows"), "1.0 Windows"),
        (_Service(extrainfo="only-extra"), "only-extra"),
    ],
    ids=[
        "no-service",
        "empty-service",
        "product-only",
        "product-version",
        "all-four",
        "version-ostype",
        "extrainfo-only",
    ],
)
def test_banner_assembly(service: _Service | None, expected_banner: str) -> None:
    host = _Host(ports=[_Port(portid="80", service=service)])
    parsed = parse_nmap_xml(_build_xml([host]))
    assert parsed == _oracle([host])
    assert parsed[0]["ports"][0]["banner"] == expected_banner


def test_service_field_defaults_are_empty_strings() -> None:
    host = _Host(ports=[_Port(portid="22", service=_Service(name="ssh"))])
    port = parse_nmap_xml(_build_xml([host]))[0]["ports"][0]
    assert port["service_name"] == "ssh"
    assert port["product"] == ""
    assert port["version"] == ""
    assert port["extrainfo"] == ""
    assert port["ostype"] == ""
    assert port["method"] == ""
    assert port["conf"] == ""


# ---------------------------------------------------------------------------
# Host / address / status defaults
# ---------------------------------------------------------------------------


def test_missing_address_and_status_use_defaults() -> None:
    host = _Host(address=None, status=None, ports=None)
    parsed = parse_nmap_xml(_build_xml([host]))
    assert parsed[0]["address"] == ""
    assert parsed[0]["address_type"] == "ipv4"
    assert parsed[0]["status"] == "unknown"
    assert parsed[0]["hostnames"] == []
    assert parsed[0]["ports"] == []


def test_empty_hostname_names_are_skipped() -> None:
    host = _Host(hostnames=["", "box", None, "host.local"])
    parsed = parse_nmap_xml(_build_xml([host]))
    assert parsed == _oracle([host])
    assert parsed[0]["hostnames"] == ["box", "host.local"]


def test_empty_document_has_no_hosts() -> None:
    assert parse_nmap_xml("<nmaprun></nmaprun>") == []
    assert parse_nmap_xml('<?xml version="1.0"?><nmaprun scanner="nmap"/>') == []


def test_only_direct_host_children_are_parsed() -> None:
    # ``root.findall("host")`` matches direct children only; a nested <host>
    # (not part of real ``nmap -oX`` output) is ignored.
    xml = "<nmaprun><group><host><address addr=\"1.2.3.4\"/></host></group></nmaprun>"
    assert parse_nmap_xml(xml) == []


# ---------------------------------------------------------------------------
# Never-raise fuzz + documented error type
# ---------------------------------------------------------------------------


def test_arbitrary_text_never_raises_other_than_parse_error() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    alphabet = string.printable + "áé<>&;/=\"' \t\n\x0b\x0c"
    for _ in range(2500):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
        outcome: str | None = None
        try:
            parse_nmap_xml(text)
        except NmapParseError:
            outcome = "parse"
        except Exception as exc:  # noqa: BLE001 - any other error is a defect
            outcome = type(exc).__name__
        assert outcome in (None, "parse"), f"unexpected {outcome!r} for {text!r}"


@pytest.mark.parametrize("text", ["", "   ", "\n\t", "not xml", "<unclosed>", "<?xml?>"])
def test_invalid_documents_raise_nmap_parse_error(text: str) -> None:
    with pytest.raises(NmapParseError):
        parse_nmap_xml(text)