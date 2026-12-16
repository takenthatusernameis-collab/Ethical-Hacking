"""Differential property tests for ``netbios._parse_nbns_response``.

The existing ``test_netbios.py`` / ``test_netbios_branch_gaps.py`` cover the
NBSTAT RDATA decoder and a few fixed full responses, but the full DNS/NBNS
message parser (header, questions, compression pointers, answer records, NB
address records, unknown types, counts and flags) has not been compared against
an independent implementation. These tests build messages and expected results
from scratch using only the RFC 1001/1002 layouts and the DNS header/RR
structures, never calling any ``ethscan`` helper to produce the expectation.

The oracle decodes NetBIOS first-level names per RFC 1002 section 14.1, parses
NBSTAT RDATA per RFC 1002 section 4.2.18, and follows DNS compression pointers
with the same loop bound. It deliberately ignores the authority and additional
sections, matching the parser's documented scope (it reports their counts only).
When a message contains more than one NBSTAT answer the result is not specified,
so the generator emits at most one NBSTAT answer.

Deterministic seeds keep the suite fast and reproducible while exercising the
boundary paths that fixed examples miss: zero/multiple questions, zero/multiple
answers, compression pointers into the question, truncated names/RR headers/
RDATA, invalid compression pointers, and hostile random bytes.
"""

from __future__ import annotations

import random
import struct
from typing import Any

from ethscan.netbios import _parse_nbns_response

RR_NB = 0x0020
RR_NBSTAT = 0x0021
RR_IN = 0x0001
OWNER_NODE_TYPES = {0: "B-node", 1: "P-node", 2: "M-node", 3: "reserved"}
RCODE_NAMES = {
    0: "No error",
    1: "Format error",
    2: "Server failure",
    3: "Name error",
    4: "Unsupported option",
    5: "Refused",
    6: "Name in conflict",
    7: "DNS server (name in use)",
    8: "DNIND (duplicate name)",
    15: "Transaction rejected",
}


def oracle_encode_name_chars(name: str, suffix: int) -> bytes:
    padded = name.upper().encode("ascii", "replace").ljust(15, b" ")[:15]
    raw = padded + bytes([suffix & 0xFF])
    chars = bytearray()
    for byte in raw:
        chars.append((byte >> 4) + 0x41)
        chars.append((byte & 0x0F) + 0x41)
    return bytes(chars)


def oracle_encode_qname(name: str, suffix: int = 0) -> bytes:
    chars = oracle_encode_name_chars(name, suffix)
    return bytes([len(chars)]) + chars + b"\x00"


def oracle_decode_name_chars(chars: bytes) -> tuple[str, int]:
    if len(chars) % 2:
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
    name = raw[:15].rstrip(b" ").rstrip(b"\x00").decode("ascii", "replace")
    return name, raw[15]


def oracle_parse_name(data: bytes, offset: int) -> tuple[str, int]:
    labels: list[bytes] = []
    next_offset = offset
    jumped = False
    jumps = 0
    while offset < len(data):
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if (length & 0xC0) == 0xC0:
            if offset + 1 >= len(data):
                raise ValueError("truncated DNS compression pointer")
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            if not jumped:
                next_offset = offset + 2
            offset = pointer
            jumped = True
            jumps += 1
            if jumps > 16:
                raise ValueError("too many DNS compression pointers")
            continue
        offset += 1
        if offset + length > len(data):
            raise ValueError("truncated DNS label")
        labels.append(data[offset:offset + length])
        offset += length
    if not jumped:
        next_offset = offset
    raw = b"".join(labels)
    if raw:
        try:
            name, _ = oracle_decode_name_chars(raw)
        except ValueError:
            name = raw.decode("latin-1", "replace")
        return name, next_offset
    return "", next_offset


def oracle_parse_rdata(rdata: bytes) -> dict[str, Any]:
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
        flags = struct.unpack("!H", rdata[offset + 16:offset + 18])[0]
        offset += 18
        name = raw_name.rstrip(b" ").rstrip(b"\x00").decode("ascii", "replace")
        names.append({
            "name": name,
            "suffix": suffix,
            "suffix_hex": f"0x{suffix:02x}",
            "flags": {
                "group": bool(flags & 0x8000),
                "unique": not bool(flags & 0x8000),
                "owner_node_type": OWNER_NODE_TYPES.get(
                    (flags & 0x6000) >> 13, "reserved"
                ),
                "permanent": bool(flags & 0x0200),
                "transient": not bool(flags & 0x0200),
                "active": bool(flags & 0x0400),
                "conflict": bool(flags & 0x0800),
                "deregister": bool(flags & 0x1000),
                "raw": flags,
            },
        })
    mac = None
    if offset + 6 <= len(rdata):
        mac = ":".join(f"{byte:02x}" for byte in rdata[offset:offset + 6])
    return {"num_names": num_names, "names": names, "mac": mac}


def oracle_parse(data: bytes) -> dict[str, Any]:
    if len(data) < 12:
        raise ValueError("truncated NBNS header (need 12 bytes)")
    transaction_id, flags_raw, qdcount, ancount, nscount, arcount = struct.unpack(
        "!HHHHHH", data[:12]
    )
    offset = 12
    for _ in range(qdcount):
        _, offset = oracle_parse_name(data, offset)
        if offset + 4 > len(data):
            raise ValueError("truncated question record")
        offset += 4
    answers: list[dict[str, Any]] = []
    mac: str | None = None
    names: list[dict[str, object]] = []
    for _ in range(ancount):
        if offset >= len(data):
            raise ValueError("truncated answer record")
        _, offset = oracle_parse_name(data, offset)
        if offset + 10 > len(data):
            raise ValueError("truncated resource record header")
        rr_type, rr_class, ttl, rdlength = struct.unpack(
            "!HHIH", data[offset:offset + 10]
        )
        offset += 10
        if offset + rdlength > len(data):
            raise ValueError("truncated resource record RDATA")
        rdata = data[offset:offset + rdlength]
        offset += rdlength
        answer: dict[str, Any] = {
            "type": rr_type,
            "class": rr_class,
            "ttl": ttl,
            "rdata_length": rdlength,
        }
        if rr_type == RR_NBSTAT:
            parsed = oracle_parse_rdata(rdata)
            answer["type_name"] = "nbstat"
            answer["mac"] = parsed["mac"]
            answer["names"] = parsed["names"]
            answer["num_names"] = parsed["num_names"]
            if parsed["mac"]:
                mac = parsed["mac"]
            if parsed["names"]:
                names = parsed["names"]
        elif rr_type == RR_NB:
            answer["type_name"] = "nb"
            answer["address"] = (
                ".".join(str(byte) for byte in rdata[:4])
                if len(rdata) >= 4
                else None
            )
        else:
            answer["type_name"] = f"0x{rr_type:04x}"
        answers.append(answer)
    rcode = flags_raw & 0x000F
    return {
        "transaction_id": transaction_id,
        "flags": {
            "raw": flags_raw,
            "is_response": bool(flags_raw & 0x8000),
            "opcode": (flags_raw >> 11) & 0x0F,
            "rcode": rcode,
            "rcode_name": RCODE_NAMES.get(rcode, f"unknown ({rcode})"),
        },
        "question_count": qdcount,
        "answer_count": ancount,
        "authority_count": nscount,
        "additional_count": arcount,
        "answers": answers,
        "mac": mac,
        "names": names,
        "num_names": len(names),
    }


def _entry(name: str, suffix: int, flags: int) -> bytes:
    return (
        name.upper().encode("ascii", "replace").ljust(15, b" ")[:15]
        + bytes([suffix & 0xFF])
        + struct.pack("!H", flags)
    )


def _rdata(
    names: list[tuple[str, int, int]],
    mac: bytes | None = None,
    extra: bytes = b"",
) -> bytes:
    out = bytearray([len(names)])
    for name, suffix, flags in names:
        out += _entry(name, suffix, flags)
    if mac is not None:
        out += mac
    out += extra
    return bytes(out)


def _build(seed: int) -> bytes:
    rng = random.Random(seed)
    flags = rng.choice([0x8000, 0x0000]) | rng.randint(0, 0x0FFF)
    qdcount = rng.choice([0, 0, 1, 1, 2])
    ancount = rng.choice([0, 0, 1, 1, 2, 3])
    nscount = rng.choice([0, 0, 1])
    arcount = rng.choice([0, 0, 1])
    header = struct.pack(
        "!HHHHHH",
        rng.randint(0, 0xFFFF),
        flags,
        qdcount,
        ancount,
        nscount,
        arcount,
    )

    def question_name() -> bytes:
        if rng.random() < 0.5:
            return oracle_encode_qname(
                rng.choice(["MYHOST", "SERVER", "WORKGROUP", "A", "X" * 15]),
                rng.choice([0, 0x20, 0x1E]),
            )
        labels = rng.choice([[b"MYHOST"], [b"my", b"host"], [b"a", b"b", b"c"]])
        return b"".join(bytes([len(label)]) + label for label in labels) + b"\x00"

    questions = b"".join(
        question_name()
        + struct.pack("!HH", rng.choice([RR_NBSTAT, RR_NB, 0x000C]), RR_IN)
        for _ in range(qdcount)
    )

    def answer_name() -> bytes:
        if rng.random() < 0.7:
            return b"\xc0\x0c"
        return oracle_encode_qname(rng.choice(["MYHOST", "SERVER"]), rng.choice([0, 0x20]))

    answer_blob = b""
    emitted_nbstat = 0
    for _ in range(ancount):
        rr_type = rng.choice([RR_NBSTAT, RR_NB, 0x000C, 0x0010, 0xFFFF])
        if rr_type == RR_NBSTAT and emitted_nbstat >= 1:
            rr_type = rng.choice([RR_NB, 0x000C, 0x0010])
        if rr_type == RR_NBSTAT:
            emitted_nbstat += 1
            count = rng.randint(0, 4)
            entries = [
                (
                    rng.choice(["MYHOST", "SERVER", "WORKGROUP"]),
                    rng.choice([0, 0x20, 0x1E]),
                    rng.choice([0x0400, 0x8600, 0x0200, 0x1800, 0x0000]),
                )
                for _ in range(count)
            ]
            mac = (
                bytes(rng.randrange(256) for _ in range(6))
                if rng.random() < 0.9
                else None
            )
            rdata = _rdata(entries, mac, rng.choice([b"", b"\x00" * rng.randint(0, 8)]))
        elif rr_type == RR_NB:
            rdata = bytes(
                rng.randrange(256) for _ in range(rng.choice([0, 1, 4, 6, 16]))
            )
        else:
            rdata = bytes(
                rng.randrange(256) for _ in range(rng.choice([0, 1, 4, 10, 32]))
            )
        answer_blob += (
            answer_name()
            + struct.pack(
                "!HHIH",
                rr_type,
                RR_IN,
                rng.choice([0, 1, 0x12345678]),
                len(rdata),
            )
            + rdata
        )

    extra = b""
    if rng.random() < 0.3:
        rdata = bytes(rng.randrange(256) for _ in range(rng.choice([0, 4, 16])))
        extra = (
            oracle_encode_qname("X", 0)
            + struct.pack("!HHIH", rng.choice([RR_NB, 0x000C]), RR_IN, 0, len(rdata))
            + rdata
        )
    return header + questions + answer_blob + extra


def _normalize(message: dict[str, Any]) -> dict[str, Any]:
    result = dict(message)
    result["flags"] = dict(message["flags"])
    for answer in message["answers"]:
        if "names" in answer:
            for name in answer["names"]:
                name.pop("service_type", None)
    return result


def _run(message: bytes) -> tuple[str, Any]:
    try:
        return "ok", _normalize(_parse_nbns_response(message))
    except Exception as error:  # noqa: BLE001 - compare exception classes only
        return "error", type(error).__name__


def _run_oracle(message: bytes) -> tuple[str, Any]:
    try:
        return "ok", _normalize(oracle_parse(message))
    except Exception as error:  # noqa: BLE001 - compare exception classes only
        return "error", type(error).__name__


def _mutate(rng: random.Random, base: bytes) -> bytes:
    data = bytearray(base)
    mode = rng.random()
    if mode < 0.45 and data:
        data = data[: rng.randrange(len(data) + 1)]
    elif mode < 0.60:
        data.insert(rng.randrange(len(data) + 1), rng.randrange(256))
    elif mode < 0.70 and data:
        del data[rng.randrange(len(data))]
    elif mode < 0.85:
        for _ in range(rng.randint(1, 4)):
            if data:
                data[rng.randrange(len(data))] = rng.randrange(256)
    else:
        data = bytearray(rng.randrange(256) for _ in range(rng.randint(0, 80)))
    return bytes(data)


def test_full_response_matches_independent_oracle_valid_messages() -> None:
    for seed in range(3000):
        message = _build(seed)
        assert _run(message) == _run_oracle(message), message.hex()


def test_full_response_matches_independent_oracle_mutations() -> None:
    rng = random.Random(20261216)
    for _ in range(6000):
        message = _mutate(rng, _build(rng.randrange(5000)))
        assert _run(message) == _run_oracle(message), message.hex()


def test_full_response_hostile_bytes_raise_valueerror_or_succeed() -> None:
    rng = random.Random(20261217)
    for _ in range(3000):
        message = bytes(rng.randrange(256) for _ in range(rng.randint(0, 120)))
        status, payload = _run(message)
        if status == "error":
            assert payload == "ValueError", (message.hex(), payload)


def test_full_response_known_flags_and_counts() -> None:
    question = oracle_encode_qname("MYHOST", 0)
    answer_rdata = _rdata(
        [("MYHOST", 0x00, 0x0400), ("WORKGROUP", 0x00, 0x8600)],
        mac=b"\xa0\xb1\xc2\xd3\xe4\xf5",
    )
    message = (
        struct.pack("!HHHHHH", 0x1234, 0x8000 | 0x0003, 1, 1, 0, 0)
        + question
        + struct.pack("!HH", RR_NBSTAT, RR_IN)
        + b"\xc0\x0c"
        + struct.pack("!HHIH", RR_NBSTAT, RR_IN, 0, len(answer_rdata))
        + answer_rdata
    )
    parsed = _parse_nbns_response(message)
    assert parsed["transaction_id"] == 0x1234
    assert parsed["flags"] == {
        "raw": 0x8003,
        "is_response": True,
        "opcode": 0,
        "rcode": 3,
        "rcode_name": "Name error",
    }
    assert parsed["question_count"] == 1
    assert parsed["answer_count"] == 1
    assert parsed["authority_count"] == 0
    assert parsed["additional_count"] == 0
    assert parsed["mac"] == "a0:b1:c2:d3:e4:f5"
    assert parsed["num_names"] == 2
    assert [name["name"] for name in parsed["names"]] == ["MYHOST", "WORKGROUP"]
    assert parsed["names"][0]["flags"] == {
        "group": False,
        "unique": True,
        "owner_node_type": "B-node",
        "permanent": False,
        "transient": True,
        "active": True,
        "conflict": False,
        "deregister": False,
        "raw": 0x0400,
    }
    assert parsed["names"][1]["flags"]["group"] is True
    assert parsed["names"][1]["flags"]["owner_node_type"] == "B-node"


def test_full_response_nb_address_and_unknown_types() -> None:
    question = oracle_encode_qname("MYHOST", 0) + struct.pack("!HH", RR_NB, RR_IN)
    message = (
        struct.pack("!HHHHHH", 0x0001, 0x8000, 1, 2, 0, 0)
        + question
        + b"\xc0\x0c"
        + struct.pack("!HHIH", RR_NB, RR_IN, 60, 4)
        + bytes([192, 168, 1, 10])
        + b"\xc0\x0c"
        + struct.pack("!HHIH", 0x000C, RR_IN, 61, 3)
        + b"\x00\x01\x02"
    )
    parsed = _parse_nbns_response(message)
    assert parsed["question_count"] == 1
    assert parsed["answer_count"] == 2
    assert parsed["answers"][0]["type_name"] == "nb"
    assert parsed["answers"][0]["address"] == "192.168.1.10"
    assert parsed["answers"][1]["type_name"] == "0x000c"
    assert parsed["mac"] is None
    assert parsed["names"] == []
    assert parsed["num_names"] == 0