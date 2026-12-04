"""Property tests for ``nmap._parse_host``."""

from __future__ import annotations

import random
import xml.etree.ElementTree as ET

import pytest

from ethscan.nmap import _parse_host

_SEED = 20261203


def _host_xml(inner: str) -> ET.Element:
    return ET.fromstring(f"<host>{inner}</host>")


def test_no_address_defaults() -> None:
    el = _host_xml("")
    h = _parse_host(el)
    assert h["address"] == ""
    assert h["address_type"] == "ipv4"
    assert h["hostnames"] == []
    assert h["status"] == "unknown"
    assert h["ports"] == []


def test_address_parsed() -> None:
    el = _host_xml('<address addr="1.2.3.4" addrtype="ipv6"/>')
    h = _parse_host(el)
    assert h["address"] == "1.2.3.4"
    assert h["address_type"] == "ipv6"


def test_hostnames_collected_skipping_empty() -> None:
    el = _host_xml(
        '<hostnames><hostname name=""/><hostname name="box"/><hostname name="other"/></hostnames>'
    )
    h = _parse_host(el)
    assert h["hostnames"] == ["box", "other"]


def test_status_default_unknown() -> None:
    el = _host_xml('<status state="up"/>')
    h = _parse_host(el)
    assert h["status"] == "up"


def test_ports_empty_when_no_ports_elem() -> None:
    el = _host_xml('<address addr="10.0.0.1"/>')
    h = _parse_host(el)
    assert h["ports"] == []


def test_returns_new_dict_each_call() -> None:
    el = _host_xml('<address addr="10.0.0.1"/>')
    a = _parse_host(el)
    b = _parse_host(el)
    assert a == b
    assert a is not b


def test_determinism() -> None:
    el = _host_xml('<address addr="10.0.0.1" addrtype="ipv4"/><status state="up"/>')
    assert _parse_host(el) == _parse_host(el)


def test_hostile_never_raises() -> None:
    rng = random.Random(_SEED)
    for _ in range(2000):
        # construct minimal host elements with random attributes
        addr = rng.choice(["", "10.0.0.1", "abc", "999.999.999.999"])
        inner = f'<address addr="{addr}"/>' if addr != "" else ""
        try:
            el = ET.fromstring(f"<host>{inner}</host>")
            _parse_host(el)
        except Exception as exc:  # noqa: BLE001
            pytest.fail(f"raised {type(exc).__name__}: {exc}")
