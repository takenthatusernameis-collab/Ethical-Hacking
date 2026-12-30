#!/usr/bin/env python3
"""Independent oracle verification for ethscan.dnsbrute pure helpers.

This script verifies the pure helper functions in ethscan.dnsbrute against
stdlib oracles over a hostile input matrix.

Functions verified:
- build_axfr_query (against RFC 1035 wire format specification)
- _parse_dns_name (against a from-scratch wire-format decoder)
- parse_dns_response (against a from-scratch RFC 1035 response parser)
- _extract_ns_records (against a from-scratch record parser)
- _is_subdomain_of (against a from-scratch domain relationship checker)

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import TypedDict

from ethscan.dnsbrute import (
    _extract_ns_records,
    _is_subdomain_of,
    _parse_dns_name,
    build_axfr_query,
    parse_dns_response,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

class _OracleDnsAnswer(TypedDict):
    name: str
    type: int


class _OracleDnsResponse(TypedDict):
    valid: bool
    query_id: int | None
    response_code: int | None
    response_code_name: str | None
    question_count: int
    answer_count: int
    authority_count: int
    additional_count: int
    answers: list[_OracleDnsAnswer]


RCODE_NAMES = {
    0: "NOERROR",
    1: "FORMERR",
    2: "SERVFAIL",
    3: "NXDOMAIN",
    4: "NOTIMP",
    5: "REFUSED",
    6: "YXDOMAIN",
    7: "YXRRSET",
    8: "NXRRSET",
    9: "NOTAUTH",
    10: "NOTZONE",
}


def oracle_build_axfr_query(zone: str, query_id: int = 0x2B00) -> bytes:
    """Oracle for build_axfr_query using stdlib only.

    Builds a TCP-prefixed DNS AXFR query message per RFC 1035 / RFC 5936.
    """
    header = struct.pack(">HHHHHH", query_id, 0x0000, 1, 0, 0, 0)
    labels = [label for label in zone.strip().rstrip(".").split(".") if label]
    question = b"".join(
        bytes([len(label)]) + label.encode("ascii", errors="replace")
        for label in labels
    ) + b"\x00"
    question += struct.pack(">HH", 252, 1)  # AXFR QTYPE = 252, CLASS = IN (1)
    message = header + question
    return struct.pack(">H", len(message)) + message


def oracle_parse_dns_name(data: bytes, offset: int) -> tuple[str, int]:
    """Oracle for _parse_dns_name using stdlib only.

    Parses a (possibly compressed) DNS name starting at offset.
    Returns (name, new_offset).
    """
    labels: list[str] = []
    jumped = False
    end_offset = offset
    seen = set()

    while True:
        if offset >= len(data):
            break
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(data):
                offset += 2
                break
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            if pointer in seen or pointer >= len(data):
                offset += 2
                break
            seen.add(pointer)
            if not jumped:
                end_offset = offset + 2
                jumped = True
            offset = pointer
            continue
        if length & 0xC0 != 0:
            offset += 1
            break
        offset += 1
        if offset + length > len(data):
            break
        labels.append(data[offset:offset + length].decode("ascii", errors="replace"))
        offset += length

    if not jumped:
        end_offset = offset
    return ".".join(labels), end_offset


def oracle_parse_dns_response(data: bytes) -> _OracleDnsResponse:
    """Oracle for parse_dns_response using stdlib only.

    Parses a raw DNS response message (without TCP length prefix).
    """
    result: _OracleDnsResponse = {
        "valid": False,
        "query_id": None,
        "response_code": None,
        "response_code_name": None,
        "question_count": 0,
        "answer_count": 0,
        "authority_count": 0,
        "additional_count": 0,
        "answers": [],
    }
    if len(data) < 12:
        return result

    query_id = struct.unpack(">H", data[0:2])[0]
    flags = struct.unpack(">H", data[2:4])[0]
    response_code = flags & 0x000F
    question_count = struct.unpack(">H", data[4:6])[0]
    answer_count = struct.unpack(">H", data[6:8])[0]
    authority_count = struct.unpack(">H", data[8:10])[0]
    additional_count = struct.unpack(">H", data[10:12])[0]

    result.update(
        {
            "valid": True,
            "query_id": query_id,
            "response_code": response_code,
            "response_code_name": RCODE_NAMES.get(response_code, "UNKNOWN"),
            "question_count": question_count,
            "answer_count": answer_count,
            "authority_count": authority_count,
            "additional_count": additional_count,
        }
    )

    offset = 12
    for _ in range(question_count):
        _, offset = oracle_parse_dns_name(data, offset)
        offset += 4

    answers: list[_OracleDnsAnswer] = []
    for _ in range(answer_count):
        name, offset = oracle_parse_dns_name(data, offset)
        if offset + 10 > len(data):
            break
        record_type = struct.unpack(">H", data[offset:offset + 2])[0]
        rdlength = struct.unpack(">H", data[offset + 8:offset + 10])[0]
        offset += 10 + rdlength
        answers.append({"name": name, "type": record_type})

    result["answers"] = answers
    return result


def oracle_extract_ns_records(records: list[object]) -> list[str]:
    """Oracle for _extract_ns_records using stdlib only.

    Extracts NS record target hostnames from AXFR records.
    """
    ns_names: set[str] = set()
    for record in records:
        if not isinstance(record, str):
            continue
        parts = record.split()
        if len(parts) >= 4 and parts[3] == "NS":
            target = parts[4] if len(parts) > 4 else ""
            if target:
                ns_names.add(target.rstrip("."))
    return sorted(ns_names)


def oracle_is_subdomain_of(hostname: str, domain: str) -> bool:
    """Oracle for _is_subdomain_of using stdlib only.

    Checks if hostname is a subdomain of domain (including exact match).
    """
    hostname = hostname.rstrip(".")
    domain = domain.rstrip(".")
    return hostname == domain or hostname.endswith("." + domain)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_hostile_zones() -> list[str]:
    """Generate hostile zone names for AXFR query building."""
    zones = []

    # Empty/whitespace
    zones.extend(["", "   ", "\t\n", "."])

    # Valid zones
    zones.extend([
        "example.com",
        "sub.example.com",
        "a.b.c.d.example.com",
        "localhost",
        "example.co.uk",
        "xn--bcher-kva.ch",
    ])

    # Edge cases with trailing dots
    zones.extend([
        "example.com.",
        "sub.example.com.",
        ".example.com",
        "..example.com",
    ])

    # Hostile labels
    zones.extend([
        "a" * 63 + ".com",  # max label length
        "a" * 64 + ".com",  # over max label length
        "example.com" + "a" * 200,  # very long
        "exa\x00mple.com",  # null byte
        "exa\x01mple.com",  # control char
        "exa mple.com",  # space in label
        "exa\tmple.com",  # tab in label
        "exa\nmple.com",  # newline in label
    ])

    # Multiple dots
    zones.extend([
        "example..com",
        "example...com",
        "....",
        "...",
        "..",
    ])

    # Unicode
    zones.extend([
        "exämple.com",
        "例子.测试",
        "ドメイン.テスト",
    ])

    # Random generated zones
    rng = random.Random(20261128)
    tlds = ["com", "net", "org", "io", "co.uk", "gov", "edu"]
    labels = ["www", "mail", "api", "admin", "dev", "staging", "test", "blog", "shop", "cdn"]
    for _ in range(1000):
        depth = rng.randint(1, 5)
        zone_labels = [rng.choice(labels) for _ in range(depth)]
        zone = ".".join(zone_labels) + "." + rng.choice(tlds)
        zones.append(zone)

    return zones


def generate_hostile_dns_names() -> list[tuple[bytes, int]]:
    """Generate hostile DNS wire-format name data for parsing."""
    test_cases = []

    # Valid names
    test_cases.append((b"\x03www\x07example\x03com\x00", 0))
    test_cases.append((b"\x07example\x03com\x00", 0))
    test_cases.append((b"\x00", 0))
    test_cases.append((b"\x01a\x01b\x01c\x00", 0))

    # Compression pointers
    # Pointer to offset 0
    test_cases.append((b"\xc0\x00", 0))
    # Pointer to offset 12 (common in responses)
    test_cases.append((b"\x03www\xc0\x0c", 0))
    # Multiple compression pointers
    test_cases.append((b"\x03www\x07example\xc0\x0c", 0))

    # Invalid compression (pointer to beyond data)
    test_cases.append((b"\xc0\xff", 0))
    test_cases.append((b"\x03www\xc0\xff", 0))

    # Self-referential compression (infinite loop prevention)
    test_cases.append((b"\x03www\xc0\x03", 0))

    # Invalid label length (high bits set but not compression)
    test_cases.append((b"\x80\x00", 0))  # Not valid compression, not valid label
    test_cases.append((b"\x40\x00", 0))  # Not valid compression, not valid label

    # Label length exceeds remaining data
    test_cases.append((b"\x10" + b"a" * 5, 0))  # Claims 16 bytes, only 5 available
    test_cases.append((b"\x03www\x10" + b"a" * 5, 0))

    # Empty labels in middle (root label not at end)
    test_cases.append((b"\x03www\x00\x07example\x03com\x00", 0))

    # Very long labels
    test_cases.append((bytes([63]) + b"a" * 63 + b"\x03com\x00", 0))
    test_cases.append((bytes([64]) + b"a" * 64 + b"\x03com\x00", 0))  # Over max

    # Non-ASCII bytes in labels
    test_cases.append((b"\x03www\x07ex\xff\xfeample\x03com\x00", 0))

    # Random generated wire format
    rng = random.Random(20261128 + 1)
    for _ in range(500):
        num_labels = rng.randint(1, 4)
        labels = []
        for _ in range(num_labels):
            label_len = rng.randint(1, 10)
            label = "".join(chr(rng.randint(97, 122)) for _ in range(label_len))
            labels.append(label)
        wire = b"".join(bytes([len(l)]) + l.encode() for l in labels) + b"\x00"
        test_cases.append((wire, 0))

        # With compression pointer at various offsets
        if len(wire) > 2:
            ptr_offset = rng.randint(0, len(wire) - 2)
            compressed = wire[:ptr_offset] + struct.pack(">H", 0xC000 | ptr_offset)
            test_cases.append((compressed, 0))

    return test_cases


def generate_hostile_dns_responses() -> list[bytes]:
    """Generate hostile DNS response messages for parsing."""
    responses = []

    # Minimal valid response (header only)
    responses.append(struct.pack(">HHHHHH", 0x1234, 0x8000, 0, 0, 0, 0))

    # Valid response with answer
    # Header: ID=0x1234, QR=1, OPCODE=0, AA=0, TC=0, RD=1, RA=1, Z=0, RCODE=0
    # QDCOUNT=1, ANCOUNT=1, NSCOUNT=0, ARCOUNT=0
    # Question: www.example.com A IN
    # Answer: www.example.com A IN 300 4 192.0.2.1
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 0, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = (
        b"\x03www\x07example\x03com\x00"
        + struct.pack(">HHIH", 1, 1, 300, 4)
        + b"\xc0\x00\x02\x01"
    )
    responses.append(header + question + answer)

    # Response with compression in answer name
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 0, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = (
        b"\xc0\x0c"  # Pointer to question name
        + struct.pack(">HHIH", 1, 1, 300, 4)
        + b"\xc0\x00\x02\x01"
    )
    responses.append(header + question + answer)

    # Response with multiple answers
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 2, 0, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer1 = (
        b"\xc0\x0c"
        + struct.pack(">HHIH", 1, 1, 300, 4)
        + b"\xc0\x00\x02\x01"
    )
    answer2 = (
        b"\xc0\x0c"
        + struct.pack(">HHIH", 28, 1, 300, 16)  # AAAA
        + b"\x00" * 16
    )
    responses.append(header + question + answer1 + answer2)

    # Truncated response (TC=1)
    header = struct.pack(">HHHHHH", 0x1234, 0x8380, 1, 1, 0, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 300, 4) + b"\xc0\x00\x02\x01"
    responses.append(header + question + answer)

    # Error responses
    for rcode in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
        flags = 0x8000 | rcode  # QR=1, RCODE=rcode
        header = struct.pack(">HHHHHH", 0x1234, flags, 1, 0, 0, 0)
        question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
        responses.append(header + question)

    # Response with authority section
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 1, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 300, 4) + b"\xc0\x00\x02\x01"
    authority = (
        b"\x07example\x03com\x00"
        + struct.pack(">HHIH", 2, 1, 300, 12)  # NS
        + b"\x02ns\x07example\x03com\x00"
    )
    responses.append(header + question + answer + authority)

    # Response with additional section
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 1, 1)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 300, 4) + b"\xc0\x00\x02\x01"
    authority = b"\x07example\x03com\x00" + struct.pack(">HHIH", 2, 1, 300, 12) + b"\x02ns\x07example\x03com\x00"
    additional = b"\x02ns\x07example\x03com\x00" + struct.pack(">HHIH", 1, 1, 300, 4) + b"\xc0\x00\x02\x01"
    responses.append(header + question + answer + authority + additional)

    # Malformed: too short header
    responses.append(b"\x00" * 11)
    responses.append(b"\x00" * 6)
    responses.append(b"")

    # Malformed: question count but no question data
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 0, 0, 0)
    responses.append(header)

    # Malformed: answer count but no answer data
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 0, 1, 0, 0)
    responses.append(header)

    # Malformed: label length exceeds data
    header = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 0, 0)
    question = b"\x03www\x07example\x03com\x00" + struct.pack(">HH", 1, 1)
    answer = b"\x10" + b"a" * 5 + struct.pack(">HHIH", 1, 1, 300, 4) + b"\xc0\x00\x02\x01"
    responses.append(header + question + answer)

    # Random generated responses
    rng = random.Random(20261128 + 2)
    for _ in range(1000):
        qid = rng.randint(0, 65535)
        flags = rng.randint(0, 65535)
        qdcount = rng.randint(0, 5)
        ancount = rng.randint(0, 5)
        nscount = rng.randint(0, 5)
        arcount = rng.randint(0, 5)

        header = struct.pack(">HHHHHH", qid, flags, qdcount, ancount, nscount, arcount)

        # Build questions
        questions = b""
        for _ in range(qdcount):
            num_labels = rng.randint(1, 3)
            labels = []
            for _ in range(num_labels):
                label_len = rng.randint(1, 8)
                label = "".join(chr(rng.randint(97, 122)) for _ in range(label_len))
                labels.append(label)
            qname = b"".join(bytes([len(l)]) + l.encode() for l in labels) + b"\x00"
            qtype = rng.choice([1, 2, 5, 12, 15, 16, 28, 255])
            qclass = rng.choice([1, 255])
            questions += qname + struct.pack(">HH", qtype, qclass)

        # Build answers (simplified - just headers, no rdata)
        answers = b""
        for _ in range(ancount):
            num_labels = rng.randint(1, 3)
            labels = []
            for _ in range(num_labels):
                label_len = rng.randint(1, 8)
                label = "".join(chr(rng.randint(97, 122)) for _ in range(label_len))
                labels.append(label)
            aname = b"".join(bytes([len(l)]) + l.encode() for l in labels) + b"\x00"
            atype = rng.choice([1, 2, 5, 12, 15, 16, 28, 255])
            aclass = rng.choice([1, 255])
            ttl = rng.randint(0, 86400)
            rdlength = rng.randint(0, 20)
            rdata = bytes(rng.randint(0, 255) for _ in range(rdlength))
            answers += aname + struct.pack(">HHIH", atype, aclass, ttl, rdlength) + rdata

        responses.append(header + questions + answers)

    return responses


def generate_hostile_axfr_records() -> list[list[object]]:
    """Generate hostile AXFR record lists for NS extraction."""
    test_cases: list[list[object]] = []

    # Empty
    test_cases.append([])

    # Valid NS records
    test_cases.append([
        "example.com. 3600 IN NS ns1.example.com.",
        "example.com. 3600 IN NS ns2.example.com.",
    ])

    # NS records with various formats
    test_cases.append([
        "example.com. 3600 IN NS ns1.example.com.",
        "example.com. 3600 IN NS ns2.example.com",
        "sub.example.com. 3600 IN NS ns1.sub.example.com.",
    ])

    # Mixed record types
    test_cases.append([
        "example.com. 3600 IN A 192.0.2.1",
        "example.com. 3600 IN NS ns1.example.com.",
        "example.com. 3600 IN MX 10 mail.example.com.",
        "example.com. 3600 IN NS ns2.example.com.",
    ])

    # Malformed records
    test_cases.append([
        "not enough parts",
        "example.com. 3600 IN NS",
        "example.com. 3600 NS ns1.example.com.",  # missing IN
        "example.com. IN NS ns1.example.com.",  # missing TTL
    ])

    # Non-string entries
    test_cases.append([
        "example.com. 3600 IN NS ns1.example.com.",
        123,
        None,
        {"key": "value"},
        ["list"],
    ])

    # NS records with trailing dots variations
    test_cases.append([
        "example.com. 3600 IN NS ns1.example.com.",
        "example.com. 3600 IN NS ns2.example.com..",
        "example.com. 3600 IN NS .",
        "example.com. 3600 IN NS ",
    ])

    # Very long records
    long_ns = "ns" + "a" * 200 + ".example.com."
    test_cases.append([f"example.com. 3600 IN NS {long_ns}"])

    # Random generated
    rng = random.Random(20261128 + 3)
    for _ in range(500):
        records: list[object] = []
        num_records = rng.randint(0, 10)
        for _ in range(num_records):
            rectype = rng.choice(["A", "AAAA", "NS", "MX", "TXT", "CNAME", "SOA", "INVALID"])
            name = f"{rng.choice(['', 'www.', 'mail.', 'ns1.', 'ns2.'])}example.com."
            ttl = rng.randint(0, 86400)
            if rectype == "NS":
                target = f"ns{rng.randint(1,5)}.example.com."
                records.append(f"{name} {ttl} IN NS {target}")
            elif rectype == "A":
                ip = f"{rng.randint(1,255)}.{rng.randint(0,255)}.{rng.randint(0,255)}.{rng.randint(1,254)}"
                records.append(f"{name} {ttl} IN A {ip}")
            elif rectype == "MX":
                pref = rng.randint(1, 100)
                target = "mail.example.com."
                records.append(f"{name} {ttl} IN MX {pref} {target}")
            else:
                records.append(f"{name} {ttl} IN {rectype} somedata")
        test_cases.append(records)

    return test_cases


def generate_hostile_subdomain_pairs() -> list[tuple[str, str]]:
    """Generate hostile hostname/domain pairs for subdomain checking."""
    pairs = []

    # Exact matches
    pairs.extend([
        ("example.com", "example.com"),
        ("sub.example.com", "sub.example.com"),
        ("", ""),
        ("a", "a"),
    ])

    # True subdomains
    pairs.extend([
        ("www.example.com", "example.com"),
        ("mail.example.com", "example.com"),
        ("a.b.c.example.com", "example.com"),
        ("sub.example.com", "example.com"),
        ("deep.sub.example.com", "sub.example.com"),
        ("xn--bcher-kva.ch", "xn--bcher-kva.ch"),
        ("www.xn--bcher-kva.ch", "xn--bcher-kva.ch"),
    ])

    # False subdomains (similar but not subdomains)
    pairs.extend([
        ("example.com", "com"),
        ("example.com", "ample.com"),
        ("sub.example.com", "example.org"),
        ("example.com", "sub.example.com"),  # parent is not subdomain of child
        ("a.example.com", "b.example.com"),
        ("example.com.", "example.com"),  # trailing dot handling
        ("example.com", "example.com."),
    ])

    # Edge cases with trailing dots
    pairs.extend([
        ("example.com.", "example.com"),
        ("www.example.com.", "example.com"),
        ("www.example.com.", "example.com."),
        (".", "example.com"),
        ("example.com", "."),
        (".", "."),
    ])

    # Empty/whitespace
    pairs.extend([
        ("", "example.com"),
        ("example.com", ""),
        (" ", "example.com"),
        ("example.com", " "),
    ])

    # Hostile characters
    pairs.extend([
        ("exa\x00mple.com", "example.com"),
        ("example.com", "exa\x00mple.com"),
        ("exa mple.com", "example.com"),
        ("example.com", "exa mple.com"),
    ])

    # Very long
    long_host = "a" * 100 + ".example.com"
    long_domain = "example." + "b" * 100 + ".com"
    pairs.extend([
        (long_host, "example.com"),
        (long_host, long_domain),
    ])

    # Case variations
    pairs.extend([
        ("WWW.EXAMPLE.COM", "example.com"),
        ("www.example.com", "EXAMPLE.COM"),
        ("WwW.ExAmPlE.CoM", "ExAmPlE.CoM"),
    ])

    # Random generated
    rng = random.Random(20261128 + 4)
    base_domains = ["example.com", "test.org", "sub.domain.net", "xn--bcher-kva.ch", "a.b.c.d"]
    labels = ["www", "mail", "api", "admin", "dev", "staging", "test", "blog", "shop", "cdn", "ftp", "smtp"]
    for _ in range(1000):
        domain = rng.choice(base_domains)
        depth = rng.randint(0, 4)
        if depth == 0:
            hostname = domain
        else:
            hostname_labels = [rng.choice(labels) for _ in range(depth)]
            hostname = ".".join(hostname_labels) + "." + domain
        pairs.append((hostname, domain))

        # Also test non-subdomain pairs
        other_domain = rng.choice([d for d in base_domains if d != domain])
        pairs.append((hostname, other_domain))

    return pairs


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_build_axfr_query() -> list[tuple[str, str, str]]:
    """Verify build_axfr_query against oracle.

    Returns list of mismatches: (zone, our_result_hex, oracle_result_hex)
    """
    mismatches = []
    zones = generate_hostile_zones()

    for zone in zones:
        try:
            our_result = build_axfr_query(zone)
        except Exception as e:  # noqa: BLE001
            mismatches.append((zone, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_build_axfr_query(zone)

        if our_result != oracle_result:
            mismatches.append((zone, our_result.hex(), oracle_result.hex()))

    return mismatches


def verify_parse_dns_name() -> list[tuple[str, str, str]]:
    """Verify _parse_dns_name against oracle.

    Returns list of mismatches: (input_hex, our_result, oracle_result)
    where result is "name|offset" or "EXCEPTION:..."
    """
    mismatches = []
    test_cases = generate_hostile_dns_names()

    for data, offset in test_cases:
        data_hex = data.hex()
        try:
            our_name, our_offset = _parse_dns_name(data, offset)
            our_result = f"{our_name}|{our_offset}"
        except Exception as e:  # noqa: BLE001
            our_result = f"EXCEPTION: {type(e).__name__}: {e}"

        try:
            oracle_name, oracle_offset = oracle_parse_dns_name(data, offset)
            oracle_result = f"{oracle_name}|{oracle_offset}"
        except Exception as e:  # noqa: BLE001
            oracle_result = f"EXCEPTION: {type(e).__name__}: {e}"

        if our_result != oracle_result:
            mismatches.append((data_hex, our_result, oracle_result))

    return mismatches


def verify_parse_dns_response() -> list[tuple[str, str, str]]:
    """Verify parse_dns_response against oracle.

    Returns list of mismatches: (input_hex, our_result_str, oracle_result_str)
    """
    mismatches = []
    responses = generate_hostile_dns_responses()

    for data in responses:
        data_hex = data.hex()
        try:
            our_parsed = parse_dns_response(data)
            # Convert to comparable format
            our_result = (
                our_parsed.get("valid"),
                our_parsed.get("query_id"),
                our_parsed.get("response_code"),
                our_parsed.get("response_code_name"),
                our_parsed.get("question_count"),
                our_parsed.get("answer_count"),
                our_parsed.get("authority_count"),
                our_parsed.get("additional_count"),
                tuple((a.get("name"), a.get("type")) for a in our_parsed.get("answers", [])),
)
            our_result_str = str(our_result)
        except Exception as e:  # noqa: BLE001
            our_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        try:
            oracle_parsed = oracle_parse_dns_response(data)
            oracle_result = (
                oracle_parsed.get("valid"),
                oracle_parsed.get("query_id"),
                oracle_parsed.get("response_code"),
                oracle_parsed.get("response_code_name"),
                oracle_parsed.get("question_count"),
                oracle_parsed.get("answer_count"),
                oracle_parsed.get("authority_count"),
                oracle_parsed.get("additional_count"),
                tuple((a.get("name"), a.get("type")) for a in oracle_parsed.get("answers", [])),
)
            oracle_result_str = str(oracle_result)
        except Exception as e:  # noqa: BLE001
            oracle_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        if our_result_str != oracle_result_str:
            mismatches.append((data_hex, our_result_str, oracle_result_str))

    return mismatches


def verify_extract_ns_records() -> list[tuple[str, str, str]]:
    """Verify _extract_ns_records against oracle.

    Returns list of mismatches: (records_repr, our_result, oracle_result)
    """
    mismatches = []
    test_cases = generate_hostile_axfr_records()

    for records in test_cases:
        records_repr = repr(records)
        try:
            our_result = _extract_ns_records(records)
            our_result_str = str(sorted(our_result))
        except Exception as e:  # noqa: BLE001
            our_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        try:
            oracle_result = oracle_extract_ns_records(records)
            oracle_result_str = str(sorted(oracle_result))
        except Exception as e:  # noqa: BLE001
            oracle_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        if our_result_str != oracle_result_str:
            mismatches.append((records_repr, our_result_str, oracle_result_str))

    return mismatches


def verify_is_subdomain_of() -> list[tuple[str, str, str]]:
    """Verify _is_subdomain_of against oracle.

    Returns list of mismatches: (hostname|domain, our_result, oracle_result)
    """
    mismatches = []
    pairs = generate_hostile_subdomain_pairs()

    for hostname, domain in pairs:
        pair_repr = f"{hostname}|{domain}"
        try:
            our_result = _is_subdomain_of(hostname, domain)
            our_result_str = str(our_result)
        except Exception as e:  # noqa: BLE001
            our_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        try:
            oracle_result = oracle_is_subdomain_of(hostname, domain)
            oracle_result_str = str(oracle_result)
        except Exception as e:  # noqa: BLE001
            oracle_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        if our_result_str != oracle_result_str:
            mismatches.append((pair_repr, our_result_str, oracle_result_str))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches = []

    print("Verifying build_axfr_query...", file=sys.stderr)
    mismatches = verify_build_axfr_query()
    if mismatches:
        all_mismatches.extend([("build_axfr_query",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _parse_dns_name...", file=sys.stderr)
    mismatches = verify_parse_dns_name()
    if mismatches:
        all_mismatches.extend([("_parse_dns_name",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying parse_dns_response...", file=sys.stderr)
    mismatches = verify_parse_dns_response()
    if mismatches:
        all_mismatches.extend([("parse_dns_response",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _extract_ns_records...", file=sys.stderr)
    mismatches = verify_extract_ns_records()
    if mismatches:
        all_mismatches.extend([("_extract_ns_records",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _is_subdomain_of...", file=sys.stderr)
    mismatches = verify_is_subdomain_of()
    if mismatches:
        all_mismatches.extend([("_is_subdomain_of",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())