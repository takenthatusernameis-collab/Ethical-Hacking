"""Real-loopback IPv6 coverage for the remaining recon modules.

The module-level IPv6 tests monkeypatch resolution and assert the socket
family. These tests additionally prove that a real AF_INET6 connection/UDP
exchange works over loopback for LDAP, SMB, SNMP and the DNSsec raw query
path.
"""

from __future__ import annotations

import json
import socket
import struct
import threading
from contextlib import contextmanager
from typing import Any, Iterator

import pytest
from click.testing import CliRunner

from ethscan import dnssec, snmp
from ethscan.cli import cli
from ethscan.ldap import LDAP_TAG_BIND_REQUEST
from test_ldap import _build_bind_response, _root_dse_response
from test_smb import _build_smb1_response


DNSKEY_RDATA = struct.pack(">H", 257) + bytes([3, 8]) + b"\x01\x02\x03\x04\x05"
DS_RDATA = struct.pack(">H", 0x1234) + bytes([8, 2]) + b"\xaa\xbb\xcc\xdd"


def _ipv6_available() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
            sock.bind(("::1", 0))
    except OSError:
        return False
    return True


requires_ipv6 = pytest.mark.skipif(
    not _ipv6_available(),
    reason="IPv6 loopback is not available in this environment",
)


@contextmanager
def _tcp_server(host: str, handler: Any) -> Iterator[tuple[socket.socket, int]]:
    server = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, 0))
    server.listen(8)
    port = server.getsockname()[1]

    def serve() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=handler, args=(conn,), daemon=True).start()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port
    finally:
        server.close()


@contextmanager
def _udp_server(host: str, handler: Any) -> Iterator[tuple[socket.socket, int]]:
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(65536)
            except OSError:
                return
            handler(data, addr, server)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port
    finally:
        server.close()


def _run_json(args: list[str]) -> dict[str, Any]:
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def _recv_exactly(conn: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = conn.recv(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _recv_ldap_message(conn: socket.socket) -> bytes:
    stream = conn.makefile("rb")
    tag = stream.read(1)
    if not tag:
        return b""
    length_raw = stream.read(1)
    if not length_raw:
        return tag
    length_byte = length_raw[0]
    if length_byte & 0x80 == 0:
        return tag + bytes([length_byte]) + stream.read(length_byte)
    count = length_byte & 0x7F
    length_bytes = stream.read(count)
    length = int.from_bytes(length_bytes, "big")
    return tag + bytes([length_byte]) + length_bytes + stream.read(length)


def _ldap_handler(conn: socket.socket) -> None:
    try:
        request = _recv_ldap_message(conn)
    except OSError:
        return
    if len(request) > 5 and request[5] == LDAP_TAG_BIND_REQUEST:
        response = _build_bind_response(result_code=0)
    else:
        response = _root_dse_response()
    try:
        conn.sendall(response)
    except OSError:
        pass


def _smb_handler(conn: socket.socket) -> None:
    try:
        head = _recv_exactly(conn, 35)
        byte_count = int.from_bytes(head[33:35], "little")
        _recv_exactly(conn, byte_count)
    except OSError:
        return
    try:
        conn.sendall(_build_smb1_response(0, 0x09, b"\x11" * 8))
    except OSError:
        pass


def _snmp_get_response() -> bytes:
    varbind = snmp._encode_tlv(
        snmp.TAG_SEQUENCE,
        snmp._encode_oid("1.3.6.1.2.1.1.1.0")
        + snmp._encode_tlv(snmp.TAG_OCTET_STRING, b"Linux"),
    )
    varbind_list = snmp._encode_tlv(snmp.TAG_SEQUENCE, varbind)
    pdu_body = (
        snmp._encode_integer(1)
        + snmp._encode_integer(0)
        + snmp._encode_integer(0)
        + varbind_list
    )
    pdu = snmp._encode_tlv(snmp.TAG_GET_RESPONSE, pdu_body)
    inner = snmp._encode_integer(0) + snmp._encode_octet_string("public") + pdu
    return snmp._encode_tlv(snmp.TAG_SEQUENCE, inner)


def _snmp_udp_handler(data: bytes, addr: tuple[Any, ...], server: socket.socket) -> None:
    try:
        server.sendto(_snmp_get_response(), addr)
    except OSError:
        pass


def _dns_qtype(query: bytes) -> int:
    _name, offset = dnssec._parse_dns_name(query, 12)
    return struct.unpack(">H", query[offset:offset + 2])[0]


def _dns_response(query: bytes, qtype: int, rdata: bytes) -> bytes:
    name, offset = dnssec._parse_dns_name(query, 12)
    question = query[12:offset + 4]
    header = query[:2] + b"\x81\x80" + struct.pack(">HHHH", 1, 1, 0, 0)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", qtype, 1, 0, len(rdata)) + rdata
    return header + question + answer


def _dns_udp_handler(data: bytes, addr: tuple[Any, ...], server: socket.socket) -> None:
    qtype = _dns_qtype(data)
    if qtype == dnssec.DNSKEY_QTYPE:
        rdata = DNSKEY_RDATA
    elif qtype == dnssec.DS_QTYPE:
        rdata = DS_RDATA
    else:
        rdata = b""
    try:
        server.sendto(_dns_response(data, qtype, rdata), addr)
    except OSError:
        pass


def _dns_tcp_handler(conn: socket.socket) -> None:
    try:
        length = int.from_bytes(_recv_exactly(conn, 2), "big")
        query = _recv_exactly(conn, length)
    except OSError:
        return
    qtype = _dns_qtype(query)
    if qtype == dnssec.DNSKEY_QTYPE:
        rdata = DNSKEY_RDATA
    elif qtype == dnssec.DS_QTYPE:
        rdata = DS_RDATA
    else:
        rdata = b""
    response = _dns_response(query, qtype, rdata)
    try:
        conn.sendall(struct.pack(">H", len(response)) + response)
    except OSError:
        pass


@requires_ipv6
def test_ldap_over_ipv6_loopback() -> None:
    with _tcp_server("::1", _ldap_handler) as (_server, port):
        data = _run_json(
            [
                "ldap",
                "--target",
                f"ldap://[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ]
        )

    assert data["accessible"] is True
    assert data["anonymous_bind"] is True
    assert data["bind_result_code"] == 0
    assert data["root_dse"]["namingContexts"] == ["dc=example,dc=com"]
    assert data["error"] is None


@requires_ipv6
def test_smb_over_ipv6_loopback() -> None:
    with _tcp_server("::1", _smb_handler) as (_server, port):
        data = _run_json(
            [
                "smb",
                "--target",
                f"smb://[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ]
        )

    assert data["accessible"] is True
    assert data["dialect"] == "NT LM 0.12"
    assert data["signing_required"] is True
    assert data["error"] is None


@requires_ipv6
def test_snmp_over_ipv6_loopback() -> None:
    with _udp_server("::1", _snmp_udp_handler) as (_server, port):
        data = _run_json(
            [
                "snmp",
                "--target",
                f"snmp://[::1]:{port}",
                "--communities",
                "public",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ]
        )

    assert data["communities"][0]["valid"] is True
    assert data["sysDescr"] == "Linux" or data["communities"][0].get("sysDescr") == "Linux"
    assert data["error"] is None


@requires_ipv6
def test_dnssec_dnskey_over_ipv6_udp() -> None:
    with _udp_server("::1", _dns_udp_handler) as (_server, port):
        result: dict[str, Any] = dnssec._query_dnskey_raw(
            "::1",
            "example.com",
            timeout=2.0,
            udp_query=lambda _ns, query, _timeout: dnssec._query_udp("::1", query, 2.0, port=port),
        )

    assert result["success"] is True
    assert result["error"] is None
    keys = result["keys"]
    assert len(keys) == 1
    assert keys[0]["flags"] == 257
    assert keys[0]["protocol"] == 3
    assert keys[0]["algorithm"] == 8
    assert keys[0]["key_data"] == DNSKEY_RDATA[4:].hex()


@requires_ipv6
def test_dnssec_ds_over_ipv6_udp() -> None:
    with _udp_server("::1", _dns_udp_handler) as (_server, port):
        result: dict[str, Any] = dnssec._query_ds_raw(
            "::1",
            "example.com",
            timeout=2.0,
            udp_query=lambda _ns, query, _timeout: dnssec._query_udp("::1", query, 2.0, port=port),
        )

    assert result["success"] is True
    assert result["error"] is None
    records = result["records"]
    assert len(records) == 1
    assert records[0]["key_tag"] == 0x1234
    assert records[0]["algorithm"] == 8
    assert records[0]["digest_type"] == 2
    assert records[0]["digest"] == DS_RDATA[4:].hex()


@requires_ipv6
def test_dnssec_tcp_over_ipv6_loopback() -> None:
    query = dnssec._build_dns_query("example.com", dnssec.DNSKEY_QTYPE, want_dnssec=True)
    with _tcp_server("::1", _dns_tcp_handler) as (_server, port):
        response = dnssec._query_tcp("::1", query, timeout=2.0, port=port)

    assert response is not None
    assert response == _dns_response(query, dnssec.DNSKEY_QTYPE, DNSKEY_RDATA)


@requires_ipv6
def test_dnssec_cli_port_over_ipv6_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    import ethscan.cli as cli_module

    with _udp_server("::1", _dns_udp_handler) as (_server, port):
        # Force the stdlib raw backend through the exact module object the CLI
        # invokes, independent of optional dnspython availability/reloads.
        monkeypatch.setitem(cli_module.run_dnssec.__globals__, "DNS_AVAILABLE", False)
        data = _run_json(
            [
                "dnssec",
                "--target",
                "example.com",
                "--server",
                "::1",
                "--port",
                str(port),
                "--timeout",
                "2",
                "--output-format",
                "json",
            ]
        )

    assert data["validated"] is True
    assert data["dnskey"]["success"] is True
    assert len(data["dnskey"]["keys"]) == 1
    assert data["ds"]["success"] is True
    assert len(data["ds"]["records"]) == 1
