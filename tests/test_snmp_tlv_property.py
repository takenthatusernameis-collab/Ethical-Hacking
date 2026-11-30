"""Property tests locking ``snmp._parse_tlv`` / ``snmp._parse_snmp_message``.

``_parse_tlv`` is the BER length/value parser at the core of SNMP message
decoding. It consumes untrusted bytes read from a (possibly hostile or
malformed) SNMP service, so an off-by-one in the short/long length handling,
incomplete-value detection, or ``next_offset`` consumption could mis-parse a
packet, loop, or silently truncate attacker-controlled data. The existing
``test_parse_tlv_*`` tests only exercise a handful of fixed examples, so a
regression in length arithmetic or boundary consumption would still pass them.

These tests use an *independent* BER encoder built from scratch (it does not
call any ``ethscan`` helper): a random TLV is encoded, then ``_parse_tlv`` must
reproduce exactly ``(tag, value)`` and report ``next_offset == len(encoded)``.
Two further invariants are checked: trailing bytes after a complete TLV are left
unconsumed, and every strict prefix of a single definite-length TLV is rejected
with ``ValueError``. A full ``_parse_snmp_message`` round-trip over random
messages locks the higher-level decoder against the same encoder.
"""

from __future__ import annotations

import random
from typing import cast

import pytest

from ethscan.snmp import _parse_snmp_message, _parse_tlv

_PROPERTY_SEED = 20261130

# Standard BER tags (independent of the module under test).
_TAG_INTEGER = 0x02
_TAG_OCTET_STRING = 0x04
_TAG_NULL = 0x05
_TAG_OID = 0x06
_TAG_SEQUENCE = 0x30
_TAG_GET_REQUEST = 0xA0


def _ber_len(length: int) -> bytes:
    """Encode a BER definite length from scratch."""
    if length < 0x80:
        return bytes([length])
    out: list[int] = []
    while length:
        out.append(length & 0xFF)
        length >>= 8
    out.reverse()
    return bytes([0x80 | len(out)]) + bytes(out)


def _ber_tlv(tag: int, value: bytes) -> bytes:
    """Encode one BER TLV (definite length) from scratch."""
    return bytes([tag]) + _ber_len(len(value)) + value


def _enc_base128(number: int) -> bytes:
    """Encode a single base-128 OID subidentifier from scratch."""
    if number == 0:
        return b"\x00"
    out: list[int] = []
    while number:
        out.append(number & 0x7F)
        number >>= 7
    out.reverse()
    return bytes([b | 0x80 for b in out[:-1]] + [out[-1]])


def _enc_oid(dotted: str) -> bytes:
    """Encode a dotted OID string into BER value bytes from scratch."""
    arcs = [int(part) for part in dotted.split(".")]
    first = arcs[0] * 40 + arcs[1]
    out = _enc_base128(first)
    for arc in arcs[2:]:
        out += _enc_base128(arc)
    return out


def _rand_tlv(rng: random.Random) -> tuple[int, bytes]:
    tag = rng.randint(0, 255)
    length = rng.choice([0, 1, 2, 3, 5, 127, 128, 129, 255, 256, 300])
    value = bytes(rng.randint(0, 255) for _ in range(length))
    return tag, value


def test_parse_tlv_roundtrip_matches_encoder_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        tag, value = _rand_tlv(rng)
        data = _ber_tlv(tag, value)
        parsed_tag, parsed_value, offset = _parse_tlv(data, 0)
        assert parsed_tag == tag
        assert parsed_value == value
        assert offset == len(data)


def test_parse_tlv_consumes_exact_prefix() -> None:
    # A complete TLV followed by trailing bytes must consume only the first TLV.
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        tag1, value1 = _rand_tlv(rng)
        tag2, value2 = _rand_tlv(rng)
        first = _ber_tlv(tag1, value1)
        data = first + _ber_tlv(tag2, value2)
        parsed_tag, parsed_value, offset = _parse_tlv(data, 0)
        assert parsed_tag == tag1
        assert parsed_value == value1
        assert offset == len(first)


def test_parse_tlv_truncated_raises() -> None:
    # Every strict prefix of a single definite-length TLV is an incomplete TLV.
    rng = random.Random(_PROPERTY_SEED + 2)
    checked = 0
    for _ in range(2000):
        tag, value = _rand_tlv(rng)
        if not value:
            continue
        data = _ber_tlv(tag, value)
        for cut in range(1, len(data)):
            with pytest.raises(ValueError):
                _parse_tlv(data[:cut], 0)
        checked += 1
    assert checked > 0


def test_parse_tlv_known_vectors() -> None:
    assert _parse_tlv(b"\x04\x03abc", 0) == (0x04, b"abc", 5)
    # Long-form length (0x81 0x80 -> 128 bytes).
    long_value = bytes(128)
    long_data = b"\x04\x81\x80" + long_value
    assert _parse_tlv(long_data, 0) == (0x04, long_value, len(long_data))
    # Indefinite length is rejected.
    with pytest.raises(ValueError):
        _parse_tlv(b"\x04\x80", 0)
    # Missing length byte is rejected.
    with pytest.raises(ValueError):
        _parse_tlv(b"\x04", 0)
    # Empty input is rejected.
    with pytest.raises(ValueError):
        _parse_tlv(b"", 0)


def _rand_oid(rng: random.Random) -> str:
    # The first two arcs are combined (arc0*40 + arc1); arc0 is 0, 1, or 2 per
    # ASN.1. For arc0 < 2 the second arc is bounded so the combined value
    # round-trips; for arc0 == 2 the second arc is unbounded.
    arc0 = rng.choice([0, 1, 2])
    arc1 = rng.randint(0, 39) if arc0 < 2 else rng.randint(0, 200)
    arcs = [arc0, arc1] + [rng.randint(0, 9) for _ in range(rng.randint(1, 4))]
    return ".".join(str(a) for a in arcs)


def _rand_varbind(rng: random.Random) -> tuple[str, int, object, str]:
    """Return (oid, value_tag, decoded_value, value_type_name) for one varbind."""
    oid = _rand_oid(rng)
    kind = rng.choice(["null", "octet", "integer"])
    if kind == "null":
        return oid, _TAG_NULL, None, "null"
    if kind == "octet":
        text = "".join(rng.choice("abcXYZ019 _-") for _ in range(rng.randint(0, 12)))
        return oid, _TAG_OCTET_STRING, text, "octet-string"
    number = rng.randint(0, 127)
    return oid, _TAG_INTEGER, number, "integer"


def _encode_varbind(oid: str, value_tag: int, value: object) -> bytes:
    if value_tag == _TAG_NULL:
        value_tlv = _ber_tlv(_TAG_NULL, b"")
    elif value_tag == _TAG_OCTET_STRING:
        value_tlv = _ber_tlv(_TAG_OCTET_STRING, str(value).encode("utf-8"))
    else:
        value_tlv = _ber_tlv(_TAG_INTEGER, bytes([int(cast(int, value))]))
    body = _ber_tlv(_TAG_OID, _enc_oid(oid)) + value_tlv
    return _ber_tlv(_TAG_SEQUENCE, body)


def _encode_snmp_message(
    version: int,
    community: str,
    request_id: int,
    error_status: int,
    error_index: int,
    varbinds: list[tuple[str, int, object, str]],
) -> bytes:
    pdu_body = (
        _ber_tlv(_TAG_INTEGER, bytes([request_id & 0xFF]))
        + _ber_tlv(_TAG_INTEGER, bytes([error_status & 0xFF]))
        + _ber_tlv(_TAG_INTEGER, bytes([error_index & 0xFF]))
        + _ber_tlv(
            _TAG_SEQUENCE,
            b"".join(_encode_varbind(o, t, v) for o, t, v, _ in varbinds),
        )
    )
    pdu = _ber_tlv(_TAG_GET_REQUEST, pdu_body)
    message = (
        _ber_tlv(_TAG_INTEGER, bytes([version & 0xFF]))
        + _ber_tlv(_TAG_OCTET_STRING, community.encode("utf-8"))
        + pdu
    )
    return _ber_tlv(_TAG_SEQUENCE, message)


def test_parse_snmp_message_roundtrips_through_encoder() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(2000):
        version = rng.choice([0, 1, 2])
        community = "".join(rng.choice("publicprivate") for _ in range(rng.randint(0, 6)))
        request_id = rng.randint(0, 127)
        error_status = rng.randint(0, 127)
        error_index = rng.randint(0, 127)
        varbinds = [_rand_varbind(rng) for _ in range(rng.randint(0, 4))]
        data = _encode_snmp_message(
            version, community, request_id, error_status, error_index, varbinds
        )
        parsed = _parse_snmp_message(data)
        assert parsed["version"] == version
        assert parsed["community"] == community
        assert parsed["pdu_type"] == "get-request"
        assert parsed["request_id"] == request_id
        assert parsed["error_status"] == error_status
        assert parsed["error_index"] == error_index
        assert len(parsed["varbinds"]) == len(varbinds)
        for got, (oid, _value_tag, value, type_name) in zip(parsed["varbinds"], varbinds, strict=False):
            assert got["oid"] == oid
            assert got["value"] == value
            assert got["value_type"] == type_name