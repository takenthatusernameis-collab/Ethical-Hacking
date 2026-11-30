"""Property tests for the pure NTP packet parsers in :mod:`ethscan.ntp`.

``_parse_time_response`` (RFC 5905 mode-4 server packet, including the nested
``ntp_to_unix`` 1900->1970 epoch conversion, the ``root_delay``/``root_dispersion``
``/ 2**16`` scaling, the ``reference_id`` formatting and the leap-indicator map)
and ``_parse_monlist_response`` (mode-7 monlist: header fields, error bit and the
8-byte peer records) feed the JSON/Markdown/CSV NTP assessment reports.
``tests/test_ntp.py`` only spot-checks them with a handful of fixed packets, so a
regression in the epoch offset, the fixed-point scaling, the signed precision
byte, the ``reference_id`` stratum branches, the peer address/port/mode/version
unpacking, or the truncated-peer skip would pass the examples.

These seeded property tests lock the full contract against independent LOCAL
oracles (no ethscan helper / constant is imported by the oracles).
"""
from __future__ import annotations

import random
import struct
from typing import Any

from ethscan import ntp

_SEED = 20261130

# Seconds between the NTP epoch (1900-01-01) and the Unix epoch (1970-01-01).
_NTP_UNIX_OFFSET = 2208988800

# Leap-indicator names, re-declared independently of ethscan.ntp.
_LEAP = {
    0: "no warning",
    1: "last minute has 61 seconds",
    2: "last minute has 59 seconds",
    3: "alarm condition",
}


def _oracle_ntp_to_unix(ntp_ts: int) -> float | None:
    """Independent NTP-64 -> Unix seconds conversion (0 -> None)."""
    if ntp_ts == 0:
        return None
    seconds = ntp_ts >> 32
    fraction = ntp_ts & 0xFFFFFFFF
    return seconds - _NTP_UNIX_OFFSET + fraction / 2**32


def _oracle_ref_id(ref_id: int, stratum: int) -> str:
    """Independent reference-id formatting (kiss / dotted / hex)."""
    if stratum == 0:
        return f"0x{ref_id:08x} (kiss-o'-death)"
    if stratum == 1:
        return ".".join(str((ref_id >> (8 * i)) & 0xFF) for i in reversed(range(4)))
    return f"0x{ref_id:08x}"


def _oracle_time_response(data: bytes) -> dict[str, Any]:
    """Independent decode of a 48-byte mode-4 time packet."""
    if len(data) < 48:
        return {"error": "Response too short for NTP time packet"}
    li_vn_mode = data[0]
    stratum = data[1]
    poll = data[2]
    precision = struct.unpack("!b", data[3:4])[0]
    root_delay = struct.unpack("!I", data[4:8])[0]
    root_dispersion = struct.unpack("!I", data[8:12])[0]
    ref_id = struct.unpack("!I", data[12:16])[0]
    ref_ts = struct.unpack("!Q", data[16:24])[0]
    orig_ts = struct.unpack("!Q", data[24:32])[0]
    recv_ts = struct.unpack("!Q", data[32:40])[0]
    xmit_ts = struct.unpack("!Q", data[40:48])[0]
    li = (li_vn_mode >> 6) & 0x3
    vn = (li_vn_mode >> 3) & 0x7
    mode = li_vn_mode & 0x7
    return {
        "leap_indicator": _LEAP.get(li, f"unknown ({li})"),
        "version": vn,
        "mode": mode,
        "stratum": stratum,
        "poll": poll,
        "precision": precision,
        "root_delay_ms": round(root_delay / 2**16 * 1000, 3),
        "root_dispersion_ms": round(root_dispersion / 2**16 * 1000, 3),
        "reference_id": _oracle_ref_id(ref_id, stratum),
        "reference_timestamp": _oracle_ntp_to_unix(ref_ts),
        "originate_timestamp": _oracle_ntp_to_unix(orig_ts),
        "receive_timestamp": _oracle_ntp_to_unix(recv_ts),
        "transmit_timestamp": _oracle_ntp_to_unix(xmit_ts),
    }


def _build_time_packet(
    li: int, vn: int, mode: int, stratum: int, poll: int, precision: int,
    root_delay: int, root_dispersion: int, ref_id: int, timestamps: list[int],
) -> bytes:
    li_vn_mode = (li << 6) | (vn << 3) | mode
    return struct.pack(
        "!BBBbIIIQQQQ",
        li_vn_mode, stratum, poll, precision,
        root_delay, root_dispersion, ref_id, *timestamps,
    )


def _random_time_packet(rng: random.Random) -> bytes:
    timestamps = [
        rng.choice([0, rng.randint(0, 0xFFFFFFFFFFFFFFFF)]) for _ in range(4)
    ]
    return _build_time_packet(
        rng.randint(0, 3), rng.randint(0, 7), rng.randint(0, 7),
        rng.randint(0, 255), rng.randint(0, 255), rng.randint(-128, 127),
        rng.randint(0, 0xFFFFFFFF), rng.randint(0, 0xFFFFFFFF),
        rng.randint(0, 0xFFFFFFFF), timestamps,
    )


def test_parse_time_response_matches_oracle_random() -> None:
    rng = random.Random(_SEED)
    for _ in range(5000):
        pkt = _random_time_packet(rng)
        assert ntp._parse_time_response(pkt) == _oracle_time_response(pkt)


def test_parse_time_response_epoch_and_scaling_boundaries() -> None:
    # All-zero timestamps -> None; max fraction/seconds -> exact conversion.
    zero = _build_time_packet(0, 4, 4, 2, 4, -20, 0, 0, 0, [0, 0, 0, 0])
    parsed = ntp._parse_time_response(zero)
    assert parsed["reference_timestamp"] is None
    assert parsed["transmit_timestamp"] is None
    assert parsed["root_delay_ms"] == 0.0
    assert parsed == _oracle_time_response(zero)

    max_ts = 0xFFFFFFFFFFFFFFFF
    full = _build_time_packet(0, 4, 4, 2, 4, 127, 0xFFFFFFFF, 0xFFFFFFFF, 0, [max_ts] * 4)
    parsed = ntp._parse_time_response(full)
    assert parsed["precision"] == 127
    assert parsed["root_delay_ms"] == round(0xFFFFFFFF / 2**16 * 1000, 3)
    assert parsed["transmit_timestamp"] == _oracle_ntp_to_unix(max_ts)
    assert parsed == _oracle_time_response(full)

    # Smallest negative precision byte must stay signed.
    neg = _build_time_packet(0, 4, 4, 2, 4, -128, 16384, 8192, 0, [1, 0, 0, 0])
    parsed = ntp._parse_time_response(neg)
    assert parsed["precision"] == -128
    assert parsed["root_delay_ms"] == 250.0
    assert parsed["root_dispersion_ms"] == 125.0
    assert parsed == _oracle_time_response(neg)


def test_parse_time_response_ref_id_and_leap_branches() -> None:
    # stratum 0 -> kiss-o'-death, stratum 1 -> dotted, stratum >=2 -> hex.
    for stratum, ref_id in ((0, 0xABCDEF00), (1, 0x01020304), (2, 0x41424344), (15, 0xDEADBEEF)):
        pkt = _build_time_packet(0, 4, 4, stratum, 4, -20, 0, 0, ref_id, [0, 0, 0, 0])
        parsed = ntp._parse_time_response(pkt)
        assert parsed["reference_id"] == _oracle_ref_id(ref_id, stratum)
        assert parsed == _oracle_time_response(pkt)
    # Every leap indicator value maps to its documented name.
    for li in range(4):
        pkt = _build_time_packet(li, 4, 4, 2, 4, -20, 0, 0, 0, [0, 0, 0, 0])
        assert ntp._parse_time_response(pkt)["leap_indicator"] == _LEAP[li]
    # Short packets report an in-band error, never raise.
    assert ntp._parse_time_response(b"\x00" * 47) == _oracle_time_response(b"\x00" * 47)


def _oracle_monlist_response(data: bytes) -> dict[str, Any]:
    """Independent decode of a mode-7 monlist packet."""
    if len(data) < 12:
        return {"error": "Response too short for NTP control packet"}
    li_vn_mode = data[0]
    r_m_impl = data[1]
    request_code = data[2]
    sequence = data[3]
    status = struct.unpack("!H", data[4:6])[0]
    assoc_id = struct.unpack("!H", data[6:8])[0]
    offset = struct.unpack("!H", data[8:10])[0]
    count = struct.unpack("!H", data[10:12])[0]
    li = (li_vn_mode >> 6) & 0x3
    vn = (li_vn_mode >> 3) & 0x7
    mode = li_vn_mode & 0x7
    r_bit = (r_m_impl >> 7) & 0x1
    impl = r_m_impl & 0x7F
    error = None
    if (status & 0x8000) != 0:
        error = "Server returned error bit in status"
    peer_count = 0
    peers = []
    if len(data) >= 12 + count * 8:
        peer_data = data[12:12 + count * 8]
        for i in range(0, len(peer_data), 8):
            chunk = peer_data[i:i + 8]
            if len(chunk) == 8:
                peer_addr = struct.unpack("!I", chunk[:4])[0]
                peer_port = struct.unpack("!H", chunk[4:6])[0]
                peer_mode = chunk[6]
                peer_version = chunk[7] & 0x7
                peer_count += 1
                peers.append({
                    "address": ".".join(
                        str((peer_addr >> (8 * j)) & 0xFF) for j in reversed(range(4))
                    ),
                    "port": peer_port,
                    "mode": peer_mode,
                    "version": peer_version,
                })
    return {
        "leap_indicator": li,
        "version": vn,
        "mode": mode,
        "response_bit": r_bit,
        "implementation": impl,
        "request_code": request_code,
        "sequence": sequence,
        "status": status,
        "association_id": assoc_id,
        "offset": offset,
        "count": count,
        "peer_count": peer_count,
        "peers": peers,
        "error": error,
    }


def _build_monlist_packet(
    rng: random.Random, count: int | None = None, truncate: bool = True,
) -> bytes:
    li_vn_mode = (rng.randint(0, 3) << 6) | (rng.randint(0, 7) << 3) | rng.randint(0, 7)
    r_m_impl = (rng.randint(0, 1) << 7) | rng.randint(0, 0x7F)
    header = struct.pack(
        "!BBBBHHHH",
        li_vn_mode, r_m_impl, rng.randint(0, 255), rng.randint(0, 255),
        rng.randint(0, 0xFFFF), rng.randint(0, 0xFFFF),
        rng.randint(0, 0xFFFF),
        rng.randint(0, 5) if count is None else count,
    )
    n = struct.unpack("!H", header[10:12])[0]
    peer_data = b""
    for _ in range(n):
        peer_data += struct.pack(
            "!IHBB", rng.randint(0, 0xFFFFFFFF), rng.randint(0, 0xFFFF),
            rng.randint(0, 255), rng.randint(0, 255),
        )
    if truncate and peer_data and rng.random() < 0.3:
        peer_data = peer_data[: rng.randint(0, len(peer_data))]
    return header + peer_data


def test_parse_monlist_response_matches_oracle_random() -> None:
    rng = random.Random(_SEED)
    for _ in range(5000):
        pkt = _build_monlist_packet(rng)
        assert ntp._parse_monlist_response(pkt) == _oracle_monlist_response(pkt)


def test_parse_monlist_response_header_and_peer_boundaries() -> None:
    # count=0 -> no peers; error bit set -> in-band error; version masked to 3 bits.
    rng = random.Random(_SEED + 1)
    empty = _build_monlist_packet(rng, count=0)
    parsed = ntp._parse_monlist_response(empty)
    assert parsed["peer_count"] == 0
    assert parsed["peers"] == []
    assert parsed == _oracle_monlist_response(empty)

    # A peer record with the high version bits set: only the low 3 bits count.
    li_vn_mode = (0 << 6) | (4 << 3) | 7
    header = struct.pack("!BBBBHHHH", li_vn_mode, 42, 0, 1, 0x8000, 0, 0, 1)
    peer = struct.pack("!IHBB", 0x0A000001, 123, 3, 0xFF)  # version byte 0xFF -> 7
    data = header + peer
    parsed = ntp._parse_monlist_response(data)
    assert parsed["error"] is not None
    assert parsed["peers"][0]["address"] == "10.0.0.1"
    assert parsed["peers"][0]["port"] == 123
    assert parsed["peers"][0]["mode"] == 3
    assert parsed["peers"][0]["version"] == 7
    assert parsed == _oracle_monlist_response(data)

    # Truncated peer chunk (count claims 1, only 4 bytes follow) is skipped.
    trunc = header + b"\x00\x00\x00\x00"
    parsed = ntp._parse_monlist_response(trunc)
    assert parsed["peer_count"] == 0
    assert parsed == _oracle_monlist_response(trunc)

    # Short control packet reports an in-band error, never raises.
    assert ntp._parse_monlist_response(b"\x00" * 11) == _oracle_monlist_response(b"\x00" * 11)


def test_parse_time_response_hostile_bytes_never_crash() -> None:
    rng = random.Random(_SEED + 2)
    for _ in range(3000):
        n = rng.randint(0, 64)
        data = bytes(rng.randint(0, 255) for _ in range(n))
        try:
            result = ntp._parse_time_response(data)
        except ValueError:
            continue
        assert isinstance(result, dict)


def test_parse_monlist_response_hostile_bytes_never_crash() -> None:
    rng = random.Random(_SEED + 3)
    for _ in range(3000):
        n = rng.randint(0, 64)
        data = bytes(rng.randint(0, 255) for _ in range(n))
        try:
            result = ntp._parse_monlist_response(data)
        except ValueError:
            continue
        assert isinstance(result, dict)