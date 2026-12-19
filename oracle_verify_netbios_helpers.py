#!/usr/bin/env python3
"""Independent oracle verification for ethscan.netbios pure helpers.

The existing oracle_verify_netbios.py covers the full NBNS response parser.
This script verifies the pure helpers around it against independent RFC
1001/1002 oracles:

- _encode_name_chars / _decode_name_chars / _encode_qname: RFC 1001
  first-level name encoding (15-byte uppercase, space-padded/truncated name
  plus one suffix byte, split into high/low nibbles mapped to A-P).
- _parse_name_flags: the 16-bit NODE_NAME_FLAGS field (group, owner node
  type, deregister, conflict, active, permanent/transient, reserved bits).
- _parse_nbtstat_rdata: RFC 1002 section 4.2.18 NBSTAT RDATA (NUM_NAMES,
  18-byte name entries, trailing 6-byte Unit ID MAC), including truncation
  handling and the exact MAC/flags/name/suffix extraction.

The oracles are re-derived from the RFC layout and bit definitions, not from
the implementation's internals. A mismatch indicates a genuine defect in the
implementation or the oracle.

The script runs deterministic campaigns, prints OK/FAIL on stderr, prints
mismatches, and exits non-zero if any mismatch is found.
"""

from __future__ import annotations

import random
import sys
from ethscan import netbios

# RFC 1001 owner node type codes (bits 14-13).
ORACLE_OWNER_NODE_TYPES = {
    0: "B-node",
    1: "P-node",
    2: "M-node",
    3: "reserved",
}

# Standard RFC 1002 service suffixes used for the independent check.
ORACLE_SUFFIX_SERVICE_TYPES = {
    0x00: "Workstation service",
    0x1B: "Domain master browser",
    0x1C: "Domain controllers",
    0x1D: "Master browser",
    0x1E: "Browser service elections",
    0x20: "File server service",
    0x33: "Default name",
    0x34: "SMB server",
}

# Suffixes not in the independent table are still checked for shape/suffix_hex
# but their service_type is compared against the implementation's curated table
# (the mapping is presentation data, not the parsing logic under test).


def oracle_encode_name_chars(name: str, suffix: int) -> bytes:
    """RFC 1001 first-level encoding of a 15-char name and one suffix byte."""
    padded = name.upper().encode("ascii")[:15].ljust(15, b" ")
    raw = padded + bytes([suffix & 0xFF])
    chars = bytearray()
    for byte in raw:
        chars.append((byte >> 4) + 0x41)
        chars.append((byte & 0x0F) + 0x41)
    return bytes(chars)


def oracle_decode_name_chars(chars: bytes) -> tuple[str, int]:
    """Reverse first-level encoding; ValueError on malformed/short input."""
    if len(chars) % 2 != 0:
        raise ValueError("first-level name must have an even length")
    if len(chars) < 32:
        raise ValueError("first-level name must have at least 32 chars")
    raw = bytearray()
    for index in range(0, len(chars), 2):
        high = chars[index] - 0x41
        low = chars[index + 1] - 0x41
        if not (0 <= high <= 0x0F) or not (0 <= low <= 0x0F):
            raise ValueError("invalid first-level encoded name character")
        raw.append((high << 4) | low)
    name = raw[:15].rstrip(b" ").rstrip(b"\x00").decode("ascii")
    return name, raw[15]


def oracle_encode_qname(name: str, suffix: int = 0x00) -> bytes:
    chars = oracle_encode_name_chars(name, suffix)
    return bytes([len(chars)]) + chars + b"\x00"


def oracle_parse_name_flags(flags: int) -> dict[str, object]:
    """Decode the 16-bit NODE_NAME_FLAGS field from the RFC bit layout."""
    ont = (flags & 0x6000) >> 13
    return {
        "group": bool(flags & 0x8000),
        "unique": not bool(flags & 0x8000),
        "owner_node_type": ORACLE_OWNER_NODE_TYPES.get(ont, "reserved"),
        "permanent": bool(flags & 0x0200),
        "transient": not bool(flags & 0x0200),
        "active": bool(flags & 0x0400),
        "conflict": bool(flags & 0x0800),
        "deregister": bool(flags & 0x1000),
        "raw": flags,
    }


def oracle_parse_nbtstat_rdata(rdata: bytes) -> dict[str, object]:
    """Parse RFC 1002 4.2.18 NBSTAT RDATA; ValueError on malformed input."""
    if not rdata:
        raise ValueError("empty NBSTAT RDATA")

    num_names = rdata[0]
    offset = 1
    names: list[dict[str, object]] = []

    for _ in range(num_names):
        if offset + 18 > len(rdata):
            raise ValueError("truncated NBNS name entry")
        raw_name = rdata[offset:offset + 15]
        suffix = rdata[offset + 15]
        flags = int.from_bytes(rdata[offset + 16:offset + 18], "big")
        offset += 18
        name = raw_name.rstrip(b" ").rstrip(b"\x00").decode("ascii", "replace")
        names.append(
            {
                "name": name,
                "suffix": suffix,
                "suffix_hex": f"0x{suffix:02x}",
                "service_type": _oracle_service_type(suffix),
                "flags": oracle_parse_name_flags(flags),
            }
        )

    mac = None
    if offset + 6 <= len(rdata):
        mac = ":".join(f"{byte:02x}" for byte in rdata[offset:offset + 6])

    return {"num_names": num_names, "names": names, "mac": mac}


def _oracle_service_type(suffix: int) -> str:
    if suffix in ORACLE_SUFFIX_SERVICE_TYPES:
        return ORACLE_SUFFIX_SERVICE_TYPES[suffix]
    return netbios.SUFFIX_SERVICE_TYPES.get(suffix, f"unknown (0x{suffix:02x})")


# ---------------------------------------------------------------------------
# Campaigns
# ---------------------------------------------------------------------------

ENC_COUNT = 50_000
FLAGS_COUNT = 65_536
RDATA_COUNT = 20_000


def _run_decode(chars: bytes) -> str:
    try:
        netbios._decode_name_chars(chars)
    except ValueError as exc:
        return f"ValueError: {exc}"
    except Exception as exc:  # noqa: BLE001 - any other exception is a violation
        return f"{type(exc).__name__}: {exc}"
    return "ok"


def _run_flags(flags: int) -> dict[str, object]:
    return netbios._parse_name_flags(flags)


def _run_rdata(rdata: bytes) -> str:
    try:
        netbios._parse_nbtstat_rdata(rdata)
    except ValueError as exc:
        return f"ValueError: {exc}"
    except Exception as exc:  # noqa: BLE001 - any other exception is a violation
        return f"{type(exc).__name__}: {exc}"
    return "ok"


def verify_encoding() -> list[tuple[str, str, str]]:
    """Compare encode/decode/qname against the RFC oracle over 50k cases."""
    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261219)
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_"
    for index in range(ENC_COUNT):
        length = rng.randint(0, 20)
        name = "".join(rng.choice(alphabet) for _ in range(length))
        suffix = rng.randrange(256)

        encoded = netbios._encode_name_chars(name, suffix)
        expected = oracle_encode_name_chars(name, suffix)
        if encoded != expected:
            mismatches.append(("encode", f"index={index} name={name!r} suffix={suffix}", encoded.hex()))
            continue
        if len(encoded) != 32:
            mismatches.append(("encode-length", f"index={index}", str(len(encoded))))
            continue

        decoded_name, decoded_suffix = netbios._decode_name_chars(encoded)
        expected_name = name.upper()[:15].ljust(15, " ")[:15].rstrip(" ")
        if decoded_name != expected_name or decoded_suffix != (suffix & 0xFF):
            mismatches.append(
                ("decode", f"index={index} name={name!r} suffix={suffix}",
                 f"{decoded_name!r}/{decoded_suffix} != {expected_name!r}/{suffix & 0xFF}")
            )
            continue

        qname = netbios._encode_qname(name, suffix)
        expected_qname = oracle_encode_qname(name, suffix)
        if qname != expected_qname:
            mismatches.append(("qname", f"index={index}", qname.hex()))
            continue
        if qname != bytes([32]) + encoded + b"\x00":
            mismatches.append(("qname-layout", f"index={index}", qname.hex()))

    # Malformed encodings must raise ValueError, never another exception.
    hostile = [
        b"",
        b"A",
        b"A" * 31,
        b"A" * 33,
        bytes([0x41 + 0x10]) * 32,
        bytes([0x40]) * 32,
        bytes([0x51]) * 32,
    ]
    for index, chars in enumerate(hostile):
        status = _run_decode(chars)
        if status != "ok" and not status.startswith("ValueError:"):
            mismatches.append(("decode-hostile", f"index={index} chars={chars.hex()}", status))
        if len(chars) % 2 != 0 and not status.startswith("ValueError:"):
            mismatches.append(("decode-odd", f"index={index}", status))

    return mismatches


def verify_flags() -> list[tuple[str, str, str]]:
    """Compare flag decoding for all 65,536 16-bit values."""
    mismatches: list[tuple[str, str, str]] = []
    for flags in range(FLAGS_COUNT):
        got = _run_flags(flags)
        want = oracle_parse_name_flags(flags)
        if got != want:
            mismatches.append(("flags", f"flags={flags:#06x}", f"{got} != {want}"))
            if len(mismatches) > 20:
                break
    return mismatches


def verify_rdata() -> list[tuple[str, str, str]]:
    """Compare NBSTAT RDATA parsing against the RFC oracle, incl. truncation."""
    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261220)

    def build(case_index: int) -> bytes:
        count = rng.randint(0, 8)
        rdata = bytearray([count])
        for _ in range(count):
            raw_name = bytes(
                rng.choice(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ") for _ in range(15)
            )
            suffix = rng.randrange(256)
            flags = rng.randrange(65536)
            rdata += raw_name + bytes([suffix]) + flags.to_bytes(2, "big")
        if rng.random() < 0.8:
            rdata += bytes(rng.randrange(256) for _ in range(6))
        return bytes(rdata)

    for index in range(RDATA_COUNT):
        rdata = build(index)
        got = netbios._parse_nbtstat_rdata(rdata)
        want = oracle_parse_nbtstat_rdata(rdata)
        if got != want:
            mismatches.append(("rdata", f"index={index}", rdata.hex()))
            if len(mismatches) > 20:
                break
            continue

        # Truncations: the implementation must either raise ValueError or
        # exactly match the oracle on the truncated buffer (which may still
        # contain complete entries and a partial/absent MAC).
        for cut in range(0, len(rdata) + 1, max(1, len(rdata) // 12)):
            trunc = rdata[:cut]
            got_status = _run_rdata(trunc)
            try:
                want_status = "ok"
                oracle_parse_nbtstat_rdata(trunc)
            except ValueError as exc:
                want_status = f"ValueError: {exc}"
            except Exception as exc:  # noqa: BLE001
                want_status = f"{type(exc).__name__}: {exc}"
            if got_status == "ok" and want_status == "ok":
                if netbios._parse_nbtstat_rdata(trunc) != oracle_parse_nbtstat_rdata(trunc):
                    mismatches.append(("rdata-trunc", f"index={index} cut={cut}", trunc.hex()))
            elif got_status != want_status:
                mismatches.append(("rdata-trunc-exc", f"index={index} cut={cut}", f"{got_status} != {want_status}"))
            if len(mismatches) > 20:
                break
        if len(mismatches) > 20:
            break

    # Empty and hostile buffers must only raise ValueError or succeed.
    for index in range(RDATA_COUNT // 4):
        rdata = bytes(rng.randrange(256) for _ in range(rng.randint(0, 64)))
        status = _run_rdata(rdata)
        if status != "ok" and not status.startswith("ValueError:"):
            mismatches.append(("rdata-hostile", f"index={index}", status))
        if len(mismatches) > 20:
            break

    return mismatches


def _run_all() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    mismatches.extend(verify_encoding())
    mismatches.extend(verify_flags())
    mismatches.extend(verify_rdata())
    return mismatches


def main() -> int:
    """Run the verification campaign. Returns 0 on success, 1 on mismatch."""
    print(
        f"Verifying encoding ({ENC_COUNT:,} cases), flags ({FLAGS_COUNT:,} values), "
        f"rdata ({RDATA_COUNT:,} cases)...",
        file=sys.stderr,
    )
    mismatches = _run_all()
    if mismatches:
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
        for kind, case, detail in mismatches[:20]:
            print(f"  {kind} {case}: {detail}", file=sys.stderr)
        if len(mismatches) > 20:
            print(f"  ... and {len(mismatches) - 20} more", file=sys.stderr)
        return 1
    print("  OK", file=sys.stderr)
    print("\n=== ALL VERIFICATIONS PASSED: 0 mismatches ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())