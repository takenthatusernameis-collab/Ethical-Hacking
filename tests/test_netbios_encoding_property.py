"""Property tests for NetBIOS name encoding/decoding and response parsing.

These tests use independent oracles (RFC 1001/1002 spec implementations) that never
call the ethscan helpers under test. They cover:
- _encode_name_chars / _decode_name_chars round-trips
- _encode_qname structure
- _parse_dns_name round-trips (incl. compression)
- _parse_name_flags bitwise correctness
- _parse_nbtstat_rdata structure
- _parse_nbns_response full message parsing
"""

from __future__ import annotations

from typing import Any

import random
import struct
import string

import pytest

from ethscan.netbios import (
    DEFAULT_NAME,
    DEFAULT_SUFFIX,
    RR_CLASS_IN,
    RR_TYPE_NBSTAT,
    _decode_name_chars,
    _encode_name_chars,
    _encode_qname,
    _parse_dns_name,
    _parse_name_flags,
    _parse_nbns_response,
    _parse_nbtstat_rdata,
    _build_nbns_query,
)


# ---------------------------------------------------------------------------
# Independent spec oracles (RFC 1001/1002)
# ---------------------------------------------------------------------------


def oracle_encode_name_chars(name: str, suffix: int) -> bytes:
    """Reference implementation of RFC 1001 section 14.1 first-level encoding."""
    # Uppercase, ASCII-encode with replace, space-pad to 15, truncate to 15
    padded = name.upper().encode("ascii", "replace").ljust(15, b" ")[:15]
    raw = padded + bytes([suffix & 0xFF])
    chars = bytearray()
    for byte in raw:
        chars.append((byte >> 4) + 0x41)
        chars.append((byte & 0x0F) + 0x41)
    return bytes(chars)


def oracle_decode_name_chars(chars: bytes) -> tuple[str, int]:
    """Reference implementation of first-level decoding."""
    if len(chars) % 2 != 0:
        raise ValueError("first-level name must have an even length")
    if len(chars) < 32:
        raise ValueError(
            f"first-level name must have at least 32 chars, got {len(chars)}"
        )
    raw = bytearray()
    for i in range(0, len(chars), 2):
        high = chars[i] - 0x41
        low = chars[i + 1] - 0x41
        if not (0 <= high <= 0x0F) or not (0 <= low <= 0x0F):
            raise ValueError("invalid first-level encoded name character")
        raw.append((high << 4) | low)
    name = raw[:15].rstrip(b" ").rstrip(b"\x00").decode("ascii", "replace")
    suffix = raw[15]
    return name, suffix


def oracle_encode_qname(name: str, suffix: int = DEFAULT_SUFFIX) -> bytes:
    """Reference implementation of DNS-style question name encoding."""
    chars = oracle_encode_name_chars(name, suffix)
    return bytes([len(chars)]) + chars + b"\x00"


# NetBIOS name flag constants (from ethscan/netbios.py)
NAME_FLAGS_GROUP = 0x8000  # bit 15
NAME_FLAGS_ONT = 0x6000    # bits 14-13
NAME_FLAGS_DRG = 0x1000    # bit 12
NAME_FLAGS_CNF = 0x0800    # bit 11
NAME_FLAGS_ACT = 0x0400    # bit 10
NAME_FLAGS_PRM = 0x0200    # bit 9

_OWNER_NODE_TYPES = {
    0: "B-node",
    1: "P-node",
    2: "M-node",
    3: "reserved",
}


def oracle_parse_name_flags(flags: int) -> dict[str, object]:
    """Reference implementation of flag decoding."""
    return {
        "group": bool(flags & NAME_FLAGS_GROUP),
        "unique": not bool(flags & NAME_FLAGS_GROUP),
        "owner_node_type": _OWNER_NODE_TYPES.get(
            (flags & NAME_FLAGS_ONT) >> 13, "reserved"
        ),
        "permanent": bool(flags & NAME_FLAGS_PRM),
        "transient": not bool(flags & NAME_FLAGS_PRM),
        "active": bool(flags & NAME_FLAGS_ACT),
        "conflict": bool(flags & NAME_FLAGS_CNF),
        "deregister": bool(flags & NAME_FLAGS_DRG),
        "raw": flags,
    }


# ---------------------------------------------------------------------------
# Helpers for generating test data
# ---------------------------------------------------------------------------


def random_name(rng: random.Random, max_len: int = 15) -> str:
    """Generate a random NetBIOS name (ASCII, up to 15 chars)."""
    length = rng.randint(0, max_len)
    # Use printable ASCII that survives uppercasing
    chars = rng.choices(string.ascii_letters + string.digits + " -_", k=length)
    return "".join(chars)


def random_valid_first_level(rng: random.Random) -> bytes:
    """Generate a valid 32-char first-level encoded string."""
    # Generate 16 random bytes, encode them
    raw = bytes(rng.randint(0, 255) for _ in range(16))
    chars = bytearray()
    for byte in raw:
        chars.append((byte >> 4) + 0x41)
        chars.append((byte & 0x0F) + 0x41)
    return bytes(chars)


# ---------------------------------------------------------------------------
# Property tests: _encode_name_chars / _decode_name_chars round-trips
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(50))
def test_encode_decode_round_trip_random(seed: int) -> None:
    rng = random.Random(seed)
    name = random_name(rng)
    suffix = rng.randint(0, 255)

    encoded = _encode_name_chars(name, suffix)
    decoded_name, decoded_suffix = _decode_name_chars(encoded)

    # The decoded name should match the uppercased, space-stripped original
    expected_name = name.upper().rstrip()
    assert decoded_name == expected_name
    assert decoded_suffix == (suffix & 0xFF)


@pytest.mark.parametrize("seed", range(20))
def test_encode_decode_round_trip_vs_oracle(seed: int) -> None:
    rng = random.Random(seed + 1000)
    name = random_name(rng)
    suffix = rng.randint(0, 255)

    encoded = _encode_name_chars(name, suffix)
    oracle_encoded = oracle_encode_name_chars(name, suffix)
    assert encoded == oracle_encoded

    decoded_name, decoded_suffix = _decode_name_chars(encoded)
    oracle_name, oracle_suffix = oracle_decode_name_chars(encoded)
    assert (decoded_name, decoded_suffix) == (oracle_name, oracle_suffix)


def test_encode_known_vectors() -> None:
    """Test against known RFC 1001 examples."""
    # "SERVER" + suffix 0x20 -> file server
    encoded = _encode_name_chars("SERVER", 0x20)
    # Should be 32 chars, all A-P
    assert len(encoded) == 32
    assert all(0x41 <= b <= 0x50 for b in encoded)

    name, suffix = _decode_name_chars(encoded)
    assert name == "SERVER"
    assert suffix == 0x20

    # Empty name (all spaces) + suffix 0
    encoded = _encode_name_chars("", 0)
    name, suffix = _decode_name_chars(encoded)
    assert name == ""
    assert suffix == 0

    # 15-char name (max)
    encoded = _encode_name_chars("A" * 15, 0xFF)
    name, suffix = _decode_name_chars(encoded)
    assert name == "A" * 15
    assert suffix == 0xFF


def test_encode_overlong_name_truncated() -> None:
    """Names longer than 15 chars are truncated."""
    encoded = _encode_name_chars("A" * 20, 0)
    name, _ = _decode_name_chars(encoded)
    assert name == "A" * 15


def test_encode_non_ascii_replaced() -> None:
    """Non-ASCII characters are replaced (per encode('ascii', 'replace'))."""
    encoded = _encode_name_chars("héllo", 0)
    name, _ = _decode_name_chars(encoded)
    # Non-ASCII becomes '?' which uppercases to '?'
    assert name == "H?LLO"


def test_decode_errors() -> None:
    """_decode_name_chars raises ValueError on malformed input."""
    with pytest.raises(ValueError, match="even length"):
        _decode_name_chars(b"ABC")  # odd length

    with pytest.raises(ValueError, match="at least 32 chars"):
        _decode_name_chars(b"AB" * 10)  # only 20 chars

    # Invalid character (outside A-P)
    bad = b"A" * 31 + b"Z"  # 'Z' = 0x5A, outside A-P (0x41-0x50)
    with pytest.raises(ValueError, match="invalid first-level"):
        _decode_name_chars(bad)


# ---------------------------------------------------------------------------
# Property tests: _encode_qname
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(30))
def test_encode_qname_structure(seed: int) -> None:
    rng = random.Random(seed + 2000)
    name = random_name(rng)
    suffix = rng.randint(0, 255)

    qname = _encode_qname(name, suffix)
    oracle_qname = oracle_encode_qname(name, suffix)
    assert qname == oracle_qname

    # Structure: length byte (32) + 32 encoded chars + null terminator
    assert len(qname) == 34
    assert qname[0] == 32
    assert qname[33] == 0
    assert all(0x41 <= b <= 0x50 for b in qname[1:33])


def test_encode_qname_default_suffix() -> None:
    qname = _encode_qname("TEST")
    assert len(qname) == 34
    # Default suffix is 0x00
    name, suffix = _decode_name_chars(qname[1:33])
    assert name == "TEST"
    assert suffix == 0x00


# ---------------------------------------------------------------------------
# Property tests: _parse_dns_name
# ---------------------------------------------------------------------------


def build_dns_name(labels: list[bytes]) -> bytes:
    """Build an uncompressed DNS name from labels."""
    out = bytearray()
    for label in labels:
        out.append(len(label))
        out.extend(label)
    out.append(0)
    return bytes(out)


@pytest.mark.parametrize("seed", range(30))
def test_parse_dns_name_single_netbios_label(seed: int) -> None:
    """Test parsing a single 32-char NetBIOS first-level label."""
    rng = random.Random(seed + 3000)
    # Generate a valid 32-char first-level name
    label = random_valid_first_level(rng)

    wire = build_dns_name([label])
    parsed, next_offset = _parse_dns_name(wire, 0)

    expected_name, _ = oracle_decode_name_chars(label)
    assert parsed == expected_name
    assert next_offset == len(wire)


@pytest.mark.parametrize("seed", range(30))
def test_parse_dns_name_multi_label_latin1(seed: int) -> None:
    """Test parsing multiple short labels (not a NetBIOS name)."""
    rng = random.Random(seed + 4000)
    num_labels = rng.randint(2, 5)
    labels = []
    for _ in range(num_labels):
        length = rng.randint(1, 10)
        # Use characters outside A-P to ensure it's not a valid NetBIOS name
        label = bytes(rng.randint(0x51, 0x7A) for _ in range(length))  # Q-z
        labels.append(label)

    wire = build_dns_name(labels)
    parsed, next_offset = _parse_dns_name(wire, 0)

    # Should concatenate all labels and decode as latin-1
    expected = b"".join(labels).decode("latin-1", "replace")
    assert parsed == expected
    assert next_offset == len(wire)


def test_parse_dns_name_compression_pointer() -> None:
    """Test DNS compression pointer handling."""
    # Build a message with a name at offset 12, then a pointer to it
    name = _encode_qname("TEST")
    msg = bytearray(b"\x00" * 12)  # header
    msg.extend(name)  # name at offset 12
    # Pointer to offset 12: 0xC0 0x0C
    msg.extend(b"\xC0\x0C")

    parsed, next_offset = _parse_dns_name(bytes(msg), 12 + len(name))
    assert parsed == "TEST"
    assert next_offset == 12 + len(name) + 2


def test_parse_dns_name_compression_errors() -> None:
    """Test error handling for malformed compression pointers."""
    # Truncated pointer
    with pytest.raises(ValueError, match="truncated DNS compression pointer"):
        _parse_dns_name(b"\xC0", 0)

    # Too many jumps (loop detection)
    # Create a loop: pointer at 20 -> pointer at 20
    data = bytearray(b"\x00" * 20)
    data.extend(b"\xC0\x14")  # pointer to offset 20
    data.extend(b"\xC0\x14")  # pointer to offset 20
    with pytest.raises(ValueError, match="too many DNS compression pointers"):
        _parse_dns_name(bytes(data), 20)


# ---------------------------------------------------------------------------
# Property tests: _parse_name_flags
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(100))
def test_parse_name_flags_bitwise_correctness(seed: int) -> None:
    rng = random.Random(seed + 4000)
    flags = rng.randint(0, 0xFFFF)

    result = _parse_name_flags(flags)
    oracle = oracle_parse_name_flags(flags)

    assert result == oracle


def test_parse_name_flags_all_combinations() -> None:
    """Test all 64 combinations of the 6 flag bits we care about."""
    for group in (0, 1):
        for ont in range(4):
            for prm in (0, 1):
                for act in (0, 1):
                    for cnf in (0, 1):
                        for drg in (0, 1):
                            flags = (
                                (group << 15)
                                | (ont << 13)
                                | (drg << 12)
                                | (cnf << 11)
                                | (act << 10)
                                | (prm << 9)
                            )
                            result = _parse_name_flags(flags)
                            oracle = oracle_parse_name_flags(flags)
                            assert result == oracle, f"flags={flags:#06x}"


# ---------------------------------------------------------------------------
# Property tests: _parse_nbtstat_rdata
# ---------------------------------------------------------------------------


def build_nbtstat_rdata(
    entries: list[tuple[str, int, int]], mac: bytes | None = None
) -> bytes:
    """Build NBSTAT RDATA from (name, suffix, flags) entries."""
    out = bytearray([len(entries)])
    for name, suffix, flags in entries:
        raw_name = name.upper().encode("ascii", "replace").ljust(15, b" ")[:15]
        out.extend(raw_name)
        out.append(suffix & 0xFF)
        out.extend(struct.pack("!H", flags))
    if mac:
        out.extend(mac)
    return bytes(out)


@pytest.mark.parametrize("seed", range(30))
def test_parse_nbtstat_rdata_structure(seed: int) -> None:
    rng = random.Random(seed + 5000)
    num_entries = rng.randint(0, 10)
    entries = []
    for _ in range(num_entries):
        name = random_name(rng)
        suffix = rng.randint(0, 255)
        flags = rng.randint(0, 0xFFFF)
        entries.append((name, suffix, flags))

    mac = bytes(rng.randint(0, 255) for _ in range(6))
    rdata = build_nbtstat_rdata(entries, mac)

    result = _parse_nbtstat_rdata(rdata)

    assert result["num_names"] == num_entries
    assert len(result["names"]) == num_entries

    for i, (name, suffix, flags) in enumerate(entries):
        parsed = result["names"][i]
        expected_name = (
            name.upper()
            .encode("ascii", "replace")
            .rstrip(b" ")
            .rstrip(b"\x00")
            .decode("ascii", "replace")
        )
        assert parsed["name"] == expected_name
        assert parsed["suffix"] == suffix
        assert parsed["suffix_hex"] == f"0x{suffix:02x}"
        assert parsed["flags"] == oracle_parse_name_flags(flags)

    assert result["mac"] == ":".join(f"{b:02x}" for b in mac)


def test_parse_nbtstat_rdata_errors() -> None:
    """Test error handling for malformed RDATA."""
    with pytest.raises(ValueError, match="empty NBSTAT RDATA"):
        _parse_nbtstat_rdata(b"")

    # Truncated: claims 1 entry but no data
    with pytest.raises(ValueError, match="truncated NBNS name entry"):
        _parse_nbtstat_rdata(b"\x01")


# ---------------------------------------------------------------------------
# Property tests: _parse_nbns_response
# ---------------------------------------------------------------------------


def build_nbns_response(
    transaction_id: int = 0x1234,
    is_response: bool = True,
    rcode: int = 0,
    qdname: bytes | None = None,
    answers: list[dict[str, Any]] | None = None,
) -> bytes:
    """Build a raw NBNS response packet."""
    if qdname is None:
        qdname = _encode_qname(DEFAULT_NAME, DEFAULT_SUFFIX)

    if answers is None:
        rdata = build_nbtstat_rdata(
            [("TEST", 0x00, 0x0400)], mac=b"\xaa\xbb\xcc\xdd\xee\xff"
        )
        answers = [
            {
                "name_ptr": b"\xC0\x0C",  # pointer to question name
                "type": RR_TYPE_NBSTAT,
                "class": RR_CLASS_IN,
                "ttl": 0,
                "rdata": rdata,
            }
        ]

    resp_flag = 0x8000 if is_response else 0x0000
    flags = resp_flag | (rcode & 0x000F)
    header = struct.pack(
        "!HHHHHH", transaction_id, flags, 1 if qdname else 0, len(answers), 0, 0
    )

    question = qdname + struct.pack("!HH", RR_TYPE_NBSTAT, RR_CLASS_IN) if qdname else b""

    answer_bytes = bytearray()
    for ans in answers:
        answer_bytes.extend(ans["name_ptr"])
        answer_bytes.extend(struct.pack("!HHIH", ans["type"], ans["class"], ans["ttl"], len(ans["rdata"])))
        answer_bytes.extend(ans["rdata"])

    return header + question + answer_bytes


@pytest.mark.parametrize("seed", range(20))
def test_parse_nbns_response_basic(seed: int) -> None:
    rng = random.Random(seed + 6000)
    tid = rng.randint(0, 0xFFFF)
    rcode = rng.randint(0, 15)

    wire = build_nbns_response(transaction_id=tid, rcode=rcode)
    result = _parse_nbns_response(wire)

    assert result["transaction_id"] == tid
    assert result["flags"]["is_response"] is True
    assert result["flags"]["rcode"] == rcode
    assert result["question_count"] == 1
    assert result["answer_count"] == 1
    assert len(result["answers"]) == 1
    assert result["answers"][0]["type"] == RR_TYPE_NBSTAT
    assert result["answers"][0]["class"] == RR_CLASS_IN


@pytest.mark.parametrize("seed", range(10))
def test_parse_nbns_response_extracts_mac_and_names(seed: int) -> None:
    rng = random.Random(seed + 7000)
    mac_bytes = bytes(rng.randint(0, 255) for _ in range(6))
    entries = [
        ("HOST", 0x00, 0x0400),
        ("HOST", 0x20, 0x0400),
        ("WORKGROUP", 0x00, 0x8600),
    ]
    rdata = build_nbtstat_rdata(entries, mac_bytes)

    wire = build_nbns_response(answers=[{
        "name_ptr": b"\xC0\x0C",
        "type": RR_TYPE_NBSTAT,
        "class": RR_CLASS_IN,
        "ttl": 0,
        "rdata": rdata,
    }])

    result = _parse_nbns_response(wire)

    assert result["mac"] == ":".join(f"{b:02x}" for b in mac_bytes)
    assert len(result["names"]) == 3
    assert result["names"][0]["name"] == "HOST"
    assert result["names"][0]["suffix"] == 0x00
    assert result["names"][1]["name"] == "HOST"
    assert result["names"][1]["suffix"] == 0x20
    assert result["names"][2]["name"] == "WORKGROUP"
    assert result["names"][2]["suffix"] == 0x00


def test_parse_nbns_response_errors() -> None:
    """Test error handling for malformed responses."""
    # Too short
    with pytest.raises(ValueError, match="truncated NBNS header"):
        _parse_nbns_response(b"short")

    # Truncated question
    wire = build_nbns_response(qdname=b"\x20" + b"A" * 32)  # length 32 but only 32 bytes
    wire = wire[:-1]  # truncate
    with pytest.raises(ValueError):
        _parse_nbns_response(wire)

    # Wrong TDS type (not NBSTAT)
    wire = build_nbns_response(answers=[{
        "name_ptr": b"\xC0\x0C",
        "type": 0x9999,  # unknown type
        "class": RR_CLASS_IN,
        "ttl": 0,
        "rdata": b"",
    }])
    # Should still parse but type will be unknown
    result = _parse_nbns_response(wire)
    assert result["answers"][0]["type"] == 0x9999


# ---------------------------------------------------------------------------
# Hostile fuzz: never raise for any input
# ---------------------------------------------------------------------------


HOSTILE_BYTES = [
    b"",
    b"\x00",
    b"\xFF",
    b"A" * 1000,
    bytes(range(256)),
    b"\xC0" * 20,  # many compression pointers
    b"\x00" * 100 + b"\xC0\xFF",  # invalid pointer
]


@pytest.mark.parametrize("data", HOSTILE_BYTES)
def test_decode_name_chars_never_raises(data: bytes) -> None:
    """_decode_name_chars should only raise ValueError, never other exceptions."""
    try:
        _decode_name_chars(data)
    except ValueError:
        pass  # expected
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"Unexpected exception type: {type(e).__name__}: {e}")


@pytest.mark.parametrize("data", HOSTILE_BYTES)
def test_parse_dns_name_never_raises(data: bytes) -> None:
    """_parse_dns_name should only raise ValueError, never other exceptions."""
    try:
        _parse_dns_name(data, 0)
    except ValueError:
        pass  # expected
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"Unexpected exception type: {type(e).__name__}: {e}")


@pytest.mark.parametrize("data", HOSTILE_BYTES)
def test_parse_nbtstat_rdata_never_raises(data: bytes) -> None:
    """_parse_nbtstat_rdata should only raise ValueError, never other exceptions."""
    try:
        _parse_nbtstat_rdata(data)
    except ValueError:
        pass  # expected
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"Unexpected exception type: {type(e).__name__}: {e}")


@pytest.mark.parametrize("data", HOSTILE_BYTES)
def test_parse_nbns_response_never_raises(data: bytes) -> None:
    """_parse_nbns_response should only raise ValueError, never other exceptions."""
    try:
        _parse_nbns_response(data)
    except ValueError:
        pass  # expected
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"Unexpected exception type: {type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# Integration: _build_nbns_query round-trips through _parse_nbns_response
# ---------------------------------------------------------------------------


def test_build_query_parses_as_question() -> None:
    """A built query should be parseable (as a request, not response)."""
    query = _build_nbns_query("TEST", 0x20, 0x1234)
    # _parse_nbns_response expects a response; as a query it will have is_response=False
    # and qdcount=1. It won't have answers.
    result = _parse_nbns_response(query)
    assert result["transaction_id"] == 0x1234
    assert result["flags"]["is_response"] is False
    assert result["question_count"] == 1
    assert result["answer_count"] == 0
    assert result["answers"] == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])