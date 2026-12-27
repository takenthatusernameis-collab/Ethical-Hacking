"""End-to-end IPv6 transport coverage over real loopback sockets.

The module-level transport tests monkeypatch resolution and assert the socket
family. These tests additionally prove that a real AF_INET6 connection works
for the TCP text protocols, the connect-only OS fingerprint, and DNS/NTP over
UDP (including the dnssec CLI's --port option and the NTP time/monlist probes).
"""

from __future__ import annotations

import io
import json
import socket
import struct
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

import pytest
from click.testing import CliRunner

from ethscan import dnssec
from ethscan.cli import cli
from test_ntp import _build_monlist_response, _build_time_response


def _ipv6_available() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
            sock.bind(("::1", 0))
    except OSError:
        return False
    return True


requires_ipv6 = pytest.mark.skipif(
    not _ipv6_available(), reason="IPv6 loopback is not available in this environment"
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


def _closed_port() -> int:
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
        sock.bind(("::1", 0))
        return sock.getsockname()[1]


@contextmanager
def _udp_dns_server(host: str) -> Iterator[tuple[socket.socket, int, list[int]]]:
    """Run a minimal DNS responder over UDP that answers every query empty.

    The responder echoes the question and returns a NOERROR with zero answers,
    which both DNS backends report as a clean (non-transport) result. The
    question qtypes are recorded so a test can prove which port received the
    DNSKEY/DS queries.
    """
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]
    seen: list[int] = []

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            qdcount = struct.unpack(">H", data[4:6])[0]
            offset = 12
            qtypes: list[int] = []
            try:
                for _ in range(qdcount):
                    while offset < len(data):
                        length = data[offset]
                        offset += 1
                        if length == 0:
                            break
                        offset += length
                    if offset + 4 > len(data):
                        return
                    qtypes.append(struct.unpack(">H", data[offset:offset + 2])[0])
                    offset += 4
            except IndexError:
                return
            seen.extend(qtypes)
            header = data[:2] + b"\x81\x80" + struct.pack(">HHHH", qdcount, 0, 0, 0)
            try:
                server.sendto(header + data[12:offset], addr)
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port, seen
    finally:
        server.close()


@contextmanager
def _udp_tc_only_dns_server(host: str) -> Iterator[tuple[socket.socket, int, list[int]]]:
    """UDP-only DNS responder that answers every query with TC=1, question-only.

    No TCP listener runs on the port, so the dnspython backend's TCP fallback
    (triggered by the TC bit) cannot complete. The question section is echoed
    back with no trailing OPT or additional records; the observed qtypes are
    returned so a test can prove both queries reached UDP.
    """
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]
    seen: list[int] = []

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            seen.append(_dns_qtype(data))
            header = data[:2] + b"\x83\x80" + struct.pack(">HHHH", 1, 0, 0, 0)
            try:
                server.sendto(header + data[12:_dns_question_end(data)], addr)
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port, seen
    finally:
        server.close()


DNSKEY_RDATA = struct.pack(">H", 257) + bytes([3, 8]) + b"\x01\x02\x03\x04\x05"
DS_RDATA = struct.pack(">H", 0x1234) + bytes([8, 2]) + b"\xaa" * 32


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


def _dns_question_end(data: bytes) -> int:
    offset = 12
    qdcount = struct.unpack(">H", data[4:6])[0]
    for _ in range(qdcount):
        while offset < len(data):
            length = data[offset]
            offset += 1
            if length == 0:
                break
            offset += length
        offset += 4  # qtype + qclass
    return offset


def _dns_qtype(query: bytes) -> int:
    _name, offset = dnssec._parse_dns_name(query, 12)
    return struct.unpack(">H", query[offset:offset + 2])[0]


def _dns_tcp_response(query: bytes, qtype: int, rdata: bytes) -> bytes:
    _name, offset = dnssec._parse_dns_name(query, 12)
    question = query[12:offset + 4]
    header = query[:2] + b"\x81\x80" + struct.pack(">HHHH", 1, 1, 0, 0)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", qtype, 1, 0, len(rdata)) + rdata
    return header + question + answer


def _dns_tcp_handler(conn: socket.socket, seen: list[int]) -> None:
    try:
        length = int.from_bytes(_recv_exactly(conn, 2), "big")
        query = _recv_exactly(conn, length)
    except OSError:
        return
    qtype = _dns_qtype(query)
    seen.append(qtype)
    if qtype == dnssec.DNSKEY_QTYPE:
        rdata = DNSKEY_RDATA
    elif qtype == dnssec.DS_QTYPE:
        rdata = DS_RDATA
    else:
        rdata = b""
    response = _dns_tcp_response(query, qtype, rdata)
    try:
        conn.sendall(struct.pack(">H", len(response)) + response)
    except OSError:
        pass


@contextmanager
def _udp_tcp_dns_server(host: str) -> Iterator[tuple[int, list[int], list[int]]]:
    """Local DNS responder on one ephemeral IPv6 port for UDP and TCP.

    UDP answers every query with TC=1 and no answers, forcing the client to
    retry over TCP; TCP answers DNSKEY/DS with full records. Both qtype lists
    are returned so a test can prove which queries reached which transport.
    """
    udp = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    udp.bind((host, 0))
    tcp = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp.bind((host, udp.getsockname()[1]))
    tcp.listen(8)
    port = udp.getsockname()[1]
    assert tcp.getsockname()[1] == port
    seen_udp: list[int] = []
    seen_tcp: list[int] = []

    def udp_serve() -> None:
        while True:
            try:
                data, addr = udp.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            qtype = _dns_qtype(data)
            seen_udp.append(qtype)
            header = data[:2] + b"\x83\x80" + struct.pack(">HHHH", 1, 0, 0, 0)
            try:
                udp.sendto(header + data[12:_dns_question_end(data)], addr)
            except OSError:
                return

    def tcp_serve() -> None:
        while True:
            try:
                conn, _ = tcp.accept()
            except OSError:
                return
            threading.Thread(target=_dns_tcp_handler, args=(conn, seen_tcp), daemon=True).start()

    udp_thread = threading.Thread(target=udp_serve, daemon=True)
    tcp_thread = threading.Thread(target=tcp_serve, daemon=True)
    udp_thread.start()
    tcp_thread.start()
    try:
        yield port, seen_udp, seen_tcp
    finally:
        udp.close()
        tcp.close()


@contextmanager
def _udp_ntp_server(host: str) -> Iterator[tuple[socket.socket, int, list[tuple[int, int]]]]:
    """Run a minimal IPv6 NTP responder for the time and monlist probes.

    Records ``(mode, request_length)`` for each datagram so a test can prove
    both the time (mode 3) and monlist (mode 7) probes reached the real UDP
    transport and recompute the amplification factor from the actual sizes.
    """
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]
    seen: list[tuple[int, int]] = []

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            mode = data[0] & 0x07
            if mode == 3 and len(data) < 48:
                continue
            seen.append((mode, len(data)))
            try:
                if mode == 3:
                    response = _build_time_response(
                        xmit_ts=((int(time.time()) + 2208988800) << 32),
                    )
                elif mode == 7:
                    response = _build_monlist_response(peer_count=2)
                else:
                    continue
                server.sendto(response, addr)
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port, seen
    finally:
        server.close()


@contextmanager
def _udp_ntp_hostile_server(host: str) -> Iterator[tuple[socket.socket, int, list[tuple[int, int]]]]:
    """Loopback NTP responder returning a truncated time packet and an empty monlist."""
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]
    seen: list[tuple[int, int]] = []

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            mode = data[0] & 0x07
            seen.append((mode, len(data)))
            try:
                if mode == 3:
                    server.sendto(b"\x00" * 12, addr)
                elif mode == 7:
                    server.sendto(b"\x00" * 12, addr)
                else:
                    continue
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port, seen
    finally:
        server.close()


@contextmanager
def _udp_ntp_monlist_hostile_server(
    host: str,
    build_monlist: Any,
) -> Iterator[tuple[socket.socket, int, list[tuple[int, int]]]]:
    """Loopback NTP responder: valid stratum-2 time reply, hostile monlist reply.

    *build_monlist* is called with no arguments and must return the bytes to
    send back for the mode-7 monlist probe (e.g. truncated peer data or the
    status error bit set). The mode-3 time probe always gets a well-formed
    stratum-2 response so the monlist path is reached over real UDP.
    """
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]
    seen: list[tuple[int, int]] = []

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            mode = data[0] & 0x07
            seen.append((mode, len(data)))
            try:
                if mode == 3:
                    response = _build_time_response(
                        stratum=2,
                        ref_id=0x0A0B0C0D,
                        xmit_ts=((int(time.time()) + 2208988800) << 32),
                    )
                elif mode == 7:
                    response = build_monlist()
                else:
                    continue
                server.sendto(response, addr)
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port, seen
    finally:
        server.close()


def _run_json(args: list[str]) -> dict[str, Any]:
    runner = CliRunner()
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def _resp_bulk(value: bytes | None) -> bytes:
    if value is None:
        return b"$-1\r\n"
    return f"${len(value)}\r\n".encode() + value + b"\r\n"


def _resp_array(values: list[bytes | None]) -> bytes:
    return f"*{len(values)}\r\n".encode() + b"".join(
        _resp_bulk(value) for value in values
    )


def _read_command(stream: io.BufferedIOBase) -> list[bytes] | None:
    line = stream.readline()
    if not line:
        return None
    if not line.startswith(b"*"):
        raise ValueError(f"expected RESP array, got {line!r}")
    count = int(line[1:-2])
    command: list[bytes] = []
    for _ in range(count):
        header = stream.readline()
        if not header or not header.startswith(b"$"):
            raise ValueError(f"expected RESP bulk string, got {header!r}")
        length = int(header[1:-2])
        if length == -1:
            command.append(b"")
            continue
        command.append(stream.read(length + 2)[:-2])
    return command


@requires_ipv6
def test_redis_ping_over_ipv6_loopback() -> None:
    def handler(conn: socket.socket) -> None:
        stream = conn.makefile("rwb")
        while True:
            command = _read_command(stream)
            if command is None:
                return
            name = command[0].upper()
            if name == b"PING":
                stream.write(b"+PONG\r\n")
                stream.flush()
            elif name == b"INFO":
                body = b"# Server\r\nredis_version:7.0.0\r\ntcp_port:0\r\n\r\n"
                stream.write(f"${len(body)}\r\n".encode() + body + b"\r\n")
                stream.flush()
            else:
                stream.write(b"+OK\r\n")
                stream.flush()

    with _tcp_server("::1", handler) as (_server, port):
        data = _run_json(
            [
                "redis",
                "--target",
                "::1",
                "--port",
                str(port),
                "--probes",
                "ping,info",
                "--output-format",
                "json",
            ]
        )

    assert data["target"] == "::1"
    assert data["port"] == port
    assert data["accessible"] is True
    assert data["ping"] == "PONG"
    assert data["info"]["redis_version"] == "7.0.0"
    assert data["error"] is None


@requires_ipv6
def test_redis_config_over_ipv6_loopback() -> None:
    def handler(conn: socket.socket) -> None:
        stream = conn.makefile("rwb")
        while True:
            command = _read_command(stream)
            if command is None:
                return
            name = command[0].upper()
            if (
                name == b"CONFIG"
                and len(command) >= 3
                and command[1].upper() == b"GET"
            ):
                reply = _resp_array(
                    [
                        b"bind",
                        b"0.0.0.0",
                        b"requirepass",
                        None,
                        b"dir",
                        b"/var/lib/redis",
                        b"dbfilename",
                        b"dump.rdb",
                    ]
                )
                stream.write(reply)
                stream.flush()
            else:
                stream.write(b"+OK\r\n")
                stream.flush()

    with _tcp_server("::1", handler) as (_server, port):
        data = _run_json(
            [
                "redis",
                "--target",
                "::1",
                "--port",
                str(port),
                "--probes",
                "config",
                "--output-format",
                "json",
            ]
        )

    assert data["target"] == "::1"
    assert data["port"] == port
    assert data["accessible"] is True
    assert data["config"]["bind"] == "0.0.0.0"
    assert data["config"]["dir"] == "/var/lib/redis"
    assert data["config"]["dbfilename"] == "dump.rdb"
    assert data["config"]["requirepass"] == ""
    assert "bind is set to 0.0.0.0 (exposed to network)" in data["dangerous_findings"]
    assert "no authentication (requirepass not set)" in data["dangerous_findings"]
    assert "writable dir configured: /var/lib/redis" in data["dangerous_findings"]
    assert "dbfilename configured: dump.rdb" in data["dangerous_findings"]
    assert data["error"] is None


@requires_ipv6
def test_memcached_version_and_stats_over_ipv6_loopback() -> None:
    def handler(conn: socket.socket) -> None:
        stream = conn.makefile("rwb")
        while True:
            line = stream.readline()
            if not line:
                return
            command = line.strip().lower()
            if command.startswith(b"version"):
                stream.write(b"VERSION 1.6.0\r\n")
                stream.flush()
            elif command.startswith(b"stats"):
                stream.write(b"STAT uptime 100\r\nSTAT curr_connections 1\r\nEND\r\n")
                stream.flush()
            else:
                stream.write(b"ERROR\r\n")
                stream.flush()

    with _tcp_server("::1", handler) as (_server, port):
        data = _run_json(
            [
                "memcached",
                "--target",
                "::1",
                "--port",
                str(port),
                "--output-format",
                "json",
            ]
        )

    assert data["target"] == "::1"
    assert data["port"] == port
    assert data["accessible"] is True
    assert data["version"] == "1.6.0"
    assert data["stats"]["uptime"] == "100"
    assert data["error"] is None


@requires_ipv6
def test_ntp_time_and_monlist_over_ipv6_loopback() -> None:
    """Drive the real CLI over IPv6/UDP against a loopback NTP responder.

    Both the time probe and the monlist amplification probe must complete
    over the real UDP transport, and the structured output must reflect the
    server's timestamps, version, and peer list.
    """
    with _udp_ntp_server("::1") as (_server, port, seen):
        data = _run_json(
            [
                "ntp",
                "--target",
                f"[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ]
        )

    assert data["host"] == "::1"
    assert data["port"] == port
    assert data["error"] is None
    assert [mode for mode, _length in seen] == [3, 7]
    monlist_request_length = next(length for mode, length in seen if mode == 7)

    time_response = data["time_response"]
    assert time_response["stratum"] == 2
    assert time_response["version"] == 4
    assert time_response["mode"] == 4
    assert time_response["reference_id"] == "0x0a0b0c0d"
    assert abs(time_response["transmit_timestamp"] - time.time()) < 5.0
    assert "NTP server version: 4" in data["findings"]

    monlist = data["monlist_response"]
    assert monlist["error"] is None
    assert monlist["peer_count"] == 2
    assert len(monlist["peers"]) == 2
    assert data["is_reflector"] is True
    expected_amplification = round(
        len(_build_monlist_response(peer_count=2)) / monlist_request_length, 2
    )
    assert data["amplification_factor"] == expected_amplification


@requires_ipv6
def test_ntp_hostile_truncated_time_and_empty_monlist_over_ipv6_loopback() -> None:
    """Hostile NTP responder: truncated time packet + empty monlist must not crash."""
    with _udp_ntp_hostile_server("::1") as (_server, port, seen):
        result = CliRunner().invoke(
            cli,
            [
                "ntp",
                "--target",
                f"[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    data = json.loads(result.output)
    assert data["error"] is not None and data["error"] != ""
    time_response = data["time_response"]
    assert "error" in time_response
    monlist = data["monlist_response"]
    assert monlist is None or "error" in monlist
    assert [mode for mode, _length in seen] == [3]


@contextmanager
def _udp_ntp_stratum_server(
    host: str,
    stratum: int,
    ref_id: int,
) -> Iterator[tuple[socket.socket, int, list[tuple[int, int]]]]:
    """Loopback NTP responder with a configurable time stratum/reference ID.

    Returns a well-formed 48-byte time response with the given stratum and
    reference ID for the mode-3 probe, and a normal two-peer monlist response
    for the mode-7 probe, so both the stratum formatting and the monlist path
    are exercised over real UDP.
    """
    server = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    server.bind((host, 0))
    port = server.getsockname()[1]
    seen: list[tuple[int, int]] = []

    def serve() -> None:
        while True:
            try:
                data, addr = server.recvfrom(4096)
            except OSError:
                return
            if len(data) < 12:
                continue
            mode = data[0] & 0x07
            seen.append((mode, len(data)))
            try:
                if mode == 3:
                    response = _build_time_response(
                        stratum=stratum,
                        ref_id=ref_id,
                        xmit_ts=((int(time.time()) + 2208988800) << 32),
                    )
                elif mode == 7:
                    response = _build_monlist_response(peer_count=2)
                else:
                    continue
                server.sendto(response, addr)
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server, port, seen
    finally:
        server.close()


@requires_ipv6
def test_ntp_stratum1_dotted_refid_over_ipv6_loopback() -> None:
    """A stratum-1 server reports its dotted-quad reference ID over real UDP."""
    with _udp_ntp_stratum_server("::1", 1, 0x01020304) as (_server, port, seen):
        data = _run_json(
            [
                "ntp",
                "--target",
                f"[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ]
        )

    assert data["error"] is None
    assert [mode for mode, _length in seen] == [3, 7]

    time_response = data["time_response"]
    assert time_response["stratum"] == 1
    assert time_response["version"] == 4
    assert time_response["mode"] == 4
    assert time_response["reference_id"] == "1.2.3.4"
    assert abs(time_response["transmit_timestamp"] - time.time()) < 5.0

    monlist = data["monlist_response"]
    assert monlist["error"] is None
    assert monlist["peer_count"] == 2
    assert len(monlist["peers"]) == 2
    assert data["is_reflector"] is True
    expected_amplification = round(
        len(_build_monlist_response(peer_count=2)) / next(length for mode, length in seen if mode == 7),
        2,
    )
    assert data["amplification_factor"] == expected_amplification


@requires_ipv6
def test_ntp_kiss_of_death_stratum0_over_ipv6_loopback() -> None:
    """A stratum-0 kiss-o'-death time response is surfaced in-band, not a crash."""
    with _udp_ntp_stratum_server("::1", 0, 0x52415445) as (_server, port, seen):
        result = CliRunner().invoke(
            cli,
            [
                "ntp",
                "--target",
                f"[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    data = json.loads(result.output)
    assert data["error"] is None
    assert [mode for mode, _length in seen] == [3, 7]

    time_response = data["time_response"]
    assert time_response["stratum"] == 0
    assert time_response["reference_id"] == "0x52415445 (kiss-o'-death)"

    monlist = data["monlist_response"]
    assert monlist["error"] is None
    assert monlist["peer_count"] == 2
    assert len(monlist["peers"]) == 2


@requires_ipv6
def test_ntp_hostile_monlist_truncated_peer_over_ipv6_loopback() -> None:
    """Hostile monlist: count=2 but only one complete 8-byte peer record.

    The parser requires 12 + count*8 bytes; with only 8 peer bytes present it
    yields peer_count=0 / peers=[] / error=None (silent truncation, current
    contract). This test characterizes that behavior; converting silent
    truncation into an in-band error is a source change requiring a separate
    oracle_verify_ntp review and a deliberate contract decision.
    """

    def build_monlist() -> bytes:
        # count=2 (16 peer bytes expected) but only one complete record (8 bytes)
        return _build_monlist_response(peer_count=2, peers_data=b"\x00" * 8)

    with _udp_ntp_monlist_hostile_server("::1", build_monlist) as (_server, port, seen):
        result = CliRunner().invoke(
            cli,
            [
                "ntp",
                "--target",
                f"[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    data = json.loads(result.output)
    assert data["error"] is None
    assert [mode for mode, _length in seen] == [3, 7]
    monlist = data["monlist_response"]
    assert monlist["error"] is None
    assert monlist["peer_count"] == 0
    assert monlist["peers"] == []
    assert data["is_reflector"] is False
    assert data["amplification_factor"] is None


@requires_ipv6
def test_ntp_hostile_monlist_status_error_bit_over_ipv6_loopback() -> None:
    """Hostile monlist: status error bit set -> in-band error, no crash."""

    def build_monlist() -> bytes:
        # count=1 with one complete peer record and the status error bit set
        return _build_monlist_response(peer_count=1, error_bit=True)

    with _udp_ntp_monlist_hostile_server("::1", build_monlist) as (_server, port, seen):
        result = CliRunner().invoke(
            cli,
            [
                "ntp",
                "--target",
                f"[::1]:{port}",
                "--timeout",
                "2",
                "--output-format",
                "json",
            ],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    data = json.loads(result.output)
    assert data["error"] is None
    assert [mode for mode, _length in seen] == [3, 7]
    monlist = data["monlist_response"]
    assert isinstance(monlist["error"], str) and monlist["error"] != ""
    assert "error" in monlist["error"].lower()


@requires_ipv6
def test_osdetect_open_and_closed_ports_over_ipv6_loopback() -> None:
    closed = _closed_port()

    def handler(conn: socket.socket) -> None:
        conn.close()

    with _tcp_server("::1", handler) as (_server, open_port):
        data = _run_json(
            [
                "osdetect",
                "--target",
                "::1",
                "--ports",
                f"{open_port},{closed}",
                "--output-format",
                "json",
            ]
        )

    assert data["target"] == "::1"
    assert data["ports_probed"] == 2
    by_port = {probe["port"]: probe for probe in data["probes"]}
    assert by_port[open_port]["connected"] is True
    assert by_port[open_port]["response"] == "SYN-ACK"
    assert by_port[closed]["connected"] is False


def _assert_transport_error(error: object) -> None:
    """Accept either in-band transport-failure wording used by the backends."""
    assert isinstance(error, str) and error, "missing transport error"
    assert "Traceback" not in error
    assert "no response" in error or "timed out" in error.lower(), error


@requires_ipv6
def test_dnssec_over_ipv6_loopback_unreachable_server() -> None:
    """dnssec --server ::1 routes over IPv6 and reports the failure in-band.

    Nothing listens on ::1:53 here, so both the DNSKEY and DS queries time out;
    the command must still exit 0 and surface the errors inside the JSON body
    instead of raising a traceback. This exercises the CLI wiring (server
    validation + pass-through to run_dnssec) over an IPv6 loopback endpoint.
    """
    data = _run_json(
        [
            "dnssec",
            "--target",
            "example.com",
            "--server",
            "::1",
            "--timeout",
            "1.0",
            "--output-format",
            "json",
        ]
    )

    assert data["target"] == "example.com"
    assert data["domain"] == "example.com"
    assert data["validated"] is False
    assert data["dnskey"]["success"] is False
    assert data["dnskey"]["keys"] == []
    _assert_transport_error(data["dnskey"]["error"])
    assert data["ds"]["success"] is False
    assert data["ds"]["records"] == []
    _assert_transport_error(data["ds"]["error"])
    assert len(data["chain"]) == 1
    assert data["chain"][0]["zone"] == "example.com"
    assert data["chain"][0]["dnskey"]["success"] is False
    assert any(
        data["dnskey"]["error"] in note or data["ds"]["error"] in note
        for note in data["notes"]
    )


@requires_ipv6
def test_dnssec_cli_port_queries_local_ipv6_server() -> None:
    """dnssec --port sends DNSKEY/DS to the given IPv6 port, not 53.

    A minimal local responder on an ephemeral ::1 port answers with an empty
    NOERROR, which both DNS backends report as a clean, non-transport result.
    The test proves the CLI wired --port through to the transport by asserting
    that the DNSKEY (48) and DS (43) queries reached that port. If the CLI
    ignored --port it would query ::1:53 (closed here) and report a timeout
    instead, so this guards the newly added option end to end.
    """
    with _udp_dns_server("::1") as (_server, port, seen):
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
                "2.0",
                "--output-format",
                "json",
            ]
        )

    assert data["domain"] == "example.com"
    assert data["validated"] is False
    assert data["dnskey"]["success"] is True
    assert data["dnskey"]["keys"] == []
    assert data["ds"]["success"] is True
    assert data["ds"]["records"] == []
    assert 48 in seen, f"DNSKEY query never reached the --port server (saw {seen})"
    assert 43 in seen, f"DS query never reached the --port server (saw {seen})"


@requires_ipv6
def test_dnssec_falls_back_to_tcp_on_truncated_udp_response() -> None:
    """dnssec retries a TC=1 UDP answer over TCP on the same port.

    The UDP listener marks every response truncated, so the dnspython backend
    must reissue the DNSKEY/DS queries over TCP and return the full records.
    Asserting that TCP saw both qtypes (and that UDP saw them too) proves the
    fallback used the --port endpoint rather than silently accepting a stub.
    """
    with _udp_tcp_dns_server("::1") as (port, udp_seen, tcp_seen):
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
                "2.0",
                "--output-format",
                "json",
            ]
        )

    assert data["domain"] == "example.com"
    assert data["validated"] is True
    assert data["dnskey"]["success"] is True
    assert len(data["dnskey"]["keys"]) == 1
    assert data["ds"]["success"] is True
    assert len(data["ds"]["records"]) == 1
    assert dnssec.DNSKEY_QTYPE in udp_seen, f"DNSKEY never reached UDP (saw {udp_seen})"
    assert dnssec.DS_QTYPE in udp_seen, f"DS never reached UDP (saw {udp_seen})"
    assert dnssec.DNSKEY_QTYPE in tcp_seen, f"DNSKEY never reached TCP (saw {tcp_seen})"
    assert dnssec.DS_QTYPE in tcp_seen, f"DS never reached TCP (saw {tcp_seen})"


@requires_ipv6
def test_dnssec_raw_backend_falls_back_to_tcp_on_truncated_udp_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stdlib raw backend also retries TC=1 over TCP before reporting.

    Forces DNS_AVAILABLE=False so the raw UDP/TCP path (which only falls back
    on no-response or >512 bytes today) is exercised end to end over IPv6.
    """
    import ethscan.cli as cli_module

    with _udp_tcp_dns_server("::1") as (port, udp_seen, tcp_seen):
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
                "2.0",
                "--output-format",
                "json",
            ]
        )

    assert data["domain"] == "example.com"
    assert data["validated"] is True
    assert data["dnskey"]["success"] is True
    assert len(data["dnskey"]["keys"]) == 1
    assert data["ds"]["success"] is True
    assert len(data["ds"]["records"]) == 1
    assert dnssec.DNSKEY_QTYPE in udp_seen and dnssec.DS_QTYPE in udp_seen
    assert dnssec.DNSKEY_QTYPE in tcp_seen and dnssec.DS_QTYPE in tcp_seen


@requires_ipv6
def test_dnssec_dnspython_tcp_fallback_failure_path_no_tcp_listener() -> None:
    """dnspython TC=1 with no TCP listener fails in-band, no traceback.

    A UDP-only responder on an ephemeral ::1 port returns a well-formed TC=1
    (question-only) response with no trailing OPT. The dnspython backend retries
    over TCP, but no TCP listener exists, so the connect is refused. The command
    must exit 0 and surface the transport failure inside the JSON body instead
    of raising a traceback; both DNSKEY (48) and DS (43) queries must reach UDP.
    """
    with _udp_tc_only_dns_server("::1") as (_server, port, seen):
        runner = CliRunner()
        result = runner.invoke(
            cli,
            [
                "dnssec",
                "--target",
                "example.com",
                "--server",
                "::1",
                "--port",
                str(port),
                "--timeout",
                "1.0",
                "--output-format",
                "json",
            ],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output, result.output
    data = json.loads(result.output)

    assert data["target"] == "example.com"
    assert data["domain"] == "example.com"
    assert data["validated"] is False
    assert data["dnskey"]["success"] is False
    assert isinstance(data["dnskey"]["error"], str) and data["dnskey"]["error"]
    assert "Traceback" not in data["dnskey"]["error"], data["dnskey"]["error"]
    assert data["ds"]["success"] is False
    assert isinstance(data["ds"]["error"], str) and data["ds"]["error"]
    assert "Traceback" not in data["ds"]["error"], data["ds"]["error"]
    assert dnssec.DNSKEY_QTYPE in seen, f"DNSKEY query never reached UDP (saw {seen})"
    assert dnssec.DS_QTYPE in seen, f"DS query never reached UDP (saw {seen})"


@requires_ipv6
def test_ntp_monlist_count_mismatch_yields_empty_peers_over_ipv6_loopback() -> None:
    """Monlist count=2 but only one complete peer record -> parser yields 0 peers."""
    with _udp_ntp_monlist_hostile_server(
        "::1",
        lambda: _build_monlist_response(peer_count=2, peers_data=b"\x7f\x00\x00\x01\x00\x00\x03\xd2\x03\x04"),
    ) as (_server, port, seen):
        result = CliRunner().invoke(
            cli,
            ["ntp", "--target", f"[::1]:{port}", "--timeout", "2", "--output-format", "json"],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    data = json.loads(result.output)
    monlist = data["monlist_response"]
    assert monlist is not None
    assert monlist["peer_count"] == 0
    assert monlist["peers"] == []
    assert monlist["error"] is None


@requires_ipv6
def test_ntp_monlist_error_bit_surfaces_inband_error_over_ipv6_loopback() -> None:
    """Monlist response with status error bit -> in-band error string."""
    with _udp_ntp_monlist_hostile_server(
        "::1", lambda: _build_monlist_response(peer_count=1, error_bit=True)
    ) as (_server, port, seen):
        result = CliRunner().invoke(
            cli,
            ["ntp", "--target", f"[::1]:{port}", "--timeout", "2", "--output-format", "json"],
        )

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    data = json.loads(result.output)
    monlist = data["monlist_response"]
    assert monlist is not None
    assert isinstance(monlist["error"], str) and monlist["error"]
