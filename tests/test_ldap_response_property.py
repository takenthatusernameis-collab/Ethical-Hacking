"""Property tests locking ``ldap`` response parsers.

``_parse_search_entry`` decodes a ``SearchResultEntry`` (a ``dn`` plus
attributes) from untrusted BER, and ``_parse_ldap_message`` dispatches an
LDAPMessage envelope on the protocol op, delegating search entries to
``_parse_search_entry`` and result bodies to ``_parse_result_content``. The
existing ``test_ldap*`` tests only exercise a handful of fixed examples, so a
regression in attribute/value extraction, tag filtering, duplicate-attribute
accumulation, or op dispatch would still pass them.

These tests use an *independent* BER encoder and decoder built from scratch
(neither calls any ``ethscan`` helper): a structured search entry or message is
encoded, then the parser must reproduce exactly the expected dict. A hostile
byte fuzz proves the parsers only ever return or raise ``ValueError`` (never
``IndexError``/etc.) on attacker-controlled input.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.ldap import (
    LDAP_RESULT_CODES,
    LDAP_TAG_BIND_RESPONSE,
    LDAP_TAG_NOTICE_OF_DISCONNECTION,
    LDAP_TAG_SEARCH_RESULT_DONE,
    LDAP_TAG_SEARCH_RESULT_ENTRY,
    TAG_ENUMERATED,
    TAG_INTEGER,
    TAG_OCTET_STRING,
    TAG_REFERRAL,
    TAG_SEQUENCE,
    TAG_SET,
    _OPERATION_NAMES,
    _parse_ldap_message,
    _parse_search_entry,
)

_PROPERTY_SEED = 20261131

LDAP_RESULT_ENTRY_TAG = LDAP_TAG_SEARCH_RESULT_ENTRY  # 0x64 [APPLICATION 4]
_RESULT_BODY_TAGS = (LDAP_TAG_BIND_RESPONSE, LDAP_TAG_SEARCH_RESULT_DONE,
                     LDAP_TAG_NOTICE_OF_DISCONNECTION)


def _enc_ber_length(length: int) -> bytes:
    """Encode a definite-form BER length from scratch."""
    if length < 0x80:
        return bytes([length])
    octets: list[int] = []
    value = length
    while value > 0:
        octets.append(value & 0xFF)
        value >>= 8
    octets.reverse()
    return bytes([0x80 | len(octets)]) + bytes(octets)


def _enc_ber_tlv(tag: int, content: bytes) -> bytes:
    """Encode one BER TLV (definite length) from scratch."""
    return bytes([tag]) + _enc_ber_length(len(content)) + content


def _enc_ber_int(value: int) -> bytes:
    """Encode a non-negative integer as a minimal BER INTEGER value."""
    if value == 0:
        return b"\x00"
    octets: list[int] = []
    while value > 0:
        octets.append(value & 0xFF)
        value >>= 8
    octets.reverse()
    if octets[0] & 0x80:
        octets.insert(0, 0x00)
    return bytes(octets)


def _dec_ber_tlv(data: bytes, offset: int) -> tuple[int, bytes, int]:
    """Read one TLV from scratch (independent of ethscan's reader)."""
    if offset >= len(data):
        raise ValueError("offset past end of data")
    tag = data[offset]
    pos = offset + 1
    if pos >= len(data):
        raise ValueError("truncated length")
    lb = data[pos]
    pos += 1
    if lb & 0x80:
        count = lb & 0x7F
        if count == 0 or count > 4:
            raise ValueError("unsupported long-form length")
        if pos + count > len(data):
            raise ValueError("truncated long-form length")
        length = int.from_bytes(data[pos:pos + count], "big")
        pos += count
    else:
        length = lb
    end = pos + length
    if end > len(data):
        raise ValueError("truncated TLV content")
    return tag, data[pos:end], end


def _rand_bytes(rng: random.Random) -> bytes:
    return bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 60)))


def _rand_entry(rng: random.Random) -> tuple[bytes, list[tuple[bytes, list[bytes]]]]:
    """Build a random (dn, [(attribute type, [values])]) search entry."""
    dn = _rand_bytes(rng)
    n_attrs = rng.randint(0, 6)
    attributes: list[tuple[bytes, list[bytes]]] = []
    for _ in range(n_attrs):
        atype = _rand_bytes(rng) or b"objectClass"
        n_vals = rng.randint(0, 4)
        values = [_rand_bytes(rng) for _ in range(n_vals)]
        attributes.append((atype, values))
    return dn, attributes


def _enc_attribute(atype: bytes, values: list[bytes]) -> bytes:
    value_tlvs = b"".join(_enc_ber_tlv(TAG_OCTET_STRING, v) for v in values)
    set_tlv = _enc_ber_tlv(TAG_SET, value_tlvs)
    return _enc_ber_tlv(TAG_OCTET_STRING, atype) + set_tlv


def _enc_search_entry(dn: bytes,
                      attributes: list[tuple[bytes, list[bytes]]]) -> bytes:
    attribute_tlvs = b"".join(
        _enc_ber_tlv(TAG_SEQUENCE, _enc_attribute(atype, values))
        for atype, values in attributes
    )
    return _enc_ber_tlv(TAG_OCTET_STRING, dn) + attribute_tlvs


def _oracle_attribute(value: bytes) -> tuple[bytes, list[bytes]]:
    off = 0
    atag, atype, off = _dec_ber_tlv(value, 0)
    if atag != TAG_OCTET_STRING:
        raise ValueError("malformed attribute description")
    values: list[bytes] = []
    while off < len(value):
        tag, set_value, off = _dec_ber_tlv(value, off)
        if tag != TAG_SET:
            continue
        voff = 0
        while voff < len(set_value):
            vtag, vvalue, voff = _dec_ber_tlv(set_value, voff)
            if vtag == TAG_OCTET_STRING:
                values.append(vvalue)
    return atype, values


def _oracle_search_entry(data: bytes) -> dict[str, Any]:
    result: dict[str, Any] = {"dn": "", "attributes": {}}
    off = 0
    if off < len(data):
        tag, value, off = _dec_ber_tlv(data, 0)
        if tag == TAG_OCTET_STRING:
            result["dn"] = value.decode("utf-8", errors="replace")
    while off < len(data):
        tag, value, off = _dec_ber_tlv(data, off)
        if tag != TAG_SEQUENCE:
            continue
        try:
            atype, values = _oracle_attribute(value)
        except ValueError:
            continue
        result["attributes"].setdefault(
            atype.decode("utf-8", errors="replace"), []).extend(
                [v.decode("utf-8", errors="replace") for v in values])
    return result


def _oracle_result_content(content: bytes) -> dict[str, object]:
    out: dict[str, object] = {}
    off = 0
    got_result_code = False
    got_matched_dn = False
    got_diagnostic = False
    while off < len(content):
        tag, value, off = _dec_ber_tlv(content, off)
        if tag == TAG_INTEGER and "version" not in out and not got_result_code:
            out["version"] = int.from_bytes(value, "big") if value else 0
        elif tag == TAG_ENUMERATED:
            result_code = int.from_bytes(value, "big") if value else 0
            out["result_code"] = result_code
            out["result_code_name"] = LDAP_RESULT_CODES.get(
                result_code, f"unknown ({result_code})")
            got_result_code = True
        elif tag == TAG_OCTET_STRING:
            if not got_matched_dn:
                out["matched_dn"] = value.decode("utf-8", errors="replace")
                got_matched_dn = True
            elif not got_diagnostic:
                out["diagnostic_message"] = value.decode("utf-8", errors="replace")
                got_diagnostic = True
        elif tag == TAG_REFERRAL:
            out["referral"] = value.decode("utf-8", errors="replace")
    return out


def _enc_ldap_message_content(msg_id: int, op_tag: int,
                              op_content: bytes) -> bytes:
    msg_id_tlv = _enc_ber_tlv(TAG_INTEGER, _enc_ber_int(msg_id))
    op_tlv = _enc_ber_tlv(op_tag, op_content)
    return msg_id_tlv + op_tlv


def _oracle_ldap_message(msg_id: int, op_tag: int,
                         op_content: bytes) -> dict[str, object]:
    op_name = _OPERATION_NAMES.get(op_tag, f"unknown (0x{op_tag:02x})")
    result: dict[str, object] = {
        "message_id": msg_id,
        "protocol_op_tag": op_tag,
        "protocol_op": op_name,
    }
    if op_tag == LDAP_RESULT_ENTRY_TAG:
        result["entries"] = [_oracle_search_entry(op_content)]
    elif op_tag in _RESULT_BODY_TAGS:
        result.update(_oracle_result_content(op_content))
    return result


def test_parse_search_entry_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(3000):
        dn, attributes = _rand_entry(rng)
        encoded = _enc_search_entry(dn, attributes)
        assert _parse_search_entry(encoded) == _oracle_search_entry(encoded)


def test_parse_search_entry_duplicate_attribute_accumulates() -> None:
    atype = b"objectClass"
    values = [[b"person"], [b"inetOrgPerson"], [b"top"]]
    encoded = _enc_search_entry(b"cn=test", [(atype, vs) for vs in values])
    entry = _parse_search_entry(encoded)
    assert entry["dn"] == "cn=test"
    assert entry["attributes"]["objectClass"] == ["person", "inetOrgPerson", "top"]


def test_parse_search_entry_skips_nonconforming_tlvs() -> None:
    # A non-SEQUENCE attribute TLV is skipped; an attribute whose first TLV is
    # not an OCTET_STRING is skipped; a SET holding non-octet values is skipped.
    garbage = _enc_ber_tlv(TAG_INTEGER, b"\x01")  # not a SEQUENCE -> skipped
    bad_type = _enc_ber_tlv(TAG_SEQUENCE,
                            _enc_ber_tlv(TAG_INTEGER, b"\x01") + b"")  # type not octet string
    good = _enc_ber_tlv(TAG_SEQUENCE, _enc_attribute(b"cn", [b"user"]))
    encoded = (_enc_ber_tlv(TAG_OCTET_STRING, b"cn=test")
               + garbage + bad_type + good)
    entry = _parse_search_entry(encoded)
    assert entry["dn"] == "cn=test"
    assert entry["attributes"] == {"cn": ["user"]}


def test_parse_search_entry_known_vectors() -> None:
    # Empty input has no first TLV -> ValueError (defensive read).
    with pytest.raises(ValueError):
        _parse_search_entry(b"")
    assert _parse_search_entry(_enc_ber_tlv(TAG_OCTET_STRING, b"dc=example")) == {
        "dn": "dc=example", "attributes": {}}
    encoded = _enc_search_entry(b"uid=alice", [(b"cn", [b"Alice"]),
                                               (b"mail", [b"a@example.com"])])
    assert _parse_search_entry(encoded) == {
        "dn": "uid=alice",
        "attributes": {"cn": ["Alice"], "mail": ["a@example.com"]},
    }


def test_parse_search_entry_hostile_bytes_only_valueerror() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(10000):
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 16)))
        try:
            _parse_search_entry(data)
        except ValueError:
            pass
        except Exception as exc:  # noqa: BLE001 - assert no other escape
            raise AssertionError(
                f"_parse_search_entry raised {type(exc).__name__} on hostile bytes") from exc


def test_parse_ldap_message_search_entry_dispatch() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(2000):
        msg_id = rng.randint(0, 0xFFFFFFFF)
        dn, attributes = _rand_entry(rng)
        op_content = _enc_search_entry(dn, attributes)
        content = _enc_ldap_message_content(msg_id, LDAP_RESULT_ENTRY_TAG, op_content)
        result: dict[str, object] = {}
        _parse_ldap_message(content, result)
        assert result == _oracle_ldap_message(msg_id, LDAP_RESULT_ENTRY_TAG, op_content)


def test_parse_ldap_message_result_body_dispatch() -> None:
    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(2000):
        msg_id = rng.randint(0, 0xFFFF)
        op_tag = rng.choice(_RESULT_BODY_TAGS)
        body = b"".join(
            _enc_ber_tlv(tag, _rand_bytes(rng))
            for tag in (TAG_INTEGER, TAG_ENUMERATED, TAG_OCTET_STRING,
                        TAG_OCTET_STRING, TAG_REFERRAL)
        )
        content = _enc_ldap_message_content(msg_id, op_tag, body)
        result: dict[str, object] = {}
        _parse_ldap_message(content, result)
        assert result == _oracle_ldap_message(msg_id, op_tag, body)


def test_parse_ldap_message_unknown_op_tag() -> None:
    msg_id = 7
    content = _enc_ldap_message_content(msg_id, 0x99, b"\x04\x02hi")
    result: dict[str, object] = {}
    _parse_ldap_message(content, result)
    assert result["message_id"] == 7
    assert result["protocol_op_tag"] == 0x99
    assert result["protocol_op"] == "unknown (0x99)"
    assert "entries" not in result


def test_parse_ldap_message_missing_message_id_raises() -> None:
    # First TLV must be an INTEGER messageID; anything else is a ValueError.
    content = _enc_ber_tlv(TAG_OCTET_STRING, b"nope") + _enc_ber_tlv(0x64, b"")
    with pytest.raises(ValueError):
        _parse_ldap_message(content, {})


def test_parse_ldap_message_hostile_bytes_only_valueerror() -> None:
    rng = random.Random(_PROPERTY_SEED + 5)
    for _ in range(10000):
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 16)))
        try:
            _parse_ldap_message(data, {})
        except ValueError:
            pass
        except Exception as exc:  # noqa: BLE001 - assert no other escape
            raise AssertionError(
                f"_parse_ldap_message raised {type(exc).__name__} on hostile bytes") from exc
