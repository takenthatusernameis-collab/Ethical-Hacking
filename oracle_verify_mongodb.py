#!/usr/bin/env python3
"""Independent oracle verification for ethscan.mongodb wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.mongodb against
stdlib oracles (struct / manual BSON walking) over a hostile input matrix.

Functions verified:
- _build_mongodb_message
- _build_buildinfo_request
- _parse_buildinfo_response
- _assess_buildinfo

The oracle re-implements the MongoDB Wire Protocol framing and the documented
buildInfo extraction using only stdlib, independently of the implementation.
The script runs silently on success, prints mismatches on failure, and exits
with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.mongodb import (
    _assess_buildinfo,
    _build_buildinfo_request,
    _build_mongodb_message,
    _parse_buildinfo_response,
)

OP_QUERY = 2004
OP_REPLY = 1
COLLECTION = b"admin.$cmd\x00"
STRING_FIELDS = ("sysInfo", "version", "versionArray", "modules", "encryptionOptions")
OLD_VERSION_FINDING = "Old MongoDB version detected (may lack security features)"


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct / manual BSON walking)
# ──────────────────────────────────────────────────────────────────────────────


def oracle_build_mongodb_message(request_id: int, response_to: int, opcode: int, data: bytes) -> bytes:
    """Oracle for _build_mongodb_message using struct little-endian packing."""
    header = struct.pack("<iiii", 16 + len(data), request_id, response_to, opcode)
    return header + data


def oracle_bson_string(name: str, value: str) -> bytes:
    """Encode one BSON string element (type 0x02) with stdlib encoding."""
    raw = value.encode("utf-8")
    return (
        b"\x02"
        + name.encode("utf-8")
        + b"\x00"
        + (len(raw) + 1).to_bytes(4, byteorder="little")
        + raw
        + b"\x00"
    )


def oracle_bson_doc(elements: list[bytes]) -> bytes:
    """Wrap BSON element bytes in a document with a correct total size and terminator."""
    body = b"".join(elements)
    return (len(body) + 5).to_bytes(4, byteorder="little") + body + b"\x00"


def oracle_bson_int32(name: str, value: int) -> bytes:
    return b"\x10" + name.encode() + b"\x00" + (value & 0xFFFFFFFF).to_bytes(4, byteorder="little")


def oracle_bson_double(name: str, value: float) -> bytes:
    return b"\x01" + name.encode() + b"\x00" + struct.pack("<d", value)


def oracle_bson_bool(name: str, value: bool) -> bytes:
    return b"\x08" + name.encode() + b"\x00" + (b"\x01" if value else b"\x00")


def oracle_build_buildinfo_request() -> bytes:
    """Oracle for _build_buildinfo_request: OP_QUERY for { buildInfo: 1 }."""
    doc = oracle_bson_doc([oracle_bson_string("buildInfo", "1")])
    body = (
        b"\x00\x00\x00\x00"
        + COLLECTION
        + struct.pack("<i", 0)
        + struct.pack("<i", 1)
        + doc
    )
    return oracle_build_mongodb_message(1, 0, OP_QUERY, body)


def oracle_parse_buildinfo_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_buildinfo_response using a real BSON document walker."""
    result: dict[str, Any] = {}
    if not data or len(data) < 36:
        return result

    number_returned = int.from_bytes(data[32:36], byteorder="little")
    if number_returned == 0:
        return result

    doc_data = data[36:]
    if len(doc_data) < 4:
        return result

    doc_size = int.from_bytes(doc_data[0:4], byteorder="little")
    end = doc_size
    if end > len(doc_data):
        end = len(doc_data)

    pos = 4
    while pos < end - 1:
        type_byte = doc_data[pos]
        pos += 1
        if type_byte == 0x00:
            break

        name_end = doc_data.find(b"\x00", pos)
        if name_end == -1 or name_end >= end:
            break
        name = doc_data[pos:name_end].decode("utf-8", errors="replace")
        pos = name_end + 1

        if type_byte == 0x02:
            if pos + 4 > end:
                break
            str_len = int.from_bytes(doc_data[pos:pos + 4], byteorder="little")
            pos += 4
            if pos + str_len > end:
                break
            value = doc_data[pos:pos + str_len - 1].decode("utf-8", errors="replace")
            pos += str_len
            if name in STRING_FIELDS:
                result[name] = value
        elif type_byte == 0x10:
            pos += 4
        elif type_byte == 0x01:
            pos += 8
        elif type_byte == 0x08:
            pos += 1
        elif type_byte == 0x0A:
            pass
        elif type_byte in (0x03, 0x04):
            if pos + 4 > end:
                break
            sub_size = int.from_bytes(doc_data[pos:pos + 4], byteorder="little")
            pos += 4 + sub_size
        else:
            break

    return result


def oracle_assess_buildinfo(buildinfo: dict[str, Any]) -> list[str]:
    """Oracle for _assess_buildinfo from the documented version heuristic."""
    findings: list[str] = []
    version = buildinfo.get("version", "")
    if version:
        findings.append(f"MongoDB server version: {version}")
        try:
            parts = str(version).strip().split(".")
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            if major < 2 or (major == 2 and minor <= 6):
                findings.append(OLD_VERSION_FINDING)
        except (ValueError, AttributeError, IndexError):
            pass

    sys_info = buildinfo.get("sysInfo", "")
    if sys_info:
        findings.append(f"Build environment: {sys_info}")

    modules = buildinfo.get("modules", "")
    if modules:
        findings.append(f"Modules: {modules}")

    return findings


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────


class BuildInfoReplyCase(NamedTuple):
    data: bytes
    desc: str
    well_formed: bool


def _op_reply(doc: bytes, number_returned: int = 1) -> bytes:
    header = struct.pack("<iiii", 36 + len(doc), 7, 3, OP_REPLY)
    body = (
        struct.pack("<I", 0)
        + struct.pack("<q", 0)
        + struct.pack("<I", 0)
        + struct.pack("<I", number_returned)
    )
    return header + body + doc


def generate_reply_inputs() -> list[BuildInfoReplyCase]:
    """Generate well-formed OP_REPLY documents plus hostile/truncated cases."""
    cases: list[BuildInfoReplyCase] = []

    def add(doc: bytes, desc: str, number_returned: int = 1) -> None:
        cases.append(BuildInfoReplyCase(_op_reply(doc, number_returned), desc, True))

    add(oracle_bson_doc([oracle_bson_string("version", "5.0.0")]), "version_only")
    add(
        oracle_bson_doc([
            oracle_bson_string("version", "4.4.1"),
            oracle_bson_string("sysInfo", "Linux x86_64"),
            oracle_bson_string("modules", "ssl"),
        ]),
        "version_sysinfo_modules",
    )
    add(
        oracle_bson_doc([
            oracle_bson_string("versionArray", "[5.0.0, 5]"),
            oracle_bson_string("encryptionOptions", "TLS"),
        ]),
        "versionArray_encryptionOptions",
    )
    add(
        oracle_bson_doc([
            oracle_bson_string("version", "2.6.0"),
            oracle_bson_string("sysInfo", "Darwin"),
            oracle_bson_string("modules", ""),
            oracle_bson_int32("ok", 1),
            oracle_bson_double("timestamp", 1.5),
            oracle_bson_bool("ready", True),
        ]),
        "mixed_scalars",
    )
    add(
        oracle_bson_doc([
            oracle_bson_string("version", "2"),
            oracle_bson_string("sysInfo", "s"),
            oracle_bson_string("modules", "m"),
        ]),
        "version_no_minor",
    )

    rng = random.Random(20261218)
    alphabet = "abcXYZ019 ._/-:@,+="
    for _ in range(300):
        fields = []
        for name in ("version", "sysInfo", "versionArray", "modules", "encryptionOptions"):
            if rng.random() < 0.55:
                value = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
                fields.append(oracle_bson_string(name, value))
        if not fields:
            fields.append(oracle_bson_string("version", "0.0"))
        add(oracle_bson_doc(fields), f"random_{len(fields)}_fields", True)

    for length in (0, 1, 2, 5, 8, 20, 35, 36, 40):
        cases.append(BuildInfoReplyCase(b"\x00" * length, f"short_{length}", False))

    cases.append(BuildInfoReplyCase(_op_reply(b"", number_returned=0), "zero_returned", False))
    cases.append(BuildInfoReplyCase(_op_reply(b"\x00" * 4, number_returned=0), "zero_returned_garbage", False))

    malformed = (
        b"\x02version\x00"
        + (100).to_bytes(4, byteorder="little")
        + b"short\x00"
    )
    cases.append(BuildInfoReplyCase(_op_reply(malformed), "truncated_string_length", False))
    cases.append(BuildInfoReplyCase(_op_reply(b"\x02version\x00"), "truncated_element", False))
    cases.append(BuildInfoReplyCase(_op_reply(b"\xff" * 40), "all_ff_doc", False))
    cases.append(BuildInfoReplyCase(_op_reply(b"\x00" * 64), "all_zero_doc", False))
    cases.append(BuildInfoReplyCase(b"\x00" * 35, "just_below_min_length", False))
    cases.append(BuildInfoReplyCase(b"\x00" * 37, "just_above_min_length", False))

    for _ in range(200):
        length = rng.randint(0, 160)
        cases.append(
            BuildInfoReplyCase(
                bytes(rng.randint(0, 255) for _ in range(length)),
                f"random_bytes_{length}",
                False,
            )
        )

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────


def _same_exception(ours: BaseException, oracle: BaseException) -> bool:
    return type(ours) is type(oracle)


def verify_build_mongodb_message() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261218)
    cases: list[tuple[int, int, int, bytes]] = []
    for _ in range(500):
        cases.append((
            rng.randint(0, 2**31 - 1),
            rng.randint(0, 2**31 - 1),
            rng.randint(0, 2**31 - 1),
            bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 200))),
        ))
    cases.append((1, 0, OP_QUERY, b""))
    cases.append((0, 0, 0, b""))
    cases.append((2**31 - 1, 2**31 - 1, 2**31 - 1, b"x" * 4096))

    for request_id, response_to, opcode, data in cases:
        label = f"_build_mongodb_message({request_id},{response_to},{opcode},{len(data)}b)"
        try:
            ours = _build_mongodb_message(request_id, response_to, opcode, data)
        except Exception as exc:  # noqa: BLE001 - compare exception behavior
            try:
                oracle_build_mongodb_message(request_id, response_to, opcode, data)
            except Exception as oracle_exc:  # noqa: BLE001 - compare exception behavior
                if not _same_exception(exc, oracle_exc):
                    mismatches.append((label, f"EXCEPTION {type(exc).__name__}", f"EXCEPTION {type(oracle_exc).__name__}"))
            else:
                mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_mongodb_message(request_id, response_to, opcode, data)
        if ours != expected:
            mismatches.append((label, ours.hex(), expected.hex()))
    return mismatches


def verify_build_buildinfo_request() -> list[tuple[str, str, str]]:
    ours = _build_buildinfo_request()
    expected = oracle_build_buildinfo_request()
    if ours != expected:
        return [("_build_buildinfo_request", ours.hex(), expected.hex())]
    return []


def verify_parse_buildinfo_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_reply_inputs():
        label = f"_parse_buildinfo_response({case.desc})"
        try:
            ours = _parse_buildinfo_response(case.data)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue

        if case.well_formed:
            expected = oracle_parse_buildinfo_response(case.data)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))
        else:
            if len(case.data) >= 36 and int.from_bytes(case.data[32:36], byteorder="little") != 0:
                continue
            if ours:
                mismatches.append((label, f"UNEXPECTED_DATA {ours!r}", "{}"))
    return mismatches


def verify_assess_buildinfo() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    versions = [
        "1.0.0", "1.9.9", "2.0.0", "2.4.1", "2.6.0", "2.6.1",
        "2.7.0", "2.10.0", "3.0.0", "3.6.0", "4.0.0", "4.4.1",
        "5.0.0", "6.0.0", "7.0.0", "8.0.0", "10.2.3",
    ]
    for version in versions:
        for extra in ({}, {"sysInfo": "Linux x86_64"}, {"modules": "ssl"}, {"sysInfo": "s", "modules": "m"}):
            buildinfo = {"version": version, **extra}
            label = f"_assess_buildinfo({buildinfo!r})"
            ours = _assess_buildinfo(buildinfo)
            expected = oracle_assess_buildinfo(buildinfo)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))

    hostile: list[Any] = [None, 0, 1, 3.14, True, [], {}, b"5.0.0", object()]
    for value in hostile:
        buildinfo = {"version": value}
        label = f"_assess_buildinfo(hostile version={value!r})"
        try:
            _assess_buildinfo(buildinfo)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_mongodb_message", verify_build_mongodb_message()),
        ("_build_buildinfo_request", verify_build_buildinfo_request()),
        ("_parse_buildinfo_response", verify_parse_buildinfo_response()),
        ("_assess_buildinfo", verify_assess_buildinfo()),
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