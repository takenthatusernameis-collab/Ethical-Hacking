"""End-to-end IPv6 transport coverage over real loopback sockets.

The module-level transport tests monkeypatch resolution and assert the socket
family. These tests additionally prove that a real AF_INET6 connection works
for the TCP text protocols, the connect-only OS fingerprint, and DNS over UDP
(including the dnssec CLI's --port option).
"""

from __future__ import annotations

import io
import json
import socket
import struct
import threading
from contextlib import contextmanager
from typing import Any, Iterator

import pytest
from click.testing import CliRunner

from ethscan.cli import cli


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
