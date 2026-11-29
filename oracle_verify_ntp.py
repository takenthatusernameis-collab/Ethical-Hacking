#!/usr/bin/env python3
"""Independent oracle verification for ethscan.ntp wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.ntp against
stdlib oracles (struct only) over a hostile input matrix.

Functions verified:
- _build_time_request
- _build_monlist_request
- _parse_time_response
- _parse_monlist_response
- _format_ref_id
- _format_timestamp (via oracle_format_timestamp)

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import datetime
import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.ntp import (
    _build_monlist_request,
    _build_time_request,
    _format_ref_id,
    _format_timestamp,
    _parse_monlist_response,
    _parse_time_response,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct)
# ──────────────────────────────────────────────────────────────────────────────

NTP_EPOCH_OFFSET = 2208988800  # 1900-01-01 to 1970-01-01 in seconds


def oracle_build_time_request() -> bytes:
    """Oracle for _build_time_request using stdlib struct only."""
    li_vn_mode = (0 << 6) | (4 << 3) | 3
    stratum = 0
    poll = 4
    precision = -20
    root_delay = 0
    root_dispersion = 0
    ref_id = 0
    ref_ts = 0
    orig_ts = 0
    recv_ts = 0
    xmit_ts = 0
    return struct.pack(
        "!BBBbIIIQQQQ",
        li_vn_mode,
        stratum,
        poll,
        precision,
        root_delay,
        root_dispersion,
        ref_id,
        ref_ts,
        orig_ts,
        recv_ts,
        xmit_ts,
    )


def oracle_build_monlist_request() -> bytes:
    """Oracle for _build_monlist_request using stdlib struct only."""
    li_vn_mode = (0 << 6) | (4 << 3) | 7
    r_m_impl = (0 << 7) | 42
    request_code = 0
    sequence = 1
    status = 0
    assoc_id = 0
    offset = 0
    count = 0
    return struct.pack(
        "!BBBBHHHH",
        li_vn_mode,
        r_m_impl,
        request_code,
        sequence,
        status,
        assoc_id,
        offset,
        count,
    )


def oracle_format_ref_id(ref_id: int, stratum: int) -> str:
    """Oracle for _format_ref_id using stdlib only."""
    if stratum == 0:
        return f"0x{ref_id:08x} (kiss-o'-death)"
    if stratum == 1:
        return ".".join(str((ref_id >> (8 * i)) & 0xFF) for i in reversed(range(4)))
    return f"0x{ref_id:08x}"


def oracle_format_timestamp(timestamp: float | object) -> str:
    """Oracle for _format_timestamp using stdlib only."""
    try:
        if isinstance(timestamp, (int, float)):
            dt = datetime.datetime.fromtimestamp(timestamp, tz=datetime.timezone.utc)
        else:
            raise TypeError
        return dt.isoformat()
    except (OverflowError, OSError, ValueError, TypeError):
        return f"<out-of-range ({timestamp})>"


def oracle_parse_time_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_time_response using stdlib struct only."""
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

    def ntp_to_unix(ntp_ts: int) -> float | None:
        if ntp_ts == 0:
            return None
        seconds = ntp_ts >> 32
        fraction = ntp_ts & 0xFFFFFFFF
        return seconds - NTP_EPOCH_OFFSET + fraction / 2**32

    leap_indicator = {
        0: "no warning",
        1: "last minute has 61 seconds",
        2: "last minute has 59 seconds",
        3: "alarm condition",
    }

    return {
        "leap_indicator": leap_indicator.get(li, f"unknown ({li})"),
        "version": vn,
        "mode": mode,
        "stratum": stratum,
        "poll": poll,
        "precision": precision,
        "root_delay_ms": round(root_delay / 2**16 * 1000, 3),
        "root_dispersion_ms": round(root_dispersion / 2**16 * 1000, 3),
        "reference_id": oracle_format_ref_id(ref_id, stratum),
        "reference_timestamp": ntp_to_unix(ref_ts),
        "originate_timestamp": ntp_to_unix(orig_ts),
        "receive_timestamp": ntp_to_unix(recv_ts),
        "transmit_timestamp": ntp_to_unix(xmit_ts),
    }


def oracle_parse_monlist_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_monlist_response using stdlib struct only."""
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
            chunk = peer_data[i:i+8]
            if len(chunk) == 8:
                peer_addr = struct.unpack("!I", chunk[:4])[0]
                peer_port = struct.unpack("!H", chunk[4:6])[0]
                peer_mode = chunk[6]
                peer_version = chunk[7] & 0x7
                peer_count += 1
                peers.append({
                    "address": ".".join(str((peer_addr >> (8 * j)) & 0xFF) for j in reversed(range(4))),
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


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class TimeResponseCase(NamedTuple):
    data: bytes
    desc: str


class MonlistResponseCase(NamedTuple):
    data: bytes
    desc: str


def generate_time_response_inputs() -> list[TimeResponseCase]:
    """Generate a comprehensive matrix of NTP time response packets."""
    cases: list[TimeResponseCase] = []

    # Valid responses
    valid_li_vn_mode = (0 << 6) | (4 << 3) | 4  # LI=0, VN=4, Mode=4 (server)
    valid_stratum = 2
    valid_poll = 4
    valid_precision = -20
    valid_root_delay = 12345
    valid_root_dispersion = 67890
    valid_ref_id = 0xC0A80101  # 192.168.1.1
    valid_ref_ts = 0xE3A5C00000000000  # example NTP timestamp
    valid_orig_ts = 0xE3A5C00012345678
    valid_recv_ts = 0xE3A5C00087654321
    valid_xmit_ts = 0xE3A5C000FEDCBA98

    valid_pkt = struct.pack(
        "!BBBbIIIQQQQ",
        valid_li_vn_mode,
        valid_stratum,
        valid_poll,
        valid_precision,
        valid_root_delay,
        valid_root_dispersion,
        valid_ref_id,
        valid_ref_ts,
        valid_orig_ts,
        valid_recv_ts,
        valid_xmit_ts,
    )
    cases.append(TimeResponseCase(valid_pkt, "valid_time_response"))

    # Edge case: all zeros (kiss-o'-death)
    kiss_pkt = struct.pack(
        "!BBBbIIIQQQQ",
        (0 << 6) | (4 << 3) | 4,
        0,  # stratum 0
        4,
        -20,
        0,
        0,
        0x4B4F4445,  # "KODE" ASCII
        0, 0, 0, 0,
    )
    cases.append(TimeResponseCase(kiss_pkt, "kiss_o_death"))

    # Edge case: stratum 1 (reference clock)
    stratum1_pkt = struct.pack(
        "!BBBbIIIQQQQ",
        (0 << 6) | (4 << 3) | 4,
        1,  # stratum 1
        4,
        -20,
        0,
        0,
        0x47505300,  # "GPS" ref_id
        0xE3A5C00000000000,
        0, 0, 0,
    )
    cases.append(TimeResponseCase(stratum1_pkt, "stratum1_ref_clock"))

    # Different LI values
    for li in range(4):
        li_pkt = struct.pack(
            "!BBBbIIIQQQQ",
            (li << 6) | (4 << 3) | 4,
            2, 4, -20, 0, 0, 0,
            0xE3A5C00000000000, 0, 0, 0,
        )
        cases.append(TimeResponseCase(li_pkt, f"li_{li}"))

    # Different VN values
    for vn in range(5):
        vn_pkt = struct.pack(
            "!BBBbIIIQQQQ",
            (0 << 6) | (vn << 3) | 4,
            2, 4, -20, 0, 0, 0,
            0xE3A5C00000000000, 0, 0, 0,
        )
        cases.append(TimeResponseCase(vn_pkt, f"vn_{vn}"))

    # Short responses (should error)
    for length in [0, 1, 2, 10, 24, 47]:
        short = b"\x00" * length
        cases.append(TimeResponseCase(short, f"short_{length}_bytes"))

    # Hostile: oversized
    cases.append(TimeResponseCase(valid_pkt + b"\x00" * 1000, "oversized_valid_plus_garbage"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(200):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(TimeResponseCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(TimeResponseCase(b"\xFF" * 48, "all_0xff_48_bytes"))
    cases.append(TimeResponseCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(TimeResponseCase(controls * 6, "control_chars"))

    # Hostile: non-ASCII bytes
    cases.append(TimeResponseCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 12, "high_bytes"))

    return cases


def generate_monlist_response_inputs() -> list[MonlistResponseCase]:
    """Generate a comprehensive matrix of NTP monlist response packets."""
    cases: list[MonlistResponseCase] = []

    # Valid response with no peers
    valid_pkt = struct.pack(
        "!BBBBHHHH",
        (0 << 6) | (4 << 3) | 7,  # LI=0, VN=4, Mode=7
        (0 << 7) | 42,             # R=0, Implementation=42
        0,                          # request_code
        1,                          # sequence
        0,                          # status
        0,                          # assoc_id
        0,                          # offset
        0,                          # count
    )
    cases.append(MonlistResponseCase(valid_pkt, "valid_no_peers"))

    # Valid response with peers
    count = 3
    peer_data = b""
    for i in range(count):
        # peer_addr (IPv4 as 32-bit), peer_port (16-bit), mode (8-bit), version (8-bit)
        peer_addr = 0xC0A80101 + i  # 192.168.1.1, 192.168.1.2, ...
        peer_port = 123 + i
        peer_mode = 3
        peer_version = 4
        peer_data += struct.pack("!IHBB", peer_addr, peer_port, peer_mode, peer_version)

    valid_with_peers = struct.pack(
        "!BBBBHHHH",
        (0 << 6) | (4 << 3) | 7,
        (0 << 7) | 42,
        0,
        1,
        0,
        0,
        0,
        count,
    ) + peer_data
    cases.append(MonlistResponseCase(valid_with_peers, f"valid_{count}_peers"))

    # Response with error bit in status
    error_pkt = struct.pack(
        "!BBBBHHHH",
        (0 << 6) | (4 << 3) | 7,
        (0 << 7) | 42,
        0,
        1,
        0x8000,  # error bit set
        0,
        0,
        0,
    )
    cases.append(MonlistResponseCase(error_pkt, "status_error_bit"))

    # Different LI, VN, Mode combinations
    for li in range(4):
        for vn in range(5):
            for mode in [3, 4, 7]:  # client, server, control
                mode_pkt = struct.pack(
                    "!BBBBHHHH",
                    (li << 6) | (vn << 3) | mode,
                    (0 << 7) | 42,
                    0, 1, 0, 0, 0, 0,
                )
                cases.append(MonlistResponseCase(mode_pkt, f"li{li}_vn{vn}_mode{mode}"))

    # R bit variations
    for r_bit in [0, 1]:
        r_pkt = struct.pack(
            "!BBBBHHHH",
            (0 << 6) | (4 << 3) | 7,
            (r_bit << 7) | 42,
            0, 1, 0, 0, 0, 0,
        )
        cases.append(MonlistResponseCase(r_pkt, f"r_bit_{r_bit}"))

    # Implementation variations
    for impl in [0, 1, 42, 43, 127]:
        impl_pkt = struct.pack(
            "!BBBBHHHH",
            (0 << 6) | (4 << 3) | 7,
            (0 << 7) | impl,
            0, 1, 0, 0, 0, 0,
        )
        cases.append(MonlistResponseCase(impl_pkt, f"impl_{impl}"))

    # Short responses (should error)
    for length in [0, 1, 2, 5, 11]:
        short = b"\x00" * length
        cases.append(MonlistResponseCase(short, f"short_{length}_bytes"))

    # Hostile: count says more peers than data provides
    malicious_pkt = struct.pack(
        "!BBBBHHHH",
        (0 << 6) | (4 << 3) | 7,
        (0 << 7) | 42,
        0, 1, 0, 0, 0,
        10,  # count=10 but no peer data
    )
    cases.append(MonlistResponseCase(malicious_pkt, "count_10_no_peer_data"))

    # Hostile: oversized
    cases.append(MonlistResponseCase(valid_with_peers + b"\x00" * 1000, "oversized_with_garbage"))

    # Hostile: random bytes
    rng = random.Random(20261129 + 1)
    for _ in range(200):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(MonlistResponseCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(MonlistResponseCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(MonlistResponseCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(MonlistResponseCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(MonlistResponseCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    # Hostile: peer data with malformed entries
    malformed_peer = struct.pack(
        "!BBBBHHHH",
        (0 << 6) | (4 << 3) | 7,
        (0 << 7) | 42,
        0, 1, 0, 0, 0,
        2,  # count=2 but only 1 peer worth of data
    ) + struct.pack("!IHBB", 0xC0A80101, 123, 3, 4)
    cases.append(MonlistResponseCase(malformed_peer, "count_2_only_1_peer"))

    return cases


def generate_timestamp_inputs() -> list[float | object]:
    """Generate timestamp inputs for _format_timestamp verification."""
    inputs: list[float | object] = []

    # Valid timestamps
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    inputs.extend([
        0.0,
        1.0,
        86400.0,  # 1 day
        31536000.0,  # 1 year
        now,
        now + 86400,
        now - 86400,
    ])

    # NTP epoch boundary
    inputs.append(float(NTP_EPOCH_OFFSET))

    # Edge cases that cause OverflowError/OSError/ValueError
    inputs.extend([
        float("inf"),
        float("-inf"),
        float("nan"),
        10**30,
        -10**30,
        2**63,
        -2**63,
        2**31,
        -2**31,
    ])

    # Non-numeric
    inputs.extend([
        "not a timestamp",
        None,
        [],
        {},
        object(),
    ])

    # Random
    rng = random.Random(20261129 + 2)
    for _ in range(500):
        if rng.random() < 0.3:
            inputs.append(rng.choice([
                float("inf"),
                float("-inf"),
                float("nan"),
                10**30,
                -10**30,
            ]))
        elif rng.random() < 0.5:
            inputs.append(rng.uniform(-10**10, 10**10))
        else:
            inputs.append(rng.choice([
                "string",
                None,
                [],
                {},
            ]))

    return inputs


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_build_time_request() -> list[tuple[str, str, str]]:
    """Verify _build_time_request against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    try:
        our_result = _build_time_request()
        oracle_result = oracle_build_time_request()
        if our_result != oracle_result:
            mismatches.append(("_build_time_request", our_result.hex(), oracle_result.hex()))
    except (ValueError, TypeError, struct.error) as e:
        mismatches.append(("_build_time_request", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_build_monlist_request() -> list[tuple[str, str, str]]:
    """Verify _build_monlist_request against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    try:
        our_result = _build_monlist_request()
        oracle_result = oracle_build_monlist_request()
        if our_result != oracle_result:
            mismatches.append(("_build_monlist_request", our_result.hex(), oracle_result.hex()))
    except (ValueError, TypeError, struct.error) as e:
        mismatches.append(("_build_monlist_request", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_format_ref_id() -> list[tuple[str, str, str]]:
    """Verify _format_ref_id against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        (0, 0),
        (0x4B4F4445, 0),  # "KODE" kiss-o'-death
        (0xC0A80101, 1),  # 192.168.1.1 stratum 1
        (0x47505300, 1),  # "GPS" stratum 1
        (0x12345678, 2),
        (0xFFFFFFFF, 2),
        (0x00000000, 2),
        (0x80808080, 3),
    ]
    for ref_id, stratum in test_cases:
        try:
            our_result = _format_ref_id(ref_id, stratum)
            oracle_result = oracle_format_ref_id(ref_id, stratum)
            if our_result != oracle_result:
                mismatches.append((f"_format_ref_id(0x{ref_id:08x}, {stratum})", our_result, oracle_result))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_format_ref_id(0x{ref_id:08x}, {stratum})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_format_timestamp() -> list[tuple[str, str, str]]:
    """Verify _format_timestamp against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for ts in generate_timestamp_inputs():
        ts_repr = repr(ts)
        try:
            our_result = _format_timestamp(ts)
            oracle_result = oracle_format_timestamp(ts)
            if our_result != oracle_result:
                mismatches.append((f"_format_timestamp({ts_repr})", our_result, oracle_result))
        except (ValueError, TypeError, OverflowError, OSError) as e:
            mismatches.append((f"_format_timestamp({ts_repr})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_time_response() -> list[tuple[str, str, str]]:
    """Verify _parse_time_response against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_time_response_inputs():
        try:
            our_result = _parse_time_response(case.data)
            oracle_result = oracle_parse_time_response(case.data)
            # Compare canonicalized (sorted keys for deterministic comparison)
            our_str = str(_canonicalize_dict(our_result))
            oracle_str = str(_canonicalize_dict(oracle_result))
            if our_str != oracle_str:
                mismatches.append((f"_parse_time_response({case.desc})", our_str, oracle_str))
        except (ValueError, TypeError, struct.error) as e:
            mismatches.append((f"_parse_time_response({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_monlist_response() -> list[tuple[str, str, str]]:
    """Verify _parse_monlist_response against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_monlist_response_inputs():
        try:
            our_result = _parse_monlist_response(case.data)
            oracle_result = oracle_parse_monlist_response(case.data)
            our_str = str(_canonicalize_dict(our_result))
            oracle_str = str(_canonicalize_dict(oracle_result))
            if our_str != oracle_str:
                mismatches.append((f"_parse_monlist_response({case.desc})", our_str, oracle_str))
        except (ValueError, TypeError, struct.error) as e:
            mismatches.append((f"_parse_monlist_response({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def _canonicalize_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Recursively canonicalize dict for order-independent comparison."""
    if not isinstance(d, dict):
        return d
    result: dict[str, Any] = {}
    for k in sorted(d.keys()):
        v = d[k]
        if isinstance(v, dict):
            result[k] = _canonicalize_dict(v)
        elif isinstance(v, list):
            result[k] = [
                _canonicalize_dict(item) if isinstance(item, dict) else item
                for item in v
            ]
        else:
            result[k] = v
    return result


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_time_request", verify_build_time_request()),
        ("_build_monlist_request", verify_build_monlist_request()),
        ("_format_ref_id", verify_format_ref_id()),
        ("_format_timestamp", verify_format_timestamp()),
        ("_parse_time_response", verify_parse_time_response()),
        ("_parse_monlist_response", verify_parse_monlist_response()),
    ]

    for func_name, mismatches in checks:
        if mismatches:
            all_mismatches.extend([(func_name,) + m for m in mismatches])
            print(f"  FAIL: {func_name}: {len(mismatches)} mismatches", file=sys.stderr)
        else:
            print(f"  OK: {func_name}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours}, oracle={oracle}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())