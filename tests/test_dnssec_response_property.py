"""Property tests locking the ``dnssec`` response parsers.

``_parse_dnskey_response`` and ``_parse_ds_response`` decode untrusted
DNSSEC responses (DNSKEY / DS resource records) from a possibly hostile
resolver. The existing ``test_dnssec*`` tests only exercise a handful of
fixed examples, so a regression in the message framing (question/answer
counts, name decompression, rdlength slicing) or in field extraction would
still pass them.

These tests use an *independent* from-scratch wire encoder (no ``ethscan``
helper is called) and assert full round-trip equality against an oracle
that computes the expected result from the high-level message spec (it
never re-parses the produced bytes), plus known vectors, response-code and
truncation handling, a hostile-bytes fuzz, and an exhaustive truncation
sweep proving the parsers only ever return a dict with the documented key
set and never raise.
"""

from __future__ import annotations

import random
import struct
from typing import Any, Callable, cast

import pytest

from ethscan.dnssec import (
    ALGORITHM_NAMES,
    DIGEST_TYPE_NAMES,
    DNS_AVAILABLE,
    DNSKEY_QTYPE,
    DS_QTYPE,
    _parse_dnskey_response,
    _parse_ds_response,
)

_PROPERTY_SEED = 20261201

_DNSKEY_KEYS = {"success", "keys", "error"}
_DS_KEYS = {"success", "records", "error"}


# ---------------------------------------------------------------------------
# Independent from-scratch wire encoder (no ethscan helper used)
# ---------------------------------------------------------------------------


def _encode_name(name: str) -> bytes:
    """Encode a domain name as a sequence of uncompressed DNS labels."""
    if name in ("", "."):
        return b"\x00"
    out = bytearray()
    for label in name.rstrip(".").split("."):
        raw = label.encode("ascii")
        out.append(len(raw))
        out += raw
    out.append(0)
    return bytes(out)


def _dnskey_rdata(answer: dict[str, Any]) -> bytes:
    return (
        struct.pack(
            ">HBB",
            answer["flags"],
            answer["protocol"],
            answer["algorithm"],
        )
        + answer["key_data"]
    )


def _ds_rdata(answer: dict[str, Any]) -> bytes:
    return (
        struct.pack(
            ">HBB",
            answer["key_tag"],
            answer["algorithm"],
            answer["digest_type"],
        )
        + answer["digest"]
    )


def _build_message(spec: dict[str, Any], rdata_of: Callable[[dict[str, Any]], bytes]) -> bytes:
    header = struct.pack(
        ">HHHHHH",
        spec.get("qid", 0x1234),
        spec["flags"],
        len(spec["questions"]),
        len(spec["answers"]),
        0,
        0,
    )
    body = bytearray()
    for question in spec["questions"]:
        body += _encode_name(question)
        body += struct.pack(">HH", spec["qtype"], 1)
    for answer in spec["answers"]:
        if answer.get("compress"):
            body += b"\xc0\x0c"
        else:
            body += _encode_name(answer["name"])
        rdata = rdata_of(answer)
        body += struct.pack(
            ">HHIH",
            answer["type"],
            answer.get("class", 1),
            answer.get("ttl", 3600),
            len(rdata),
        )
        body += rdata
    return header + bytes(body)


def _build_dnskey_message(spec: dict[str, Any]) -> bytes:
    return _build_message(spec, _dnskey_rdata)


def _build_ds_message(spec: dict[str, Any]) -> bytes:
    return _build_message(spec, _ds_rdata)


# ---------------------------------------------------------------------------
# Independent oracle (computes expected result from the spec, not the bytes)
# ---------------------------------------------------------------------------


def _oracle_key_id(rdata: bytes) -> int:
    """Independent RFC 4034 Appendix B key tag (matches dns.dnssec.key_id)."""
    # Replicate dns.dnssec.key_id exactly so the oracle stays consistent with
    # the production key_tag computation (ethscan/dnssec.py uses dnspython):
    # RSAMD5 (algorithm 1) uses the last two key octets; otherwise fold the
    # big-endian 16-bit pairs of the whole RDATA (flags, protocol, algorithm,
    # key) with a single end-around carry.
    if rdata[3] == 1:  # RSAMD5: dnspython special case
        return (rdata[-3] << 8) + rdata[-2]
    total = 0
    for i in range(len(rdata) // 2):
        total += (rdata[2 * i] << 8) + rdata[2 * i + 1]
    if len(rdata) % 2 != 0:
        total += rdata[len(rdata) - 1] << 8
    total += (total >> 16) & 0xFFFF
    return total & 0xFFFF


def _oracle_dnskey_result(spec: dict[str, Any]) -> dict[str, Any]:
    keys = []
    for answer in spec["answers"]:
        if answer["type"] != DNSKEY_QTYPE:
            continue
        rdata = _dnskey_rdata(answer)
        keys.append(
            {
                "name": answer["name"],
                "flags": answer["flags"],
                "protocol": answer["protocol"],
                "algorithm": answer["algorithm"],
                "algorithm_name": ALGORITHM_NAMES.get(
                    answer["algorithm"], f"Unknown({answer['algorithm']})"
                ),
                "key_tag": None if not DNS_AVAILABLE else _oracle_key_id(rdata),
                "key_data": answer["key_data"].hex() if answer["key_data"] else "",
            }
        )
    return {"success": True, "keys": keys, "error": None}


def _oracle_ds_result(spec: dict[str, Any]) -> dict[str, Any]:
    records = []
    for answer in spec["answers"]:
        if answer["type"] != DS_QTYPE:
            continue
        records.append(
            {
                "name": answer["name"],
                "key_tag": answer["key_tag"],
                "algorithm": answer["algorithm"],
                "algorithm_name": ALGORITHM_NAMES.get(
                    answer["algorithm"], f"Unknown({answer['algorithm']})"
                ),
                "digest_type": answer["digest_type"],
                "digest_type_name": DIGEST_TYPE_NAMES.get(
                    answer["digest_type"], f"Unknown({answer['digest_type']})"
                ),
                "digest": answer["digest"].hex() if answer["digest"] else "",
            }
        )
    return {"success": True, "records": records, "error": None}


# ---------------------------------------------------------------------------
# Random well-formed spec generators
# ---------------------------------------------------------------------------

_KNOWN_ALGORITHMS = sorted(ALGORITHM_NAMES)
_KNOWN_DIGEST_TYPES = sorted(DIGEST_TYPE_NAMES)


def _random_name(rng: random.Random) -> str:
    labels = []
    for _ in range(rng.randint(1, 3)):
        length = rng.randint(1, 6)
        labels.append(
            "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(length))
        )
    return ".".join(labels)


def _random_dnskey_spec(rng: random.Random) -> dict[str, Any]:
    name = _random_name(rng)
    answers = []
    for _ in range(rng.randint(0, 4)):
        algorithm = rng.choice(_KNOWN_ALGORITHMS + [0, 99, 200])
        answers.append(
            {
                "name": name,
                "type": DNSKEY_QTYPE,
                "flags": rng.randint(0, 0xFFFF),
                "protocol": rng.randint(0, 255),
                "algorithm": algorithm,
                "key_data": bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 20))),
            }
        )
    return {
        "flags": rng.randint(0, 0x0FFF) << 4,
        "questions": [name],
        "answers": answers,
        "qtype": DNSKEY_QTYPE,
    }


def _random_ds_spec(rng: random.Random) -> dict[str, Any]:
    name = _random_name(rng)
    answers = []
    for _ in range(rng.randint(0, 4)):
        algorithm = rng.choice(_KNOWN_ALGORITHMS + [0, 99, 200])
        digest_type = rng.choice(_KNOWN_DIGEST_TYPES + [0, 99, 200])
        answers.append(
            {
                "name": name,
                "type": DS_QTYPE,
                "key_tag": rng.randint(0, 0xFFFF),
                "algorithm": algorithm,
                "digest_type": digest_type,
                "digest": bytes(
                    rng.randint(0, 255) for _ in range(rng.randint(0, 20))
                ),
            }
        )
    return {
        "flags": rng.randint(0, 0x0FFF) << 4,
        "questions": [name],
        "answers": answers,
        "qtype": DS_QTYPE,
    }


# ---------------------------------------------------------------------------
# Round-trip against the independent oracle
# ---------------------------------------------------------------------------


def test_dnskey_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        spec = _random_dnskey_spec(rng)
        data = _build_dnskey_message(spec)
        parsed = _parse_dnskey_response(data, "example.com")
        assert parsed == _oracle_dnskey_result(spec)


def test_ds_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        spec = _random_ds_spec(rng)
        data = _build_ds_message(spec)
        parsed = _parse_ds_response(data, "example.com")
        assert parsed == _oracle_ds_result(spec)


def test_dnskey_roundtrip_with_compression() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(500):
        spec = _random_dnskey_spec(rng)
        if not spec["answers"]:
            continue
        for answer in spec["answers"]:
            answer["compress"] = True
        data = _build_dnskey_message(spec)
        parsed = _parse_dnskey_response(data, "example.com")
        assert parsed == _oracle_dnskey_result(spec)


def test_ds_roundtrip_with_compression() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(500):
        spec = _random_ds_spec(rng)
        if not spec["answers"]:
            continue
        for answer in spec["answers"]:
            answer["compress"] = True
        data = _build_ds_message(spec)
        parsed = _parse_ds_response(data, "example.com")
        assert parsed == _oracle_ds_result(spec)


# ---------------------------------------------------------------------------
# Known vectors
# ---------------------------------------------------------------------------


def test_dnskey_known_vector() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DNSKEY_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DNSKEY_QTYPE,
                "flags": 0x0101,
                "protocol": 3,
                "algorithm": 8,
                "key_data": b"\xde\xad\xbe\xef",
            }
        ],
    }
    parsed = _parse_dnskey_response(_build_dnskey_message(spec), "example.com")
    assert parsed == _oracle_dnskey_result(spec)
    key = cast("list[dict[str, object]]", parsed["keys"])[0]
    assert key["name"] == "example.com"
    assert key["flags"] == 257
    assert key["protocol"] == 3
    assert key["algorithm"] == 8
    assert key["algorithm_name"] == "RSASHA256"
    assert key["key_data"] == "deadbeef"
    if DNS_AVAILABLE:
        assert key["key_tag"] == 41382
    else:
        assert key["key_tag"] is None


def test_ds_known_vector() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DS_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DS_QTYPE,
                "key_tag": 0x1234,
                "algorithm": 8,
                "digest_type": 2,
                "digest": b"\xaa\xbb\xcc",
            }
        ],
    }
    parsed = _parse_ds_response(_build_ds_message(spec), "example.com")
    assert parsed == _oracle_ds_result(spec)
    rec = cast("list[dict[str, object]]", parsed["records"])[0]
    assert rec["name"] == "example.com"
    assert rec["key_tag"] == 0x1234
    assert rec["algorithm_name"] == "RSASHA256"
    assert rec["digest_type_name"] == "SHA-256"
    assert rec["digest"] == "aabbcc"


def test_unknown_algorithm_and_digest_type_names() -> None:
    dnskey_spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DNSKEY_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DNSKEY_QTYPE,
                "flags": 1,
                "protocol": 3,
                "algorithm": 99,
                "key_data": b"\x01",
            }
        ],
    }
    key = cast(
        "list[dict[str, object]]",
        _parse_dnskey_response(_build_dnskey_message(dnskey_spec), "x")["keys"],
    )[0]
    assert key["algorithm_name"] == "Unknown(99)"

    ds_spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DS_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DS_QTYPE,
                "key_tag": 1,
                "algorithm": 200,
                "digest_type": 99,
                "digest": b"\x01",
            }
        ],
    }
    rec = cast(
        "list[dict[str, object]]",
        _parse_ds_response(_build_ds_message(ds_spec), "x")["records"],
    )[0]
    assert rec["algorithm_name"] == "Unknown(200)"
    assert rec["digest_type_name"] == "Unknown(99)"


# ---------------------------------------------------------------------------
# Response-code / short / empty / wrong-type handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", list(range(1, 16)))
def test_dnskey_response_code_error(code: int) -> None:
    spec = {
        "flags": 0x8000 | code,
        "questions": ["example.com"],
        "qtype": DNSKEY_QTYPE,
        "answers": [],
    }
    parsed = _parse_dnskey_response(_build_dnskey_message(spec), "example.com")
    assert parsed == {
        "success": False,
        "keys": [],
        "error": f"response code {code}",
    }


@pytest.mark.parametrize("code", list(range(1, 16)))
def test_ds_response_code_error(code: int) -> None:
    spec = {
        "flags": 0x8000 | code,
        "questions": ["example.com"],
        "qtype": DS_QTYPE,
        "answers": [],
    }
    parsed = _parse_ds_response(_build_ds_message(spec), "example.com")
    assert parsed == {
        "success": False,
        "records": [],
        "error": f"response code {code}",
    }


def test_dnskey_too_short() -> None:
    assert _parse_dnskey_response(b"\x00\x00", "example.com") == {
        "success": False,
        "keys": [],
        "error": "response too short",
    }


def test_ds_too_short() -> None:
    assert _parse_ds_response(b"\x00\x00", "example.com") == {
        "success": False,
        "records": [],
        "error": "response too short",
    }


def test_dnskey_no_answers() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DNSKEY_QTYPE,
        "answers": [],
    }
    parsed = _parse_dnskey_response(_build_dnskey_message(spec), "example.com")
    assert parsed == {"success": True, "keys": [], "error": None}


def test_ds_no_answers() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DS_QTYPE,
        "answers": [],
    }
    parsed = _parse_ds_response(_build_ds_message(spec), "example.com")
    assert parsed == {"success": True, "records": [], "error": None}


def test_dnskey_wrong_record_type_ignored() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DNSKEY_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DS_QTYPE,
                "flags": 1,
                "protocol": 3,
                "algorithm": 8,
                "key_data": b"\x00",
            }
        ],
    }
    parsed = _parse_dnskey_response(_build_dnskey_message(spec), "example.com")
    assert parsed == {"success": True, "keys": [], "error": None}


def test_ds_wrong_record_type_ignored() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DS_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DNSKEY_QTYPE,
                "key_tag": 1,
                "algorithm": 8,
                "digest_type": 2,
                "digest": b"\x00",
            }
        ],
    }
    parsed = _parse_ds_response(_build_ds_message(spec), "example.com")
    assert parsed == {"success": True, "records": [], "error": None}


def test_dnskey_multiple_keys_accumulate() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DNSKEY_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DNSKEY_QTYPE,
                "flags": 256,
                "protocol": 3,
                "algorithm": 5,
                "key_data": b"\x01\x02",
            },
            {
                "name": "example.com",
                "type": DNSKEY_QTYPE,
                "flags": 257,
                "protocol": 3,
                "algorithm": 8,
                "key_data": b"\x03\x04\x05",
            },
        ],
    }
    parsed = _parse_dnskey_response(_build_dnskey_message(spec), "example.com")
    assert parsed == _oracle_dnskey_result(spec)
    assert len(cast("list[dict[str, object]]", parsed["keys"])) == 2


def test_ds_multiple_records_accumulate() -> None:
    spec = {
        "flags": 0x8000,
        "questions": ["example.com"],
        "qtype": DS_QTYPE,
        "answers": [
            {
                "name": "example.com",
                "type": DS_QTYPE,
                "key_tag": 1,
                "algorithm": 5,
                "digest_type": 1,
                "digest": b"\x01",
            },
            {
                "name": "example.com",
                "type": DS_QTYPE,
                "key_tag": 2,
                "algorithm": 8,
                "digest_type": 2,
                "digest": b"\x02\x03",
            },
        ],
    }
    parsed = _parse_ds_response(_build_ds_message(spec), "example.com")
    assert parsed == _oracle_ds_result(spec)
    assert len(cast("list[dict[str, object]]", parsed["records"])) == 2


# ---------------------------------------------------------------------------
# Hostile input: the parser must only ever return a dict, never raise
# ---------------------------------------------------------------------------


def test_dnskey_hostile_random_bytes_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 10)
    for _ in range(4000):
        length = rng.randint(0, 120)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_dnskey_response(payload, "example.com")
        assert isinstance(result, dict)
        assert set(result.keys()) == _DNSKEY_KEYS
        assert isinstance(result["keys"], list)


def test_ds_hostile_random_bytes_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 11)
    for _ in range(4000):
        length = rng.randint(0, 120)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_ds_response(payload, "example.com")
        assert isinstance(result, dict)
        assert set(result.keys()) == _DS_KEYS
        assert isinstance(result["records"], list)


# ---------------------------------------------------------------------------
# Truncation sweep: every strict prefix must yield a valid dict (never raise)
# ---------------------------------------------------------------------------


def test_dnskey_truncation_sweep_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 12)
    for _ in range(300):
        data = _build_dnskey_message(_random_dnskey_spec(rng))
        for end in range(len(data) + 1):
            result = _parse_dnskey_response(data[:end], "example.com")
            assert isinstance(result, dict)
            assert set(result.keys()) == _DNSKEY_KEYS
            assert isinstance(result["keys"], list)


def test_ds_truncation_sweep_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 13)
    for _ in range(300):
        data = _build_ds_message(_random_ds_spec(rng))
        for end in range(len(data) + 1):
            result = _parse_ds_response(data[:end], "example.com")
            assert isinstance(result, dict)
            assert set(result.keys()) == _DS_KEYS
            assert isinstance(result["records"], list)


# ---------------------------------------------------------------------------
# Oracle self-check: independent key tag must match dnspython when available
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not DNS_AVAILABLE, reason="dnspython not installed")
def test_oracle_key_id_matches_dnspython() -> None:
    import dns.dnssec
    import dns.rdtypes.ANY.DNSKEY

    rng = random.Random(_PROPERTY_SEED + 20)
    for _ in range(500):
        flags = rng.randint(0, 0xFFFF)
        protocol = rng.randint(0, 255)
        algorithm = rng.choice(_KNOWN_ALGORITHMS + [0, 99])
        key_data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 12)))
        rdata = _dnskey_rdata(
            {
                "flags": flags,
                "protocol": protocol,
                "algorithm": algorithm,
                "key_data": key_data,
            }
        )
        node = dns.rdtypes.ANY.DNSKEY.DNSKEY(
            1, DNSKEY_QTYPE, flags, protocol, algorithm, key_data
        )
        assert _oracle_key_id(rdata) == dns.dnssec.key_id(node)