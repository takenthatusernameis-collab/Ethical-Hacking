#!/usr/bin/env python3
"""Independent oracle verification for ethscan.ldap pure helpers.

This script verifies the pure helper functions in ethscan.ldap against
stdlib oracles (struct, ipaddress, re) over a hostile input matrix.

Functions verified:
- _normalize_target
- _is_ldaps_target
- _build_bind_request
- _build_root_dse_search
- _parse_ldap_response (high-level)
- _assess_ldap_version
- _normalize_root_dse
- _build_banner

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import re
import sys
from typing import Any

from ethscan.ldap import (
    DEFAULT_LDAP_VERSION,
    DEFAULT_LDAPS_PORT,
    DEFAULT_PORT,
    LDAP_RESULT_CODES,
    LDAP_TAG_BIND_RESPONSE,
    LDAP_TAG_NOTICE_OF_DISCONNECTION,
    LDAP_TAG_SEARCH_RESULT_DONE,
    LDAP_TAG_SEARCH_RESULT_ENTRY,
    TAG_BOOLEAN,
    TAG_ENUMERATED,
    TAG_INTEGER,
    TAG_OCTET_STRING,
    TAG_REFERRAL,
    TAG_SEQUENCE,
    TAG_SET,
    _OPERATION_NAMES,
    _assess_ldap_version,
    _build_banner,
    _build_bind_request,
    _build_root_dse_search,
    _is_ldaps_target,
    _normalize_root_dse,
    _normalize_target,
    _parse_ldap_response,
)
from ethscan.target import TargetSpecError

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

_DISALLOWED_HOST_RE = re.compile(r"[\x00-\x20\x7f]")


def oracle_normalize_target(target: str) -> tuple[str, int] | None:
    """Oracle for _normalize_target using stdlib only.

    Returns (host, port) or None if the target has no usable host.
    Raises ValueError for invalid port (matches TargetSpecError behavior).
    """
    import ipaddress
    from urllib.parse import urlparse

    normalized = (target or "").strip()
    host: str | None = None
    port: int | None = None
    scheme = ""

    if "://" in normalized:
        parsed = urlparse(normalized)

        # Mirror ethscan.target._bracket_ipv6_netloc: split userinfo off
        # the authority before bracketing, so an unbracketed IPv6 literal
        # behind credentials is not truncated at the first colon. Only the
        # host and port are returned, so the stripped authority is enough.
        if "@" in parsed.netloc:
            parsed = parsed._replace(netloc=parsed.netloc.rpartition("@")[2])

        # Handle unbracketed IPv6 in authority (stdlib misparses this)
        netloc = parsed.netloc
        if netloc and "[" not in netloc:
            # Check if netloc is an IPv6 literal with a port
            # If the last colon-separated part is all digits, it might be a port
            port_part = None
            host_part = netloc

            if ":" in netloc:
                head, _, tail = netloc.rpartition(":")
                if tail and tail.isdigit():
                    # Check if head is an IPv6 address
                    try:
                        ip = ipaddress.ip_address(head)
                        if isinstance(ip, ipaddress.IPv6Address):
                            port_part = tail
                            host_part = head
                    except ValueError:
                        # head is not IPv6, treat as regular host:port
                        pass

            # If we found a port_part, use host_part as the host
            if port_part is not None:
                # Rebuild netloc with bracketed IPv6
                new_netloc = f"[{host_part}]:{port_part}"
                parsed = parsed._replace(netloc=new_netloc)
            else:
                # No port detected, check if entire netloc is an IPv6 address
                try:
                    ip = ipaddress.ip_address(netloc)
                    if isinstance(ip, ipaddress.IPv6Address):
                        # Entire netloc is an IPv6 address, no port
                        new_netloc = f"[{netloc}]"
                        parsed = parsed._replace(netloc=new_netloc)
                except ValueError:
                    pass
        else:
            # Bracketed netloc - check for double port (e.g., [::1]:389:636)
            if netloc.startswith("["):
                close = netloc.find("]")
                if close > 0:
                    after_bracket = netloc[close + 1:]
                    # Count colons after the bracket
                    if after_bracket.count(":") > 1:
                        # Double port - invalid
                        raise ValueError("Invalid port")

        # Now get hostname and port from the (possibly fixed) parsed result
        host = (parsed.hostname or "").strip()
        try:
            port = parsed.port
        except ValueError:
            # Invalid port (e.g. :abc, :65536, : ) - let _oracle_check_port handle it
            # Extract port from netloc manually
            port_str = ""
            if parsed.netloc and ":" in parsed.netloc:
                _, _, port_str = parsed.netloc.rpartition(":")
                try:
                    port = _oracle_check_port(port_str)
                except ValueError as exc:
                    raise ValueError(f"Invalid port {port_str!r}") from exc
        scheme = (parsed.scheme or "").lower()
    else:
        host = normalized
        # IPv6 literal in brackets, optionally followed by :port.
        if host and host.startswith("["):
            close = host.find("]")
            if close > 0:
                maybe_port = host[close + 1:]
                if maybe_port.startswith(":"):
                    port = port or _oracle_check_port(maybe_port[1:])
                host = host[1:close]
        # A bare host:port pair has exactly one colon. Two or more colons
        # mean an unbracketed IPv6 literal such as ::1: the text after
        # the last colon belongs to the address, not to a port.
        elif host and host.count(":") == 1 and "]" not in host:
            base, _, rest = host.rpartition(":")
            host = base
            port = port or _oracle_check_port(rest)
        # For unbracketed IPv6 with multiple colons, check if it's an IPv6 address
        elif host and host.count(":") > 1 and "]" not in host:
            # Check if it's an IPv6 address (possibly with zone ID)
            try:
                ip = ipaddress.ip_address(host)
                if isinstance(ip, ipaddress.IPv6Address):
                    # It's an IPv6 address, no port
                    pass
                else:
                    # Not IPv6, but has multiple colons - malformed
                    raise ValueError
            except ValueError:
                # Check if it has a zone ID (e.g., fe80::1%eth0)
                if "%" in host:
                    host_part = host.split("%")[0]
                    try:
                        ip = ipaddress.ip_address(host_part)
                        if isinstance(ip, ipaddress.IPv6Address):
                            # It's an IPv6 with zone ID, no port
                            pass
                    except ValueError:
                        pass

    if not host:
        return None

    default_port = DEFAULT_LDAPS_PORT if scheme == "ldaps" else DEFAULT_PORT
    return host, int(port) if port else default_port


def _oracle_check_port(port: int | str) -> int | None:
    """Helper: check port validity."""
    try:
        if isinstance(port, str):
            value = int(port)
        else:
            value = port
    except ValueError as exc:
        raise ValueError(f"Invalid port {port!r}") from exc
    if value < 0 or value > 65535:
        raise ValueError(f"Invalid port {port!r}")
    return value


def oracle_is_ldaps_target(target: object) -> bool:
    """Oracle for _is_ldaps_target using stdlib only."""
    if not isinstance(target, str):
        return False
    return "://" in target and target.split("://", 1)[0].strip().lower() == "ldaps"


def _oracle_int_bytes(value: int) -> bytes:
    """Encode a non-negative integer as a minimal BER INTEGER value."""
    if value < 0:
        raise ValueError("BER integer encoding supports non-negative values only")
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


def _oracle_ber_length(length: int) -> bytes:
    """Encode a definite-form BER length."""
    if length < 0:
        raise ValueError("negative BER length")
    if length < 0x80:
        return bytes([length])
    octets: list[int] = []
    value = length
    while value > 0:
        octets.append(value & 0xFF)
        value >>= 8
    octets.reverse()
    return bytes([0x80 | len(octets)]) + bytes(octets)


def _oracle_ber_tlv(tag: int, content: bytes) -> bytes:
    """Wrap content in a BER tag-length-value triplet."""
    return bytes([tag]) + _oracle_ber_length(len(content)) + content


def oracle_build_bind_request(version: int = DEFAULT_LDAP_VERSION,
                               message_id: int = 1) -> bytes:
    """Oracle for _build_bind_request using stdlib only."""
    if message_id < 0:
        raise ValueError("BER integer encoding supports non-negative values only")
    version_tlv = _oracle_ber_tlv(TAG_INTEGER, _oracle_int_bytes(version))
    bind_request = _oracle_ber_tlv(0x60, version_tlv)  # LDAP_TAG_BIND_REQUEST
    msg_id = _oracle_ber_tlv(TAG_INTEGER, _oracle_int_bytes(message_id))
    return _oracle_ber_tlv(TAG_SEQUENCE, msg_id + bind_request)


def oracle_build_root_dse_search(message_id: int = 2) -> bytes:
    """Oracle for _build_root_dse_search using stdlib only."""
    if message_id < 0:
        raise ValueError("BER integer encoding supports non-negative values only")
    base_object = _oracle_ber_tlv(TAG_OCTET_STRING, b"")
    scope = _oracle_ber_tlv(TAG_ENUMERATED, b"\x00")  # baseObject
    deref_aliases = _oracle_ber_tlv(TAG_ENUMERATED, b"\x00")  # neverDerefAliases
    size_limit = _oracle_ber_tlv(TAG_INTEGER, b"\x00")
    time_limit = _oracle_ber_tlv(TAG_INTEGER, b"\x00")
    types_only = _oracle_ber_tlv(TAG_BOOLEAN, b"\x00")  # FALSE
    present_filter = _oracle_ber_tlv(0x87, b"objectClass")  # FILTER_TAG_PRESENT
    attributes = _oracle_ber_tlv(TAG_SEQUENCE, b"")  # empty list -> all attributes
    search_request = _oracle_ber_tlv(
        0x63,  # LDAP_TAG_SEARCH_REQUEST
        base_object + scope + deref_aliases + size_limit + time_limit +
        types_only + present_filter + attributes,
    )
    msg_id = _oracle_ber_tlv(TAG_INTEGER, _oracle_int_bytes(message_id))
    return _oracle_ber_tlv(TAG_SEQUENCE, msg_id + search_request)


def _oracle_read_length(data: bytes, offset: int) -> tuple[int, int]:
    """Oracle for _read_length using stdlib only."""
    if offset >= len(data):
        raise ValueError("truncated length")
    first = data[offset]
    if first < 0x80:
        return first, offset + 1
    count = first & 0x7F
    if count == 0 or count > 4:
        raise ValueError("unsupported BER length form")
    if offset + 1 + count > len(data):
        raise ValueError("truncated length")
    return int.from_bytes(data[offset + 1:offset + 1 + count], "big"), offset + 1 + count


def _oracle_read_tlv(data: bytes, offset: int) -> tuple[int, bytes, int]:
    """Oracle for _read_tlv using stdlib only."""
    if offset >= len(data):
        raise ValueError("offset past end of data")
    tag = data[offset]
    length, pos = _oracle_read_length(data, offset + 1)
    end = pos + length
    if end > len(data):
        raise ValueError("truncated TLV content")
    return tag, data[pos:end], end


def _oracle_parse_result_content(content: bytes, result: dict[str, Any]) -> None:
    """Oracle for _parse_result_content."""
    offset = 0
    got_result_code = False
    got_matched_dn = False
    got_diagnostic = False
    while offset < len(content):
        tag, value, offset = _oracle_read_tlv(content, offset)
        if tag == TAG_INTEGER and result.get("version") is None and not got_result_code:
            result["version"] = int.from_bytes(value, "big") if value else 0
        elif tag == TAG_ENUMERATED:
            result["result_code"] = int.from_bytes(value, "big") if value else 0
            result["result_code_name"] = LDAP_RESULT_CODES.get(
                result["result_code"], f"unknown ({result['result_code']})"
            )
            got_result_code = True
        elif tag == TAG_OCTET_STRING:
            if not got_matched_dn:
                result["matched_dn"] = value.decode("utf-8", errors="replace")
                got_matched_dn = True
            elif not got_diagnostic:
                result["diagnostic_message"] = value.decode("utf-8", errors="replace")
                got_diagnostic = True
        elif tag == TAG_REFERRAL:
            result["referral"] = value.decode("utf-8", errors="replace")


def _oracle_parse_attribute(content: bytes) -> dict[str, Any]:
    """Oracle for _parse_attribute."""
    type_tag, type_value, offset = _oracle_read_tlv(content, 0)
    if type_tag != TAG_OCTET_STRING:
        raise ValueError("malformed attribute description")
    values: list[str] = []
    while offset < len(content):
        set_tag, set_value, offset = _oracle_read_tlv(content, offset)
        if set_tag != TAG_SET:
            continue
        voff = 0
        while voff < len(set_value):
            vtag, vvalue, voff = _oracle_read_tlv(set_value, voff)
            if vtag == TAG_OCTET_STRING:
                values.append(vvalue.decode("utf-8", errors="replace"))
    return {"type": type_value.decode("utf-8", errors="replace"), "values": values}


def _oracle_parse_search_entry(content: bytes) -> dict[str, Any]:
    """Oracle for _parse_search_entry."""
    entry: dict[str, Any] = {"dn": "", "attributes": {}}
    offset = 0
    dn_tag, dn_value, offset = _oracle_read_tlv(content, 0)
    if dn_tag == TAG_OCTET_STRING:
        entry["dn"] = dn_value.decode("utf-8", errors="replace")
    while offset < len(content):
        tag, value, offset = _oracle_read_tlv(content, offset)
        if tag != TAG_SEQUENCE:
            continue
        try:
            attr = _oracle_parse_attribute(value)
        except ValueError:
            continue
        entry["attributes"].setdefault(attr["type"], []).extend(attr["values"])
    return entry


def _oracle_parse_ldap_message(content: bytes, result: dict[str, Any]) -> None:
    """Oracle for _parse_ldap_message."""
    msg_id_tag, msg_id_value, offset = _oracle_read_tlv(content, 0)
    if msg_id_tag != TAG_INTEGER:
        raise ValueError("missing messageID")
    result["message_id"] = int.from_bytes(msg_id_value, "big") if msg_id_value else 0
    op_tag, op_content, _ = _oracle_read_tlv(content, offset)
    result["protocol_op_tag"] = op_tag
    result["protocol_op"] = _OPERATION_NAMES.get(op_tag, f"unknown (0x{op_tag:02x})")
    if op_tag in (LDAP_TAG_BIND_RESPONSE, LDAP_TAG_SEARCH_RESULT_DONE,
                  LDAP_TAG_NOTICE_OF_DISCONNECTION):
        _oracle_parse_result_content(op_content, result)
    elif op_tag == LDAP_TAG_SEARCH_RESULT_ENTRY:
        result.setdefault("entries", []).append(_oracle_parse_search_entry(op_content))


def oracle_parse_ldap_response(data: bytes | None) -> dict[str, Any]:
    """Oracle for _parse_ldap_response using stdlib only."""
    result: dict[str, Any] = {
        "message_id": None,
        "protocol_op": None,
        "protocol_op_tag": None,
        "version": None,
        "result_code": None,
        "result_code_name": None,
        "matched_dn": None,
        "diagnostic_message": None,
        "referral": None,
        "entries": [],
        "raw_preview": "",
        "error": None,
    }

    if not data:
        result["error"] = "no response received"
        return result

    result["raw_preview"] = data[:48].hex()

    offset = 0
    while offset < len(data):
        try:
            tag, content, end = _oracle_read_tlv(data, offset)
        except ValueError as exc:
            result["error"] = f"malformed LDAP response: {exc}"
            return result
        if tag != TAG_SEQUENCE:
            result["error"] = "response is not an LDAP message (expected SEQUENCE)"
            return result
        try:
            _oracle_parse_ldap_message(content, result)
        except ValueError as exc:
            result["error"] = f"malformed LDAP message: {exc}"
            return result
        offset = end

    return result


def oracle_assess_ldap_version(vendor_versions: list[str] | None) -> list[str]:
    """Oracle for _assess_ldap_version using stdlib only."""
    findings: list[str] = []
    if not vendor_versions:
        return findings
    for value in vendor_versions:
        if not value:
            continue
        text = str(value)
        if "openldap" not in text.lower():
            continue
        match = re.search(r"(\d+)(?:\.(\d+))?", text)
        if not match:
            continue
        try:
            major = int(match.group(1))
            minor = int(match.group(2)) if match.group(2) is not None else 0
        except ValueError:
            continue
        if (major, minor) < (2, 5):
            findings.append(
                f"Old OpenLDAP server version detected ({major}.{minor}; "
                "out of support, may lack security features)"
            )
    return findings


def oracle_normalize_root_dse(root_dse: Any) -> dict[str, list[str]]:
    """Oracle for _normalize_root_dse using stdlib only."""
    if not isinstance(root_dse, dict):
        return {}
    normalized: dict[str, list[str]] = {}
    for key, value in root_dse.items():
        if isinstance(value, (list, tuple)):
            normalized[str(key)] = [str(item) for item in value]
    return normalized


def oracle_build_banner(results: dict[str, Any]) -> str | None:
    """Oracle for _build_banner using stdlib only."""
    if not isinstance(results, dict):
        raise AttributeError("'str' object has no attribute 'get'")
    if not results.get("accessible"):
        return None
    version = results.get("ldap_version", DEFAULT_LDAP_VERSION)
    bind = "anonymous bind allowed" if results.get("anonymous_bind") else "anonymous bind not allowed"
    parts = [f"LDAPv{version}", bind]
    root_dse = results.get("root_dse") or {}
    vendor = root_dse.get("vendorName") or root_dse.get("vendor")
    if vendor:
        parts.append(f"vendor={vendor[0]}")
    contexts = root_dse.get("namingContexts")
    if contexts:
        parts.append(f"namingContexts={','.join(contexts)}")
    return "; ".join(parts)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_hostile_targets() -> list[str]:
    """Generate a comprehensive matrix of hostile target strings for LDAP."""
    targets = []

    # Empty/whitespace
    targets.extend(["", "   ", "\t\n", " \t \n "])

    # Schemes without hosts
    targets.extend([
        "ldap://", "ldaps://", "://", ":///", "://?", "://#",
    ])

    # Hosts with spaces
    targets.extend([
        "host name", "host\tname", "host\nname", "host\rname",
        "ldap://host name", "ldaps://host name",
        "host name:389", "ldap://host name:636",
    ])

    # Hosts with control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        targets.extend([
            f"host{c}name",
            f"ldap://host{c}name",
            f"host{c}name:389",
            f"ldap://host{c}name:636",
        ])

    # Percent-encoded control characters in host
    encoded_controls = ["%00", "%09", "%0a", "%0d", "%20", "%7f"]
    for ec in encoded_controls:
        targets.extend([
            f"{ec}host",
            f"host{ec}",
            f"host{ec}:389",
            f"ldap://{ec}host",
            f"ldap://host{ec}:636",
        ])

    # IPv6 literals (bracketed and unbracketed)
    ipv6_literals = [
        "::1", "2001:db8::1", "fe80::1", "::ffff:192.0.2.1",
        "2001:db8:85a3::8a2e:370:7334",
        "[::1]", "[2001:db8::1]", "[fe80::1]",
        "[::1]:389", "[2001:db8::1]:636",
    ]
    for ip in ipv6_literals:
        targets.extend([
            ip,
            f"ldap://{ip}",
            f"ldaps://{ip}:636",
            f"ldap://{ip}:389",
        ])
        # Only add path variants for bracketed IPv6 with scheme
        if ip.startswith("["):
            targets.extend([
                f"ldap://{ip}/path?q=1#frag",
            ])

    # IPv6 with zone IDs
    targets.extend([
        "fe80::1%eth0",
        "[fe80::1%eth0]",
        "ldap://fe80::1%eth0",
        "ldaps://[fe80::1%eth0]:636",
    ])

    # IPv4 literals
    ipv4_literals = ["127.0.0.1", "192.168.1.1", "10.0.0.1", "0.0.0.0", "255.255.255.255"]
    for ip in ipv4_literals:
        targets.extend([
            ip,
            f"ldap://{ip}",
            f"ldaps://{ip}:636",
            f"{ip}:389",
            f"ldap://{ip}:389/path",
        ])

    # DNS names (valid and edge cases)
    dns_names = [
        "example.com", "sub.example.com", "localhost",
        "host-with-dash.com", "sub.domain.example.co.uk",
        "xn--bcher-kva.ch",
        "a", "a.b", "a.b.c",
        "example..com",  # malformed
        "....",  # malformed
    ]
    for name in dns_names:
        targets.extend([
            name,
            f"ldap://{name}",
            f"ldaps://{name}:636",
            f"{name}:389",
            f"ldap://{name}/path?q=1#frag",
        ])

    # Userinfo in authority (LDAP doesn't typically use it, but parser handles it)
    targets.extend([
        "ldap://user:pass@example.com",
        "ldap://user@example.com",
        "ldap://user:@example.com",
        "ldaps://user:pass@example.com:636",
        "ldap://user:pass@example.com/path?q=1#frag",
    ])

    # Port edge cases
    port_cases = [
        "host:0", "host:1", "host:389", "host:636", "host:65535",
        "host:65536", "host:99999", "host:-1",
        "host:notaport", "host:1.5", "host: ", "host:\t",
        "[::1]:0", "[::1]:65535", "[::1]:65536",
        "ldap://host:0", "ldap://host:65535", "ldap://host:65536",
    ]
    targets.extend(port_cases)

    # Unparseable URLs (unmatched brackets)
    targets.extend([
        "ldap://[::1",
        "ldaps://[::1",
        "ldap://example.com]",
        "ldap://[::1/path",
        "ldaps://[2001:db8::1",
    ])

    # Very long inputs
    long_host = "a" * 1000 + ".com"
    targets.extend([
        long_host,
        f"ldap://{long_host}",
        "ldap://example.com/" + "a" * 5000,
        "ldap://example.com/?" + "q=" + "a" * 5000,
    ])

    # Non-ASCII
    targets.extend([
        "ldap://exämple.com",
        "ldap://例子.测试",
        "ldap://xn--bcher-kva.ch",
        "ldap://example.com/日本語",
    ])

    # Mixed case
    targets.extend([
        "LDAP://EXAMPLE.COM",
        "Ldap://Example.Com:389",
        "LDAPS://LoCaLhOsT:636",
    ])

    return targets


def generate_hostile_ldaps_targets() -> list[str]:
    """Generate hostile targets for _is_ldaps_target."""
    targets = [
        "", "   ", "ldap://", "ldaps://", "LDAPS://", "LdApS://host",
        "ldap://host", "ldaps://host", "ldaps://host:636",
        "http://host", "https://host", "redis://host",
        "://host", "ldaps:/host", "ldaps:\\host",
    ]
    return targets


def generate_hostile_bind_request_params() -> list[tuple[int, int]]:
    """Generate parameters for _build_bind_request."""
    params = [
        (3, 1), (2, 1), (1, 1), (0, 1), (4, 1), (127, 1), (128, 1),
        (3, 0), (3, -1), (3, 255), (3, 65535), (3, 65536),
    ]
    # Add random
    rng = random.Random(20261127)
    for _ in range(100):
        params.append((rng.randint(0, 255), rng.randint(0, 0xFFFFFFFF)))
    return params


def generate_hostile_root_dse_params() -> list[int]:
    """Generate message_ids for _build_root_dse_search."""
    params = [1, 2, 3, 0, -1, 255, 65535, 65536]
    rng = random.Random(20261128)
    for _ in range(100):
        params.append(rng.randint(0, 0xFFFFFFFF))
    return params


def generate_hostile_ber_inputs() -> list[bytes]:
    """Generate hostile byte sequences for BER readers."""
    inputs = [
        b"",
        b"\x00",
        b"\x30",  # SEQUENCE without length
        b"\x30\x00",  # empty SEQUENCE
        b"\x30\x01\x00",  # SEQUENCE with 1 byte
        b"\x30\x81\x80" + b"\x00" * 128,  # long-form length
        b"\x04\x03abc",  # OCTET STRING
        b"\x02\x01\x01",  # INTEGER
        b"\x01\x01\x00",  # BOOLEAN false
        b"\x01\x01\x01",  # BOOLEAN true
        b"\x0a\x01\x02",  # ENUMERATED
        b"\x31\x00",  # empty SET
        b"\x83\x03abc",  # context-specific [3]
        b"\x87\x0bobjectClass",  # FILTER_TAG_PRESENT
        b"\x60\x03\x02\x01\x03",  # BIND_REQUEST with version 3
        b"\x63\x00",  # SEARCH_REQUEST empty
        b"\x64\x00",  # SEARCH_RESULT_ENTRY empty
        b"\x65\x07\x0a\x01\x00\x04\x00\x04\x00",  # SEARCH_RESULT_DONE
        b"\x77\x00",  # NOTICE_OF_DISCONNECTION
        b"\xff\xff\xff\xff",  # invalid tag
        b"\x80",  # indefinite length (rejected)
        b"\x85\x00\x00\x00\x00\x00",  # long form count > 4 (rejected)
    ]

    # Add random byte sequences
    rng = random.Random(20261129)
    for _ in range(2000):
        length = rng.randint(0, 200)
        inputs.append(bytes(rng.randint(0, 255) for _ in range(length)))

    return inputs


def generate_hostile_ldap_responses() -> list[bytes]:
    """Generate hostile LDAP response buffers for _parse_ldap_response."""
    responses = [
        b"",
        b"\x30\x00",  # empty message
        b"\x02\x01\x01",  # just an integer
        b"\x30\x03\x02\x01\x01",  # messageID only
        b"\x30\x07\x02\x01\x01\x61\x03\x0a\x01\x00\x04\x00\x04\x00",  # valid bind response success
        b"\x30\x07\x02\x01\x01\x61\x03\x0a\x01\x31\x04\x00\x04\x00",  # bind response invalidCredentials (49)
        b"\x30\x07\x02\x01\x01\x65\x03\x0a\x01\x00\x04\x00\x04\x00",  # search result done success
        b"\x30\x10\x02\x01\x01\x64\x0c\x04\x08dc=example\x30\x00",  # search result entry
        b"\x30\x07\x02\x01\x01\x61\x07\x0a\x01\x00\x04\x00\x04\x00\x83\x00",  # with referral
    ]

    # Multiple messages in one buffer
    msg1 = b"\x30\x07\x02\x01\x01\x61\x03\x0a\x01\x00\x04\x00\x04\x00"
    msg2 = b"\x30\x07\x02\x01\x02\x65\x03\x0a\x01\x00\x04\x00\x04\x00"
    responses.append(msg1 + msg2)

    # Add random byte sequences
    rng = random.Random(20261130)
    for _ in range(2000):
        length = rng.randint(0, 500)
        responses.append(bytes(rng.randint(0, 255) for _ in range(length)))

    # Add truncated valid messages
    valid_msg = b"\x30\x07\x02\x01\x01\x61\x03\x0a\x01\x00\x04\x00\x04\x00"
    for cut in range(1, len(valid_msg)):
        responses.append(valid_msg[:cut])

    return responses


def generate_hostile_vendor_versions() -> list[list[str] | None]:
    """Generate hostile vendor version inputs."""
    inputs: list[list[str] | None] = [
        None,
        [],
        [""],
        ["OpenLDAP 2.4.49"],
        ["OpenLDAP 2.6.3"],
        ["OpenLDAP 2.3.43"],
        ["OpenLDAP 1.2.3"],
        ["OpenLDAP 2.4"],
        ["OpenLDAP"],
        ["Not OpenLDAP 2.4.49"],
        ["OpenLDAP 2.4.49", "OpenLDAP 2.5.0"],
        ["2.4.49"],
        ["openldap 2.4.49"],
        ["OPENLDAP 2.4.49"],
        ["OpenLDAP 2.4.49 ", " 2.5.0"],
        ["OpenLDAP 2.4.49\n"],
        ["OpenLDAP \x00 2.4.49"],
    ]
    rng = random.Random(20261201)
    for _ in range(100):
        n = rng.randint(0, 5)
        inputs.append([str(rng.randint(0, 1000)) for _ in range(n)])
    return inputs


def generate_hostile_root_dse_inputs() -> list[Any]:
    """Generate hostile root_dse inputs for _normalize_root_dse."""
    inputs: list[Any] = [
        None,
        {},
        {"vendorName": ["OpenLDAP"]},
        {"vendorName": "OpenLDAP"},  # not a list
        {"vendorName": ["OpenLDAP", 123, None]},  # mixed types
        {"vendorVersion": [1, 2, 3]},  # ints
        {"namingContexts": ["dc=example,dc=com"]},
        {"supportedLDAPVersion": [3, 2, 1]},
        {"supportedSASLMechanisms": ["EXTERNAL", "GSSAPI"]},
        {"supportedControl": ["1.2.840.113556.1.4.319"]},
        {"subschemaSubentry": ["cn=schema"]},
        {"defaultNamingContext": ["dc=example,dc=com"]},
        {"vendorName": [], "vendorVersion": ["2.4.49"]},
        {"": ["empty key"]},
        {"key": ("tuple", "values")},
        "not a dict",
        123,
        [],
        ["list not dict"],
    ]
    return inputs


def generate_hostile_results_for_banner() -> list[dict[str, Any]]:
    """Generate hostile results dicts for _build_banner."""
    results: list[dict[str, Any]] = [
        {},
        {"accessible": False},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": True},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": False},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": True, "root_dse": {}},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": True,
         "root_dse": {"vendorName": ["OpenLDAP"], "vendorVersion": ["2.4.49"],
                      "namingContexts": ["dc=example,dc=com"]}},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": True,
         "root_dse": {"vendor": ["Custom"], "namingContexts": ["dc=test"]}},
        {"accessible": True, "ldap_version": 2, "anonymous_bind": False,
         "root_dse": None},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": True,
         "root_dse": "not a dict"},
        {"accessible": True, "ldap_version": 3, "anonymous_bind": True,
         "root_dse": {"vendorName": "not a list"}},
        {"target": "ldap://example.com", "host": "example.com", "port": 389,
         "accessible": True, "protocol": "LDAP", "ldap_version": 3,
         "anonymous_bind": True, "root_dse": {}},
        {"target": None, "host": None, "port": 389, "accessible": True,
         "ldap_version": 3, "anonymous_bind": True, "root_dse": {}},
    ]
    rng = random.Random(20261202)
    for _ in range(100):
        results.append({
            "accessible": rng.choice([True, False]),
            "ldap_version": rng.randint(0, 10),
            "anonymous_bind": rng.choice([True, False]),
            "root_dse": {str(rng.randint(0, 100)): [str(rng.randint(0, 100))]}
        })
    return results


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
            result[k] = sorted(v) if all(isinstance(x, str) for x in v) else v
        else:
            result[k] = v
    return result


def verify_normalize_target() -> list[tuple[str, str, str]]:
    """Verify _normalize_target against oracle."""
    mismatches = []
    targets = generate_hostile_targets()

    # Add random targets for broader coverage
    rng = random.Random(20261126)
    schemes = ("ldap", "ldaps")
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "2001:db8::1", "::1",
        "host-with-dash.com", "xn--bcher-kva.ch",
    )
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")
    ports = ("", ":389", ":636", ":6379", ":8443", ":8080", ":9999")
    userinfos = ("", "user:", "user:pass", "user@")

    for _ in range(3000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        userinfo = rng.choice(userinfos)

        if userinfo:
            auth = f"{userinfo}@{host}{port}"
        else:
            auth = f"{host}{port}"
        url = f"{scheme}://{auth}{path}"
        targets.append(url)

    for target in targets:
        try:
            our_result = _normalize_target(target)
        except TargetSpecError:
            our_result = None
        except Exception as e:  # noqa: BLE001
            mismatches.append((target, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        try:
            oracle_result = oracle_normalize_target(target)
        except (TargetSpecError, ValueError):
            oracle_result = None
        except Exception as e:  # noqa: BLE001
            mismatches.append((target, str(our_result), f"ORACLE_EXCEPTION: {type(e).__name__}: {e}"))
            continue

        if our_result != oracle_result:
            mismatches.append((target, str(our_result), str(oracle_result)))

    return mismatches


def verify_is_ldaps_target() -> list[tuple[str, str, str]]:
    """Verify _is_ldaps_target against oracle."""
    mismatches = []
    targets = generate_hostile_ldaps_targets()

    for target in targets:
        try:
            our_result = _is_ldaps_target(target)
        except Exception as e:  # noqa: BLE001
            mismatches.append((str(target), f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_is_ldaps_target(target)

        if our_result != oracle_result:
            mismatches.append((str(target), str(our_result), str(oracle_result)))

    return mismatches


def verify_build_bind_request() -> list[tuple[str, str, str]]:
    """Verify _build_bind_request against oracle."""
    mismatches = []
    params = generate_hostile_bind_request_params()

    for version, message_id in params:
        desc = f"version={version}, message_id={message_id}"
        our_exception = None
        try:
            our_result = _build_bind_request(version, message_id)
        except Exception as e:  # noqa: BLE001
            our_exception = e

        oracle_exception = None
        try:
            oracle_result = oracle_build_bind_request(version, message_id)
        except Exception as e:  # noqa: BLE001
            oracle_exception = e

        if our_exception is not None and oracle_exception is not None:
            # Both raised exceptions - check if they're the same type
            if type(our_exception) == type(oracle_exception):
                continue  # Match
            mismatches.append((desc, f"EXCEPTION: {type(our_exception).__name__}: {our_exception}", f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_exception is not None:
            mismatches.append((desc, f"EXCEPTION: {type(our_exception).__name__}: {our_exception}", "ORACLE_OK"))
        elif oracle_exception is not None:
            mismatches.append((desc, str(our_result), f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_result != oracle_result:
            mismatches.append((desc, our_result.hex(), oracle_result.hex()))

    return mismatches


def verify_build_root_dse_search() -> list[tuple[str, str, str]]:
    """Verify _build_root_dse_search against oracle."""
    mismatches = []
    params = generate_hostile_root_dse_params()

    for message_id in params:
        desc = f"message_id={message_id}"
        our_exception = None
        try:
            our_result = _build_root_dse_search(message_id)
        except Exception as e:  # noqa: BLE001
            our_exception = e

        oracle_exception = None
        try:
            oracle_result = oracle_build_root_dse_search(message_id)
        except Exception as e:  # noqa: BLE001
            oracle_exception = e

        if our_exception is not None and oracle_exception is not None:
            if type(our_exception) == type(oracle_exception):
                continue
            mismatches.append((desc, f"EXCEPTION: {type(our_exception).__name__}: {our_exception}", f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_exception is not None:
            mismatches.append((desc, f"EXCEPTION: {type(our_exception).__name__}: {our_exception}", "ORACLE_OK"))
        elif oracle_exception is not None:
            mismatches.append((desc, str(our_result), f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_result != oracle_result:
            mismatches.append((desc, our_result.hex(), oracle_result.hex()))

    return mismatches


def verify_parse_ldap_response() -> list[tuple[str, str, str]]:
    """Verify _parse_ldap_response against oracle."""
    mismatches = []
    responses = generate_hostile_ldap_responses()

    for i, data in enumerate(responses):
        desc = f"response_{i}_{len(data)}_bytes"
        try:
            our_result = _parse_ldap_response(data)
        except Exception as e:  # noqa: BLE001
            mismatches.append((desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_parse_ldap_response(data)

        # Canonicalize for comparison (entries order may vary)
        our_canon = _canonicalize_dict(our_result)
        oracle_canon = _canonicalize_dict(oracle_result)

        if our_canon != oracle_canon:
            mismatches.append((desc, str(our_canon), str(oracle_canon)))

    return mismatches


def verify_assess_ldap_version() -> list[tuple[str, str, str]]:
    """Verify _assess_ldap_version against oracle."""
    mismatches = []
    inputs = generate_hostile_vendor_versions()

    for i, vendor_versions in enumerate(inputs):
        desc = f"vendor_versions_{i}_{str(vendor_versions)[:50]}"
        try:
            our_result = _assess_ldap_version(vendor_versions)
        except Exception as e:  # noqa: BLE001
            mismatches.append((desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_assess_ldap_version(vendor_versions)

        if our_result != oracle_result:
            mismatches.append((desc, str(our_result), str(oracle_result)))

    return mismatches


def verify_normalize_root_dse() -> list[tuple[str, str, str]]:
    """Verify _normalize_root_dse against oracle."""
    mismatches = []
    inputs = generate_hostile_root_dse_inputs()

    for i, root_dse in enumerate(inputs):
        desc = f"root_dse_{i}_{str(root_dse)[:50]}"
        try:
            our_result = _normalize_root_dse(root_dse)
        except Exception as e:  # noqa: BLE001
            mismatches.append((desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_normalize_root_dse(root_dse)

        if our_result != oracle_result:
            mismatches.append((desc, str(our_result), str(oracle_result)))

    return mismatches


def verify_build_banner() -> list[tuple[str, str, str]]:
    """Verify _build_banner against oracle."""
    mismatches = []
    inputs = generate_hostile_results_for_banner()

    for i, results in enumerate(inputs):
        desc = f"results_{i}_{str(results)[:50]}"
        our_exception = None
        try:
            our_result = _build_banner(results)
        except Exception as e:  # noqa: BLE001
            our_exception = e

        oracle_exception = None
        try:
            oracle_result = oracle_build_banner(results)
        except Exception as e:  # noqa: BLE001
            oracle_exception = e

        if our_exception is not None and oracle_exception is not None:
            if type(our_exception) == type(oracle_exception):
                continue
            mismatches.append((desc, f"EXCEPTION: {type(our_exception).__name__}: {our_exception}", f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_exception is not None:
            mismatches.append((desc, f"EXCEPTION: {type(our_exception).__name__}: {our_exception}", "ORACLE_OK"))
        elif oracle_exception is not None:
            mismatches.append((desc, str(our_result), f"ORACLE_EXCEPTION: {type(oracle_exception).__name__}: {oracle_exception}"))
        elif our_result != oracle_result:
            mismatches.append((desc, str(our_result), str(oracle_result)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_normalize_target", verify_normalize_target()),
        ("_is_ldaps_target", verify_is_ldaps_target()),
        ("_build_bind_request", verify_build_bind_request()),
        ("_build_root_dse_search", verify_build_root_dse_search()),
        ("_parse_ldap_response", verify_parse_ldap_response()),
        ("_assess_ldap_version", verify_assess_ldap_version()),
        ("_normalize_root_dse", verify_normalize_root_dse()),
        ("_build_banner", verify_build_banner()),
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
            print(f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())