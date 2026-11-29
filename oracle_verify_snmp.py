#!/usr/bin/env python3
"""Independent oracle verification for ethscan.snmp wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.snmp against
stdlib oracles (struct only) over a hostile input matrix.

Functions verified:
- _encode_length
- _encode_tlv
- _encode_integer
- _encode_octet_string
- _encode_base128
- _encode_oid_value
- _encode_oid
- _encode_null
- _build_get_request
- _parse_tlv
- _split_first_subidentifier
- _parse_oid
- _decode_varbind_value
- _parse_snmp_message

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.snmp import (
    _build_get_request,
    _decode_varbind_value,
    _encode_base128,
    _encode_integer,
    _encode_length,
    _encode_null,
    _encode_oid,
    _encode_oid_value,
    _encode_octet_string,
    _encode_tlv,
    _parse_oid,
    _parse_snmp_message,
    _parse_tlv,
    _split_first_subidentifier,
    TAG_COUNTER32,
    TAG_COUNTER64,
    TAG_GAUGE32,
    TAG_INTEGER,
    TAG_IPADDRESS,
    TAG_NULL,
    TAG_OCTET_STRING,
    TAG_OID,
    TAG_SEQUENCE,
    TAG_TIMETICKS,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct)
# ──────────────────────────────────────────────────────────────────────────────

def oracle_encode_length(length: int) -> bytes:
    """Oracle for _encode_length using stdlib only."""
    if length < 0:
        raise ValueError("length must be non-negative")
    if length < 0x80:
        return bytes([length])
    encoded = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(encoded)]) + encoded


def oracle_encode_tlv(tag: int, value: bytes) -> bytes:
    """Oracle for _encode_tlv using stdlib only."""
    return bytes([tag]) + oracle_encode_length(len(value)) + value


def oracle_encode_integer(value: int) -> bytes:
    """Oracle for _encode_integer using stdlib only."""
    payload = value.to_bytes(max(1, (value.bit_length() + 8) // 8), "big", signed=True)
    return oracle_encode_tlv(TAG_INTEGER, payload)


def oracle_encode_octet_string(value: str) -> bytes:
    """Oracle for _encode_octet_string using stdlib only."""
    return oracle_encode_tlv(TAG_OCTET_STRING, value.encode("utf-8"))


def oracle_encode_base128(value: int) -> bytes:
    """Oracle for _encode_base128 using stdlib only."""
    if value < 0:
        raise ValueError("OID components must be non-negative")
    if value == 0:
        return b"\x00"
    groups = []
    while value > 0:
        groups.append(value & 0x7F)
        value >>= 7
    groups.reverse()
    return bytes(group | 0x80 for group in groups[:-1]) + bytes([groups[-1]])


def oracle_encode_oid_value(oid: str) -> bytes:
    """Oracle for _encode_oid_value using stdlib only."""
    components = [int(part) for part in oid.strip().strip(".").split(".") if part]
    if len(components) < 2:
        components.append(0)
    encoded = oracle_encode_base128(components[0] * 40 + components[1])
    for component in components[2:]:
        encoded += oracle_encode_base128(component)
    return encoded


def oracle_encode_oid(oid: str) -> bytes:
    """Oracle for _encode_oid using stdlib only."""
    return oracle_encode_tlv(TAG_OID, oracle_encode_oid_value(oid))


def oracle_encode_null() -> bytes:
    """Oracle for _encode_null using stdlib only."""
    return oracle_encode_tlv(TAG_NULL, b"")


def oracle_build_get_request(version: int, community: str, oids: list[str]) -> bytes:
    """Oracle for _build_get_request using stdlib only."""
    varbinds = b"".join(
        oracle_encode_tlv(TAG_SEQUENCE, oracle_encode_oid(oid) + oracle_encode_null()) for oid in oids
    )
    varbind_list = oracle_encode_tlv(TAG_SEQUENCE, varbinds)
    pdu_body = (
        oracle_encode_integer(0)  # request-id
        + oracle_encode_integer(0)  # error-status
        + oracle_encode_integer(0)  # error-index
        + varbind_list
    )
    pdu = oracle_encode_tlv(0xA0, pdu_body)  # TAG_GET_REQUEST
    message_body = oracle_encode_integer(version) + oracle_encode_octet_string(community) + pdu
    return oracle_encode_tlv(TAG_SEQUENCE, message_body)


def oracle_parse_tlv(data: bytes, offset: int) -> tuple[int, bytes, int]:
    """Oracle for _parse_tlv using stdlib only."""
    if offset >= len(data):
        raise ValueError("truncated TLV: missing tag")
    tag = data[offset]
    offset += 1
    if offset >= len(data):
        raise ValueError("truncated TLV: missing length")
    first = data[offset]
    offset += 1
    if first & 0x80:
        num_bytes = first & 0x7F
        if num_bytes == 0:
            raise ValueError("indefinite lengths are not supported")
        if offset + num_bytes > len(data):
            raise ValueError("truncated TLV: incomplete length")
        length = int.from_bytes(data[offset:offset + num_bytes], "big")
        offset += num_bytes
    else:
        length = first
    if offset + length > len(data):
        raise ValueError("truncated TLV: incomplete value")
    return tag, data[offset:offset + length], offset + length


def oracle_split_first_subidentifier(first_subidentifier: int) -> list[int]:
    """Oracle for _split_first_subidentifier using stdlib only."""
    if first_subidentifier < 40:
        return [0, first_subidentifier]
    if first_subidentifier < 80:
        return [1, first_subidentifier - 40]
    return [2, first_subidentifier - 80]


def oracle_parse_oid(value: bytes) -> str:
    """Oracle for _parse_oid using stdlib only."""
    if not value:
        return ""
    first_subidentifier = 0
    index = 0
    while index < len(value):
        byte = value[index]
        index += 1
        first_subidentifier = (first_subidentifier << 7) | (byte & 0x7F)
        if not (byte & 0x80):
            break
    components = oracle_split_first_subidentifier(first_subidentifier)
    component = 0
    for byte in value[index:]:
        component = (component << 7) | (byte & 0x7F)
        if not (byte & 0x80):
            components.append(component)
            component = 0
    return ".".join(str(part) for part in components)


def oracle_decode_varbind_value(tag: int, value: bytes) -> Any:
    """Oracle for _decode_varbind_value using stdlib only."""
    if tag == TAG_OCTET_STRING:
        return value.decode("utf-8", "replace")
    if tag == TAG_OID:
        return oracle_parse_oid(value)
    if tag == TAG_NULL:
        return None
    if tag == TAG_IPADDRESS:
        return ".".join(str(byte) for byte in value[:4])
    if tag in (TAG_INTEGER, TAG_COUNTER32, TAG_GAUGE32, TAG_TIMETICKS, TAG_COUNTER64):
        signed = tag == TAG_INTEGER
        return int.from_bytes(value, "big", signed=signed)
    return value.hex()


def oracle_parse_snmp_message(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_snmp_message using stdlib only."""
    tag, value, offset = oracle_parse_tlv(data, 0)
    if tag != TAG_SEQUENCE:
        raise ValueError("expected SEQUENCE at top level")
    if offset != len(data):
        raise ValueError("trailing data after top-level SEQUENCE")

    inner = value
    ptag, ver_value, poff = oracle_parse_tlv(inner, 0)
    if ptag != TAG_INTEGER:
        raise ValueError("expected INTEGER version")
    version = int.from_bytes(ver_value, "big", signed=True)

    ptag, comm_value, poff = oracle_parse_tlv(inner, poff)
    if ptag != TAG_OCTET_STRING:
        raise ValueError("expected OCTET STRING community")
    community = comm_value.decode("utf-8", "replace")

    ptag, pdu_value, poff = oracle_parse_tlv(inner, poff)
    if poff != len(inner):
        raise ValueError("trailing data after PDU")

    _PDU_TAGS = {
        0xA0: "get-request",
        0xA1: "get-next-request",
        0xA2: "get-response",
    }
    pdu_type = _PDU_TAGS.get(ptag, f"unknown (0x{ptag:02x})")

    ptag, v, o = oracle_parse_tlv(pdu_value, 0)
    if ptag != TAG_INTEGER:
        raise ValueError("expected INTEGER request-id")
    request_id = int.from_bytes(v, "big", signed=True)

    ptag, v, o = oracle_parse_tlv(pdu_value, o)
    if ptag != TAG_INTEGER:
        raise ValueError("expected INTEGER error-status")
    error_status = int.from_bytes(v, "big", signed=True)

    ptag, v, o = oracle_parse_tlv(pdu_value, o)
    if ptag != TAG_INTEGER:
        raise ValueError("expected INTEGER error-index")
    error_index = int.from_bytes(v, "big", signed=True)

    ptag, v, o = oracle_parse_tlv(pdu_value, o)
    if ptag != TAG_SEQUENCE:
        raise ValueError("expected SEQUENCE varbind-list")

    varbinds: list[dict[str, Any]] = []
    vb_off = 0
    while vb_off < len(v):
        vb_tag, vb_value, vb_off = oracle_parse_tlv(v, vb_off)
        if vb_tag != TAG_SEQUENCE:
            raise ValueError("expected SEQUENCE varbind")
        vtag, oid_value, o2 = oracle_parse_tlv(vb_value, 0)
        if vtag != TAG_OID:
            raise ValueError("expected OID in varbind")
        vtag2, val_value, _ = oracle_parse_tlv(vb_value, o2)
        value_type = "unknown"
        if vtag2 == TAG_OCTET_STRING:
            value_type = "octet-string"
        elif vtag2 == TAG_OID:
            value_type = "oid"
        elif vtag2 == TAG_NULL:
            value_type = "null"
        elif vtag2 == TAG_IPADDRESS:
            value_type = "ipaddress"
        elif vtag2 == TAG_INTEGER:
            value_type = "integer"
        elif vtag2 == TAG_COUNTER32:
            value_type = "counter32"
        elif vtag2 == TAG_GAUGE32:
            value_type = "gauge32"
        elif vtag2 == TAG_TIMETICKS:
            value_type = "timeticks"
        elif vtag2 == TAG_COUNTER64:
            value_type = "counter64"
        varbinds.append({
            "oid": oracle_parse_oid(oid_value),
            "value": oracle_decode_varbind_value(vtag2, val_value),
            "value_type": value_type,
        })

    return {
        "version": version,
        "community": community,
        "pdu_type": pdu_type,
        "request_id": request_id,
        "error_status": error_status,
        "error_index": error_index,
        "varbinds": varbinds,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class SnmpCase(NamedTuple):
    data: bytes
    desc: str


def generate_encode_length_inputs() -> list[tuple[int, str]]:
    cases: list[tuple[int, str]] = []
    cases.append((0, "zero"))
    cases.append((1, "one"))
    cases.append((127, "max_short"))
    cases.append((128, "min_long_1_byte"))
    cases.append((255, "max_1_byte"))
    cases.append((256, "min_2_byte"))
    cases.append((65535, "max_2_byte"))
    cases.append((65536, "min_3_byte"))
    cases.append((16777215, "max_3_byte"))
    cases.append((16777216, "min_4_byte"))
    return cases


def generate_encode_tlv_inputs() -> list[tuple[int, bytes, str]]:
    cases: list[tuple[int, bytes, str]] = []
    cases.append((TAG_INTEGER, b"\x00", "integer_zero"))
    cases.append((TAG_INTEGER, b"\x01", "integer_one"))
    cases.append((TAG_OCTET_STRING, b"hello", "octet_string"))
    cases.append((TAG_OCTET_STRING, b"", "empty_octet_string"))
    cases.append((TAG_OID, b"\x2b\x06\x01", "oid_value"))
    cases.append((TAG_NULL, b"", "null"))
    cases.append((TAG_SEQUENCE, b"\x02\x01\x00", "sequence_with_integer"))
    return cases


def generate_encode_integer_inputs() -> list[tuple[int, str]]:
    cases: list[tuple[int, str]] = []
    cases.append((0, "zero"))
    cases.append((1, "one"))
    cases.append((-1, "negative_one"))
    cases.append((127, "max_signed_byte"))
    cases.append((-128, "min_signed_byte"))
    cases.append((32767, "max_signed_short"))
    cases.append((-32768, "min_signed_short"))
    cases.append((2147483647, "max_signed_int32"))
    cases.append((-2147483648, "min_signed_int32"))
    return cases


def generate_encode_oid_inputs() -> list[tuple[str, str]]:
    cases: list[tuple[str, str]] = []
    cases.append(("1.3.6.1.2.1.1.1.0", "sysDescr"))
    cases.append(("1.3.6.1.2.1.1.2.0", "sysObjectID"))
    cases.append(("1.3.6.1.2.1.1.3.0", "sysUpTime"))
    cases.append(("1.3.6.1.2.1.1.5.0", "sysName"))
    cases.append(("1.3.6.1.4.1.8072.3.2.10", "netSnmp"))
    cases.append(("2.999", "arc2_large_second"))
    cases.append(("1.2.840.113549.1.1.1", "rsaEncryption"))
    cases.append(("0.0", "zero_zero"))
    cases.append(("1.3", "simple_1_3"))
    return cases


def generate_build_get_request_inputs() -> list[tuple[int, str, list[str], str]]:
    cases: list[tuple[int, str, list[str], str]] = []
    cases.append((0, "public", ["1.3.6.1.2.1.1.1.0"], "v1_single"))
    cases.append((1, "public", ["1.3.6.1.2.1.1.1.0"], "v2c_single"))
    cases.append((0, "private", ["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.2.0"], "v1_multi"))
    cases.append((1, "default", ["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.2.0", "1.3.6.1.2.1.1.3.0", "1.3.6.1.2.1.1.5.0"], "v2c_all"))
    cases.append((0, "", ["1.3.6.1.2.1.1.1.0"], "v1_empty_community"))
    return cases


def generate_parse_tlv_inputs() -> list[SnmpCase]:
    cases: list[SnmpCase] = []
    # Valid TLVs
    cases.append(SnmpCase(b"\x02\x01\x00", "integer_zero"))
    cases.append(SnmpCase(b"\x02\x01\x01", "integer_one"))
    cases.append(SnmpCase(b"\x04\x05hello", "octet_string"))
    cases.append(SnmpCase(b"\x04\x00", "empty_octet_string"))
    cases.append(SnmpCase(b"\x05\x00", "null"))
    cases.append(SnmpCase(b"\x06\x03\x2b\x06\x01", "oid"))
    cases.append(SnmpCase(b"\x30\x03\x02\x01\x00", "sequence_with_integer"))
    cases.append(SnmpCase(b"\x30\x00", "empty_sequence"))
    cases.append(SnmpCase(b"\x02\x02\x00\x80", "integer_two_bytes"))
    cases.append(SnmpCase(b"\x82\x02\x00\x80", "long_length_1_byte"))  # length 128
    cases.append(SnmpCase(b"\x04\x81\x80" + b"x" * 128, "long_length_octet_string"))

    # Truncated
    cases.append(SnmpCase(b"", "empty"))
    cases.append(SnmpCase(b"\x02", "missing_length"))
    cases.append(SnmpCase(b"\x02\x01", "missing_value"))
    cases.append(SnmpCase(b"\x04\x05hell", "truncated_octet_string"))
    cases.append(SnmpCase(b"\x30\x03\x02", "truncated_sequence"))
    cases.append(SnmpCase(b"\x02\x81", "incomplete_long_length"))
    cases.append(SnmpCase(b"\x02\x81\x00", "truncated_long_length"))
    cases.append(SnmpCase(b"\x02\x80", "indefinite_length"))

    # Hostile
    cases.append(SnmpCase(b"\x02\x82\x00\x80\x00\x00" + b"x" * 100, "length_exceeds_data"))
    cases.append(SnmpCase(b"\x02\x80", "indefinite_form"))

    rng = random.Random(20261129)
    for _ in range(100):
        length = rng.randint(0, 100)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(SnmpCase(random_data, f"random_{length}_bytes"))

    cases.append(SnmpCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(SnmpCase(b"\xFF" * 100, "all_0xff_100_bytes"))
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(SnmpCase(controls * 2, "control_chars"))
    cases.append(SnmpCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    return cases


def generate_parse_oid_inputs() -> list[SnmpCase]:
    cases: list[SnmpCase] = []
    cases.append(SnmpCase(b"\x2b\x06\x01\x02\x01\x01\x01\x00", "sysDescr"))
    cases.append(SnmpCase(b"\x2b\x06\x01\x02\x01\x01\x02\x00", "sysObjectID"))
    cases.append(SnmpCase(b"\x2b\x06\x01\x02\x01\x01\x03\x00", "sysUpTime"))
    cases.append(SnmpCase(b"\x2b\x06\x01\x02\x01\x01\x05\x00", "sysName"))
    cases.append(SnmpCase(b"\x2b\x06\x01\x04\x01\x81\x80\xf6\xc8\x03\x02\n", "netSnmp"))
    cases.append(SnmpCase(b"\x88\x37", "2.999_large_second"))
    cases.append(SnmpCase(b"\x2b\x06\x01\x02\x01\x01\x01", "no_null_terminator"))
    cases.append(SnmpCase(b"", "empty"))
    cases.append(SnmpCase(b"\xFF", "invalid_byte"))
    cases.append(SnmpCase(b"\x80\x80\x80", "all_continuation"))
    return cases


def generate_parse_snmp_message_inputs() -> list[SnmpCase]:
    cases: list[SnmpCase] = []

    # Valid v1 request
    v1_req = oracle_build_get_request(0, "public", ["1.3.6.1.2.1.1.1.0"])
    cases.append(SnmpCase(v1_req, "valid_v1_request"))

    # Valid v2c request
    v2c_req = oracle_build_get_request(1, "public", ["1.3.6.1.2.1.1.1.0"])
    cases.append(SnmpCase(v2c_req, "valid_v2c_request"))

    # Valid request with multiple OIDs
    multi_req = oracle_build_get_request(1, "public", ["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.2.0", "1.3.6.1.2.1.1.3.0", "1.3.6.1.2.1.1.5.0"])
    cases.append(SnmpCase(multi_req, "valid_multi_oid"))

    # Valid response (get-response)
    # We need to manually construct a response
    varbinds = b"".join(
        oracle_encode_tlv(TAG_SEQUENCE, oracle_encode_oid(oid) + oracle_encode_octet_string("test")) for oid in ["1.3.6.1.2.1.1.1.0"]
    )
    varbind_list = oracle_encode_tlv(TAG_SEQUENCE, varbinds)
    pdu_body = (
        oracle_encode_integer(1)
        + oracle_encode_integer(0)
        + oracle_encode_integer(0)
        + varbind_list
    )
    pdu = oracle_encode_tlv(0xA2, pdu_body)  # GET_RESPONSE
    response = oracle_encode_tlv(TAG_SEQUENCE, oracle_encode_integer(1) + oracle_encode_octet_string("public") + pdu)
    cases.append(SnmpCase(response, "valid_response"))

    # Truncated
    cases.append(SnmpCase(v1_req[:5], "truncated_v1_request"))
    cases.append(SnmpCase(v2c_req[:10], "truncated_v2c_request"))
    cases.append(SnmpCase(b"\x30\x10", "truncated_sequence_header"))
    cases.append(SnmpCase(b"\x30\x03\x02", "truncated_version"))

    # Wrong tag
    cases.append(SnmpCase(b"\x04\x00", "wrong_top_level_tag"))
    cases.append(SnmpCase(b"\x02\x01\x00", "integer_at_top_level"))

    # Malformed version
    malformed = oracle_encode_tlv(TAG_SEQUENCE, oracle_encode_octet_string("public") + pdu)
    cases.append(SnmpCase(malformed, "missing_version"))

    # Malformed community
    malformed2 = oracle_encode_tlv(TAG_SEQUENCE, oracle_encode_integer(0) + pdu)
    cases.append(SnmpCase(malformed2, "missing_community"))

    # Hostile
    rng = random.Random(20261129)
    for _ in range(100):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(SnmpCase(random_data, f"random_{length}_bytes"))

    cases.append(SnmpCase(b"\xFF" * 30, "all_0xff_30_bytes"))
    cases.append(SnmpCase(b"\xFF" * 100, "all_0xff_100_bytes"))
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(SnmpCase(controls * 3, "control_chars"))
    cases.append(SnmpCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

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


def verify_encode_length() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for length, desc in generate_encode_length_inputs():
        try:
            our_result = _encode_length(length)
            oracle_result = oracle_encode_length(length)
            if our_result != oracle_result:
                mismatches.append((f"_encode_length({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_encode_length({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_tlv() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for tag, value, desc in generate_encode_tlv_inputs():
        try:
            our_result = _encode_tlv(tag, value)
            oracle_result = oracle_encode_tlv(tag, value)
            if our_result != oracle_result:
                mismatches.append((f"_encode_tlv({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_encode_tlv({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_integer() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for value, desc in generate_encode_integer_inputs():
        try:
            our_result = _encode_integer(value)
            oracle_result = oracle_encode_integer(value)
            if our_result != oracle_result:
                mismatches.append((f"_encode_integer({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_encode_integer({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_octet_string() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        ("hello", "hello"),
        ("", "empty"),
        ("café", "unicode"),
        ("x" * 1000, "long"),
    ]
    for value, desc in test_cases:
        try:
            our_result = _encode_octet_string(value)
            oracle_result = oracle_encode_octet_string(value)
            if our_result != oracle_result:
                mismatches.append((f"_encode_octet_string({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError, UnicodeEncodeError) as e:
            mismatches.append((f"_encode_octet_string({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_base128() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        (0, "zero"),
        (1, "one"),
        (127, "max_7bit"),
        (128, "min_2byte"),
        (16383, "max_2byte"),
        (16384, "min_3byte"),
        (40, "arc_1_0"),
        (41, "arc_1_1"),
        (80, "arc_2_0"),
        (1079, "arc_2_999"),
    ]
    for value, desc in test_cases:
        try:
            our_result = _encode_base128(value)
            oracle_result = oracle_encode_base128(value)
            if our_result != oracle_result:
                mismatches.append((f"_encode_base128({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_encode_base128({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_oid_value() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for oid, desc in generate_encode_oid_inputs():
        try:
            our_result = _encode_oid_value(oid)
            oracle_result = oracle_encode_oid_value(oid)
            if our_result != oracle_result:
                mismatches.append((f"_encode_oid_value({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_encode_oid_value({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_oid() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for oid, desc in generate_encode_oid_inputs():
        try:
            our_result = _encode_oid(oid)
            oracle_result = oracle_encode_oid(oid)
            if our_result != oracle_result:
                mismatches.append((f"_encode_oid({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_encode_oid({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_encode_null() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    try:
        our_result = _encode_null()
        oracle_result = oracle_encode_null()
        if our_result != oracle_result:
            mismatches.append(("_encode_null", our_result.hex(), oracle_result.hex()))
    except (ValueError, TypeError) as e:
        mismatches.append(("_encode_null", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_build_get_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for version, community, oids, desc in generate_build_get_request_inputs():
        try:
            our_result = _build_get_request(version, community, oids)
            oracle_result = oracle_build_get_request(version, community, oids)
            if our_result != oracle_result:
                mismatches.append((f"_build_get_request({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_build_get_request({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_tlv() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_parse_tlv_inputs():
        try:
            our_tag, our_value, our_offset = _parse_tlv(case.data, 0)
        except (ValueError, TypeError) as e:
            our_result = f"EXCEPTION: {type(e).__name__}"
        else:
            our_result = f"({our_tag}, {our_value.hex()}, {our_offset})"

        try:
            oracle_tag, oracle_value, oracle_offset = oracle_parse_tlv(case.data, 0)
        except (ValueError, TypeError) as e:
            oracle_result = f"EXCEPTION: {type(e).__name__}"
        else:
            oracle_result = f"({oracle_tag}, {oracle_value.hex()}, {oracle_offset})"

        if our_result != oracle_result:
            mismatches.append((f"_parse_tlv({case.desc})", our_result, oracle_result))
    return mismatches


def verify_split_first_subidentifier() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        (0, "0_0"),
        (1, "0_1"),
        (39, "0_39"),
        (40, "1_0"),
        (41, "1_1"),
        (79, "1_39"),
        (80, "2_0"),
        (81, "2_1"),
        (1079, "2_999"),
    ]
    for value, desc in test_cases:
        try:
            our_result = _split_first_subidentifier(value)
            oracle_result = oracle_split_first_subidentifier(value)
            if our_result != oracle_result:
                mismatches.append((f"_split_first_subidentifier({desc})", str(our_result), str(oracle_result)))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_split_first_subidentifier({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_oid() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_parse_oid_inputs():
        try:
            our_result = _parse_oid(case.data)
            oracle_result = oracle_parse_oid(case.data)
            if our_result != oracle_result:
                mismatches.append((f"_parse_oid({case.desc})", our_result, oracle_result))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_parse_oid({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_decode_varbind_value() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        (TAG_OCTET_STRING, b"hello", "octet_string"),
        (TAG_OCTET_STRING, b"", "empty_octet_string"),
        (TAG_OID, b"\x2b\x06\x01\x02\x01\x01\x01\x00", "oid_sysDescr"),
        (TAG_NULL, b"", "null"),
        (TAG_IPADDRESS, b"\xc0\xa8\x01\x01", "ipaddress"),
        (TAG_INTEGER, b"\x00\x00\x00\x01", "integer"),
        (TAG_COUNTER32, b"\x00\x00\x00\x01", "counter32"),
        (TAG_GAUGE32, b"\x00\x00\x00\x01", "gauge32"),
        (TAG_TIMETICKS, b"\x00\x00\x00\x01", "timeticks"),
        (TAG_COUNTER64, b"\x00\x00\x00\x00\x00\x00\x00\x01", "counter64"),
    ]
    for tag, value, desc in test_cases:
        try:
            our_result = _decode_varbind_value(tag, value)
            oracle_result = oracle_decode_varbind_value(tag, value)
            if our_result != oracle_result:
                mismatches.append((f"_decode_varbind_value({desc})", repr(our_result), repr(oracle_result)))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_decode_varbind_value({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_snmp_message() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_parse_snmp_message_inputs():
        try:
            our_result = _parse_snmp_message(case.data)
            our_canon = _canonicalize_dict(our_result)
            our_str = str(our_canon)
        except (ValueError, TypeError) as e:
            our_str = f"EXCEPTION: {type(e).__name__}"

        try:
            oracle_result = oracle_parse_snmp_message(case.data)
            oracle_canon = _canonicalize_dict(oracle_result)
            oracle_str = str(oracle_canon)
        except (ValueError, TypeError) as e:
            oracle_str = f"EXCEPTION: {type(e).__name__}"

        if our_str != oracle_str:
            mismatches.append((f"_parse_snmp_message({case.desc})", our_str, oracle_str))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_encode_length", verify_encode_length()),
        ("_encode_tlv", verify_encode_tlv()),
        ("_encode_integer", verify_encode_integer()),
        ("_encode_octet_string", verify_encode_octet_string()),
        ("_encode_base128", verify_encode_base128()),
        ("_encode_oid_value", verify_encode_oid_value()),
        ("_encode_oid", verify_encode_oid()),
        ("_encode_null", verify_encode_null()),
        ("_build_get_request", verify_build_get_request()),
        ("_parse_tlv", verify_parse_tlv()),
        ("_split_first_subidentifier", verify_split_first_subidentifier()),
        ("_parse_oid", verify_parse_oid()),
        ("_decode_varbind_value", verify_decode_varbind_value()),
        ("_parse_snmp_message", verify_parse_snmp_message()),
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