#!/usr/bin/env python3
"""Independent oracle verification for ethscan.smb pure helpers.

This script verifies the pure helper functions in ethscan.smb against
stdlib oracles over a hostile input matrix.

Functions verified:
- _build_smb1_negotiate_request
- _parse_smb_response
- _normalize_security_flags
- _normalize_security_mode
- _build_banner
- _normalize_target
- _build_smb2_negotiate_request
- _parse_smb2_response
- _parse_preauth_integrity_context
- _parse_encryption_capabilities
- _decode_smb2_capabilities
- _build_smb2_preauth_integrity_context
- _build_smb2_banner

Transport helpers (_send_recv, run_smb, run_smb2) are out of scope.

The oracle re-implements the SMB1/SMB2 wire layouts and the documented
coercion/format helpers using only stdlib, independently of the
implementation. The script runs silently on success, prints mismatches on
failure, and exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any

from ethscan.smb import (
    DEFAULT_DIALECTS,
    DEFAULT_SMB2_DIALECTS,
    SMB1_MAGIC,
    SMB2_MAGIC,
    SMB_COM_NEGOTIATE,
    _build_banner,
    _build_smb1_negotiate_request,
    _build_smb2_banner,
    _build_smb2_negotiate_request,
    _build_smb2_preauth_integrity_context,
    _decode_smb2_capabilities,
    _normalize_security_flags,
    _normalize_security_mode,
    _normalize_target,
    _parse_preauth_integrity_context,
    _parse_encryption_capabilities,
    _parse_smb2_response,
    _parse_smb_response,
)

SMB1_HEADER_LEN = 32
SMB2_HEADER_LEN = 64
SMB2_NEGOTIATE_BODY_LEN = 64

SMB2_DIALECT_002 = 0x0202
SMB2_DIALECT_311 = 0x0311

SMB2_SIGNING_ENABLED = 0x0001
SMB2_SIGNING_REQUIRED = 0x0002

SMB2_CAP_DFS = 0x00000001
SMB2_CAP_LEASING = 0x00000002
SMB2_CAP_LARGE_MTU = 0x00000004
SMB2_CAP_MULTI_CHANNEL = 0x00000008
SMB2_CAP_PERSISTENT_HANDLES = 0x00000010
SMB2_CAP_DIRECTORY_LEASING = 0x00000020
SMB2_CAP_ENCRYPTION = 0x00000040

SMB2_PREAUTH_INTEGRITY = 0x0001
SMB2_ENCRYPTION_CAP = 0x0002

SMB2_HASH_SHA512 = 0x0001
SMB2_HASH_SHA256 = 0x0002

SMB2_CIPHER_AES128_CCM = 0x0001
SMB2_CIPHER_AES128_GCM = 0x0002

SMB1_SECURITY_USER = 0x01
SMB1_SECURITY_CHALLENGE_RESPONSE = 0x02
SMB1_SECURITY_SIGNING_ENABLED = 0x04
SMB1_SECURITY_SIGNING_REQUIRED = 0x08

_SMB2_DIALECT_NAMES: dict[int, str] = {
    SMB2_DIALECT_002: "SMB 2.0.2",
    0x0210: "SMB 2.1",
    0x0300: "SMB 3.0",
    0x0302: "SMB 3.0.2",
    SMB2_DIALECT_311: "SMB 3.1.1",
    0x02FF: "SMB 2.x (wildcard)",
}

_SMB2_CAPABILITY_FLAGS: list[tuple[int, str]] = [
    (SMB2_CAP_DFS, "dfs"),
    (SMB2_CAP_LEASING, "leasing"),
    (SMB2_CAP_LARGE_MTU, "large_mtu"),
    (SMB2_CAP_MULTI_CHANNEL, "multi_channel"),
    (SMB2_CAP_PERSISTENT_HANDLES, "persistent_handles"),
    (SMB2_CAP_DIRECTORY_LEASING, "directory_leasing"),
    (SMB2_CAP_ENCRYPTION, "encryption"),
]

_SMB2_NEGOTIATE_CONTEXT_NAMES: dict[int, str] = {
    SMB2_PREAUTH_INTEGRITY: "preauth_integrity",
    SMB2_ENCRYPTION_CAP: "encryption",
}

_SMB2_HASH_ALGORITHM_NAMES: dict[int, str] = {
    SMB2_HASH_SHA512: "SHA-512",
    SMB2_HASH_SHA256: "SHA-256",
}

_SMB2_CIPHER_NAMES: dict[int, str] = {
    SMB2_CIPHER_AES128_CCM: "AES-128-CCM",
    SMB2_CIPHER_AES128_GCM: "AES-128-GCM",
}

# ──────────────────────────────────────────────────────────────────────────────
# Oracles using stdlib only (struct / manual byte walking)
# ──────────────────────────────────────────────────────────────────────────────


def oracle_build_smb1_negotiate_request(dialects: tuple[str, ...]) -> bytes:
    """Encode an SMB1 SMB_COM_NEGOTIATE request from scratch."""
    buf = bytearray()
    buf += SMB1_MAGIC
    buf += struct.pack("<B", SMB_COM_NEGOTIATE)
    buf += struct.pack("<I", 0)
    buf += struct.pack("<B", 0)
    buf += struct.pack("<H", 0x0001)
    buf += struct.pack("<H", 0)
    buf += b"\x00" * 8
    buf += struct.pack("<H", 0)
    buf += struct.pack("<H", 0)
    buf += struct.pack("<H", 0)
    buf += struct.pack("<H", 0)
    buf += struct.pack("<H", 0)
    buf += struct.pack("<B", 0)
    dialect_blob = b"".join(
        b"\x02" + d.encode("ascii", "replace") + b"\x00" for d in dialects
    )
    buf += struct.pack("<H", len(dialect_blob))
    buf += dialect_blob
    return bytes(buf)


def oracle_make_smb1_response(
    dialect_index: int = 0,
    security_mode: int = 0x01,
    data_section: bytes = b"",
    word_count: int = 0x11,
) -> bytes:
    """Build a raw SMB1 SMB_COM_NEGOTIATE response (independent layout)."""
    header = SMB1_MAGIC + bytes([SMB_COM_NEGOTIATE]) + b"\x00" * 27
    params = (
        struct.pack("<H", dialect_index)
        + bytes([security_mode])
        + b"\x00" * (word_count * 2 - 3)
    )
    return (
        header
        + bytes([word_count])
        + params
        + struct.pack("<H", len(data_section))
        + data_section
    )


def oracle_parse_smb_response(data: bytes | None, dialects: tuple[str, ...]) -> dict[str, Any]:
    """Oracle for _parse_smb_response: manual walk of the SMB1 response bytes."""
    result: dict[str, Any] = {
        "protocol": None,
        "command": None,
        "status": None,
        "dialect": None,
        "dialect_index": None,
        "security_mode": 0,
        "security_flags": [],
        "user_security": False,
        "challenge_response": False,
        "signing_enabled": False,
        "signing_required": False,
        "challenge": None,
        "raw_preview": "",
        "error": None,
    }

    if not data:
        result["error"] = "no response received"
        return result

    result["raw_preview"] = data[:48].hex()

    if len(data) < SMB1_HEADER_LEN + 1:
        result["error"] = "response too short to be an SMB1 message"
        return result

    signature = data[0:4]
    if signature == SMB2_MAGIC:
        result["protocol"] = "SMB2"
        result["error"] = "SMB2 response received for an SMB1 negotiate (not decoded)"
        return result
    if signature != SMB1_MAGIC:
        result["error"] = "response is not an SMB message"
        return result

    result["protocol"] = "SMB1"
    result["command"] = data[4]
    result["status"] = struct.unpack("<I", data[5:9])[0]

    word_count = data[SMB1_HEADER_LEN]
    params_len = word_count * 2
    if word_count < 1 or SMB1_HEADER_LEN + 1 + params_len + 2 > len(data):
        result["error"] = "truncated negotiate response parameters"
        return result

    dialect_index = struct.unpack("<H", data[33:35])[0]
    result["dialect_index"] = dialect_index
    if dialect_index == 0xFFFF:
        result["dialect"] = "(no common dialect)"
    elif dialect_index < len(dialects):
        result["dialect"] = dialects[dialect_index]
    else:
        result["dialect"] = f"unknown (index {dialect_index})"

    security_mode = data[35]
    result["security_mode"] = security_mode
    flags: list[str] = []
    if security_mode & SMB1_SECURITY_USER:
        result["user_security"] = True
        flags.append("user_security")
    if security_mode & SMB1_SECURITY_CHALLENGE_RESPONSE:
        result["challenge_response"] = True
        flags.append("challenge_response")
    if security_mode & SMB1_SECURITY_SIGNING_ENABLED:
        result["signing_enabled"] = True
        flags.append("signing_enabled")
    if security_mode & SMB1_SECURITY_SIGNING_REQUIRED:
        result["signing_required"] = True
        flags.append("signing_required")
    result["security_flags"] = flags

    bytecount_off = SMB1_HEADER_LEN + 1 + params_len
    bytecount = struct.unpack("<H", data[bytecount_off:bytecount_off + 2])[0]
    data_start = bytecount_off + 2
    blob = data[data_start:data_start + bytecount]
    if len(blob) >= 8:
        result["challenge"] = blob[:8].hex()

    return result


def oracle_normalize_security_flags(flags: Any) -> list[str]:
    """Oracle for _normalize_security_flags."""
    if not isinstance(flags, (list, tuple)):
        return []
    return [str(item) for item in flags]


def oracle_normalize_security_mode(mode: Any) -> int:
    """Oracle for _normalize_security_mode."""
    if isinstance(mode, bool):
        return int(mode)
    if isinstance(mode, int):
        return mode
    return 0


def oracle_build_banner(parsed: dict[str, Any]) -> str | None:
    """Oracle for _build_banner."""
    if parsed.get("protocol") != "SMB1":
        return None
    dialect = parsed.get("dialect")
    if dialect == "(no common dialect)":
        return "SMB1 endpoint responded; no common dialect agreed"

    if parsed.get("signing_required"):
        signing = "required"
    elif parsed.get("signing_enabled"):
        signing = "enabled"
    else:
        signing = "disabled"
    auth = "challenge-response" if parsed.get("challenge_response") else "plaintext"

    parts = [
        f"dialect={dialect}",
        f"signing={signing}",
        f"auth={auth}",
    ]
    if parsed.get("challenge"):
        parts.append("challenge present")
    return "SMB1 negotiate OK; " + ", ".join(parts)


def oracle_normalize_target(target: str) -> tuple[str, int]:
    """Oracle for _normalize_target using urllib.parse only.

    Mirrors the documented layout: bare host, host:port, smb:// URLs,
    bracketed IPv6, default port 445. Raises ValueError on unusable targets.
    """
    from urllib.parse import urlsplit

    normalized = (target or "").strip()
    host: str | None = None
    port: int | None = None

    if "://" in normalized:
        parsed = urlsplit(normalized)
        host = (parsed.hostname or "").strip()
        if parsed.port is not None:
            port = parsed.port
    else:
        host = normalized
        if host and host.startswith("["):
            close = host.find("]")
            if close > 0:
                maybe_port = host[close + 1:]
                if maybe_port.startswith(":"):
                    port = int(maybe_port[1:])
                host = host[1:close]
        elif host and host.count(":") == 1 and "]" not in host:
            base, _, rest = host.rpartition(":")
            host = base
            port = int(rest)

    if not host:
        raise ValueError(f"Could not parse host from target {target!r}")

    return host, port if port is not None else 445


def oracle_build_smb2_preauth_integrity_context(salt: bytes) -> bytes:
    """Oracle for _build_smb2_preauth_integrity_context."""
    data = bytearray()
    data += struct.pack("<H", 1)
    data += struct.pack("<H", len(salt))
    data += struct.pack("<H", SMB2_HASH_SHA512)
    data += salt
    body = bytearray()
    body += struct.pack("<H", SMB2_PREAUTH_INTEGRITY)
    body += struct.pack("<H", len(data))
    body += b"\x00" * 4
    body += data
    return bytes(body)


def oracle_build_smb2_negotiate_request(
    dialects: tuple[int, ...],
    security_mode: int,
    capabilities: int,
    client_guid: bytes,
    preauth_salt: bytes | None,
) -> bytes:
    """Oracle for _build_smb2_negotiate_request (deterministic salt handling)."""
    dialect_list = list(dialects)
    dialect_count = len(dialect_list)
    needs_preauth = SMB2_DIALECT_311 in dialect_list

    buf = bytearray()
    buf += SMB2_MAGIC
    buf += struct.pack("<H", 64)
    buf += struct.pack("<H", 0)
    buf += b"\x00\x00\x00\x00"
    buf += struct.pack("<H", 0)
    buf += struct.pack("<H", 0)
    buf += struct.pack("<I", 0)
    buf += struct.pack("<I", 0)
    buf += struct.pack("<Q", 0)
    buf += b"\x00" * 4
    buf += b"\x00" * 4
    buf += b"\x00" * 8
    buf += b"\x00" * 16
    assert len(buf) == SMB2_HEADER_LEN

    body = bytearray()
    body += struct.pack("<H", 36)
    body += struct.pack("<H", dialect_count)
    body += struct.pack("<H", security_mode)
    body += b"\x00\x00"
    body += struct.pack("<I", capabilities)
    body += client_guid
    ctx_field_off = len(body)
    body += b"\x00" * 8
    body += b"".join(struct.pack("<H", d) for d in dialect_list)

    dialects_end = len(buf) + len(body)
    pad = (8 - (dialects_end % 8)) % 8
    body += b"\x00" * pad

    if needs_preauth:
        salt = preauth_salt if preauth_salt is not None else b"\x00" * 32
        context_data = oracle_build_smb2_preauth_integrity_context(salt)
        context_offset = dialects_end + pad
        body[ctx_field_off:ctx_field_off + 4] = struct.pack("<I", context_offset)
        body[ctx_field_off + 4:ctx_field_off + 6] = struct.pack("<H", 1)
        body[ctx_field_off + 6:ctx_field_off + 8] = b"\x00\x00"
        body += context_data
        body += b"\x00" * ((8 - (len(context_data) % 8)) % 8)

    buf += body
    return bytes(buf)


def oracle_parse_preauth_integrity_context(ctx_data: bytes) -> dict[str, Any]:
    """Oracle for _parse_preauth_integrity_context."""
    if len(ctx_data) < 4:
        return {}
    hash_count = struct.unpack("<H", ctx_data[0:2])[0]
    salt_length = struct.unpack("<H", ctx_data[2:4])[0]
    algos: list[Any] = []
    off = 4
    available = (len(ctx_data) - 4) // 2
    for _ in range(min(hash_count, available)):
        algos.append(
            _SMB2_HASH_ALGORITHM_NAMES.get(
                struct.unpack("<H", ctx_data[off:off + 2])[0]
            )
        )
        off += 2
    return {"hash_algorithms": algos, "salt_length": salt_length}


def oracle_parse_encryption_capabilities(ctx_data: bytes) -> dict[str, Any]:
    """Oracle for _parse_encryption_capabilities."""
    if len(ctx_data) < 2:
        return {}
    cipher_count = struct.unpack("<H", ctx_data[0:2])[0]
    ciphers: list[Any] = []
    off = 2
    available = (len(ctx_data) - 2) // 2
    for _ in range(min(cipher_count, available)):
        ciphers.append(
            _SMB2_CIPHER_NAMES.get(
                struct.unpack("<H", ctx_data[off:off + 2])[0]
            )
        )
        off += 2
    return {"ciphers": ciphers}


def oracle_parse_smb2_negotiate_contexts(data: bytes, ctx_offset: int) -> list[dict[str, Any]]:
    """Oracle for _parse_smb2_negotiate_contexts."""
    contexts: list[dict[str, Any]] = []
    pos = ctx_offset
    while pos + 8 <= len(data):
        ctx_type = struct.unpack("<H", data[pos:pos + 2])[0]
        data_len = struct.unpack("<H", data[pos + 2:pos + 4])[0]
        ctx_data = data[pos + 8:pos + 8 + data_len]
        entry: dict[str, Any] = {
            "type": ctx_type,
            "type_name": _SMB2_NEGOTIATE_CONTEXT_NAMES.get(ctx_type),
            "detail": None,
        }
        if ctx_type == SMB2_PREAUTH_INTEGRITY:
            entry["detail"] = oracle_parse_preauth_integrity_context(ctx_data)
        elif ctx_type == SMB2_ENCRYPTION_CAP:
            entry["detail"] = oracle_parse_encryption_capabilities(ctx_data)
        contexts.append(entry)
        pos += 8 + data_len
        pos += (8 - (data_len % 8)) % 8
    return contexts


def oracle_decode_smb2_capabilities(capabilities: int) -> list[str]:
    """Oracle for _decode_smb2_capabilities."""
    return [name for bit, name in _SMB2_CAPABILITY_FLAGS if capabilities & bit]


def oracle_make_smb2_response(
    dialect_revision: int = 0x0311,
    security_mode: int = SMB2_SIGNING_ENABLED,
    capabilities: int = 0,
    server_guid: bytes = b"\x11" * 16,
    negotiate_context_count: int = 0,
    negotiate_context_offset: int = 0,
    contexts: bytes = b"",
) -> bytes:
    """Build a well-formed SMB2 NEGOTIATE response (independent layout)."""
    body = bytearray()
    body += struct.pack("<H", 65)
    body += struct.pack("<H", security_mode)
    body += struct.pack("<H", dialect_revision)
    body += struct.pack("<H", negotiate_context_count)
    body += server_guid
    body += struct.pack("<I", capabilities)
    body += struct.pack("<I", 1048576)
    body += struct.pack("<I", 1048576)
    body += struct.pack("<I", 1048576)
    body += b"\x00" * 8
    body += b"\x00" * 8
    body += b"\x00" * 4
    body += struct.pack("<I", negotiate_context_offset)
    assert len(body) == SMB2_NEGOTIATE_BODY_LEN
    header = bytearray()
    header += SMB2_MAGIC
    header += struct.pack("<H", 64)
    header += struct.pack("<H", 0)
    header += b"\x00\x00\x00\x00"
    header += struct.pack("<H", 0)
    header += struct.pack("<H", 0)
    header += struct.pack("<I", 0)
    header += struct.pack("<I", 0)
    header += struct.pack("<Q", 0)
    header += b"\x00" * 4
    header += b"\x00" * 4
    header += b"\x00" * 8
    header += b"\x00" * 16
    assert len(header) == SMB2_HEADER_LEN
    return bytes(header) + bytes(body) + contexts


def oracle_parse_smb2_response(data: bytes | None, dialects: tuple[int, ...]) -> dict[str, Any]:
    """Oracle for _parse_smb2_response: manual walk of the SMB2 response bytes."""
    result: dict[str, Any] = {
        "protocol": None,
        "command": None,
        "status": None,
        "structure_size": None,
        "security_mode": 0,
        "signing_enabled": False,
        "signing_required": False,
        "dialect_revision": None,
        "dialect": None,
        "server_guid": None,
        "capabilities": 0,
        "capability_flags": [],
        "max_transact_size": None,
        "max_read_size": None,
        "max_write_size": None,
        "negotiate_context_count": 0,
        "negotiate_contexts": [],
        "raw_preview": "",
        "error": None,
    }

    if not data:
        result["error"] = "no response received"
        return result

    result["raw_preview"] = data[:48].hex()

    if len(data) < SMB2_HEADER_LEN + SMB2_NEGOTIATE_BODY_LEN:
        result["error"] = "response too short to be an SMB2 message"
        return result

    signature = data[0:4]
    if signature == SMB1_MAGIC:
        result["error"] = "SMB1 response received for an SMB2 negotiate (not decoded)"
        return result
    if signature != SMB2_MAGIC:
        result["error"] = "response is not an SMB2 message"
        return result

    result["protocol"] = "SMB2"
    result["command"] = struct.unpack("<H", data[12:14])[0]
    result["status"] = struct.unpack("<I", data[8:12])[0]

    body = data[SMB2_HEADER_LEN:]
    structure_size = struct.unpack("<H", body[0:2])[0]
    result["structure_size"] = structure_size
    if structure_size != 65:
        result["error"] = f"unexpected SMB2 negotiate structure size {structure_size}"
        return result

    security_mode = struct.unpack("<H", body[2:4])[0]
    result["security_mode"] = security_mode
    result["signing_enabled"] = bool(security_mode & SMB2_SIGNING_ENABLED)
    result["signing_required"] = bool(security_mode & SMB2_SIGNING_REQUIRED)

    dialect_revision = struct.unpack("<H", body[4:6])[0]
    result["dialect_revision"] = dialect_revision
    result["dialect"] = _SMB2_DIALECT_NAMES.get(
        dialect_revision, f"unknown (0x{dialect_revision:04x})"
    )

    result["server_guid"] = body[8:24].hex()

    capabilities = struct.unpack("<I", body[24:28])[0]
    result["capabilities"] = capabilities
    result["capability_flags"] = oracle_decode_smb2_capabilities(capabilities)

    result["max_transact_size"] = struct.unpack("<I", body[28:32])[0]
    result["max_read_size"] = struct.unpack("<I", body[32:36])[0]
    result["max_write_size"] = struct.unpack("<I", body[36:40])[0]

    neg_ctx_count = struct.unpack("<H", body[6:8])[0]
    result["negotiate_context_count"] = neg_ctx_count
    neg_ctx_off = struct.unpack("<I", body[60:64])[0]
    if neg_ctx_off and neg_ctx_count and neg_ctx_off + 8 <= len(data):
        result["negotiate_contexts"] = oracle_parse_smb2_negotiate_contexts(data, neg_ctx_off)

    return result


def oracle_build_smb2_banner(parsed: dict[str, Any]) -> str | None:
    """Oracle for _build_smb2_banner."""
    if parsed.get("protocol") != "SMB2":
        return None
    dialect = parsed.get("dialect") or "unknown"
    parts = [f"dialect={dialect}"]
    if parsed.get("signing_required"):
        signing = "required"
    elif parsed.get("signing_enabled"):
        signing = "enabled"
    else:
        signing = "disabled"
    parts.append(f"signing={signing}")
    caps = parsed.get("capability_flags") or []
    if caps:
        parts.append("caps=" + ",".join(caps))
    if parsed.get("server_guid"):
        parts.append("guid present")
    return "SMB2 negotiate OK; " + ", ".join(parts)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

SMB1_RESPONSE_TEMPLATE = oracle_make_smb1_response(
    0, 0x09, b"\x11\x22\x33\x44\x55\x66\x77\x88"
)


def generate_smb1_response_inputs() -> list[tuple[bytes, str, bool]]:
    cases: list[tuple[bytes, str, bool]] = []

    def add(data: bytes, desc: str, well_formed: bool) -> None:
        cases.append((data, desc, well_formed))

    add(SMB1_RESPONSE_TEMPLATE, "well_formed_full_flags", True)
    add(oracle_make_smb1_response(0xFFFF, 0x01, b"\x00" * 8), "no_common_dialect", True)
    add(oracle_make_smb1_response(9, 0x03, b"\xaa" * 8), "unknown_dialect_index", True)
    add(oracle_make_smb1_response(0, 0x01, b"\x00" * 4), "short_challenge_section", True)
    add(oracle_make_smb1_response(0, 0x01, b""), "empty_data_section", True)
    add(oracle_make_smb1_response(0, 0x0F, b"\x00" * 8), "all_security_flags", True)

    add(SMB2_MAGIC + b"\x00" * 40, "smb2_magic_tolerated", False)
    add(b"HTTP/1.1 200 OK\r\n" + b"x" * 40, "non_smb_magic", False)
    add(b"", "empty", False)
    add(b"\xffSMB\x72\x00\x00", "too_short_header", False)

    payload = SMB1_MAGIC + bytes([SMB_COM_NEGOTIATE]) + b"\x00" * 27
    payload += bytes([0x11]) + b"\x00" * 4
    add(payload, "truncated_parameters", False)

    full = SMB1_RESPONSE_TEMPLATE
    for cut in range(1, len(full)):
        add(full[:cut], f"truncated_cut_{cut}", False)

    for length in range(0, 41):
        add(b"\x00" * length, f"short_zeros_{length}", False)

    rng = random.Random(20261218)
    for _ in range(300):
        length = rng.randint(0, 200)
        add(bytes(rng.randint(0, 255) for _ in range(length)), f"random_bytes_{length}", False)

    add(b"\xff" * 64, "all_ff_64", False)
    add(b"\xff" * 300, "all_ff_300", False)
    add(b"\x00" * 300, "all_zero_300", False)
    add(bytes([0, 1, 9, 10, 13, 31, 127]) * 10, "control_chars", False)
    add(bytes([0x80, 0x81, 0xFE, 0xFF]) * 20, "high_bytes", False)
    add(full + b"\x00" * 50, "well_formed_plus_garbage", False)
    add(full + full, "two_concatenated_packets", False)

    return cases


def generate_smb2_response_inputs() -> list[tuple[bytes, str, bool]]:
    cases: list[tuple[bytes, str, bool]] = []

    def add(data: bytes, desc: str, well_formed: bool) -> None:
        cases.append((data, desc, well_formed))

    preauth_ctx = (
        struct.pack("<H", SMB2_PREAUTH_INTEGRITY)
        + struct.pack("<H", 42)
        + b"\x00" * 4
        + struct.pack("<H", 1)
        + struct.pack("<H", 32)
        + struct.pack("<H", SMB2_HASH_SHA512)
        + b"\xab" * 32
        + b"\x00" * 2
    )
    enc_ctx = (
        struct.pack("<H", SMB2_ENCRYPTION_CAP)
        + struct.pack("<H", 12)
        + b"\x00" * 4
        + struct.pack("<H", 2)
        + struct.pack("<H", SMB2_CIPHER_AES128_CCM)
        + struct.pack("<H", SMB2_CIPHER_AES128_GCM)
        + b"\x00" * 2
    )
    add(
        oracle_make_smb2_response(
            negotiate_context_count=2,
            negotiate_context_offset=128,
            contexts=preauth_ctx + enc_ctx,
        ),
        "well_formed_with_contexts",
        True,
    )
    add(
        oracle_make_smb2_response(0x0311, SMB2_SIGNING_ENABLED | SMB2_SIGNING_REQUIRED, 0x43),
        "well_formed_signing_required_caps",
        True,
    )
    add(
        oracle_make_smb2_response(0x0202, 0, 0),
        "well_formed_smb202_no_flags",
        True,
    )
    add(
        oracle_make_smb2_response(0x0311, 0, 0, b"\x22" * 16, 0, 0, b""),
        "well_formed_no_contexts",
        True,
    )
    add(oracle_make_smb2_response(structure_size_override:=64), "wrong_structure_size", False)  # type: ignore[arg-type]

    add(SMB1_MAGIC + b"\x00" * 100, "smb1_magic_tolerated", False)
    add(b"NotSMB2!!!!!!" + b"\x00" * 100, "non_smb2_magic", False)
    add(b"", "empty", False)
    add(b"\xfeSMB" + b"\x00" * 63, "too_short", False)

    full = oracle_make_smb2_response(
        negotiate_context_count=1, negotiate_context_offset=128, contexts=preauth_ctx
    )
    for cut in range(1, len(full)):
        add(full[:cut], f"truncated_cut_{cut}", False)

    for length in range(0, 41):
        add(b"\x00" * length, f"short_zeros_{length}", False)

    rng = random.Random(20261219)
    for _ in range(200):
        length = rng.randint(0, 200)
        add(bytes(rng.randint(0, 255) for _ in range(length)), f"random_bytes_{length}", False)

    add(b"\xff" * 128, "all_ff_128", False)
    add(b"\x00" * 128, "all_zero_128", False)
    add(bytes([0, 1, 9, 10, 13, 31, 127]) * 10, "control_chars", False)

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _diff(label: str, ours: Any, expected: Any) -> tuple[str, str, str] | None:
    if ours != expected:
        return (label, repr(ours), repr(expected))
    return None


def verify_build_smb1_negotiate_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    dialect_sets = [
        DEFAULT_DIALECTS,
        ("NT LM 0.12",),
        ("Samba", "CorePlus"),
        (),
        ("NT LM 0.12", "Samba", "Core", "CorePlus"),
        ("NT LM 0.12\xff", "Samba"),
        ("Core",),
    ]
    for dialects in dialect_sets:
        label = f"_build_smb1_negotiate_request({dialects!r})"
        ours = _build_smb1_negotiate_request(dialects)
        expected = oracle_build_smb1_negotiate_request(dialects)
        if not isinstance(ours, bytes):
            mismatches.append((label, f"NON_BYTES {type(ours).__name__}", "bytes"))
            continue
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
        # Structural invariants independent of dialect content.
        if not ours.startswith(SMB1_MAGIC):
            mismatches.append((label, "bad magic", SMB1_MAGIC.decode("latin1")))
        if ours[4] != SMB_COM_NEGOTIATE:
            mismatches.append((label, f"command={ours[4]}", f"{SMB_COM_NEGOTIATE}"))
        if ours[32] != 0:
            mismatches.append((label, f"WordCount={ours[32]}", "0"))
        blob = ours[35:]
        if struct.unpack("<H", ours[33:35])[0] != len(blob):
            mismatches.append((label, "ByteCount != blob length", "equal"))
        if len(ours) != 35 + len(blob):
            mismatches.append((label, f"len={len(ours)}", f"35+blob={35 + len(blob)}"))
    return mismatches


def verify_parse_smb_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []

    for data, desc, well_formed in generate_smb1_response_inputs():
        label = f"_parse_smb_response({desc})"
        try:
            ours = _parse_smb_response(data, DEFAULT_DIALECTS)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        if ours.get("raw_preview") != data[:48].hex():
            mismatches.append(
                (label, f"raw_preview={ours.get('raw_preview')!r}", f"expected {data[:48].hex()!r}")
            )
        if not well_formed:
            continue
        expected = oracle_parse_smb_response(data, DEFAULT_DIALECTS)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)

    return mismatches


def verify_normalize_security_flags() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[Any, list[str]]] = [
        (None, []),
        (1, []),
        (0, []),
        ("user_security", []),
        ("signing_enabled", []),
        (3.14, []),
        (True, []),
        (False, []),
        ([], []),
        ((), []),
        (["user_security", "signing_enabled"], ["user_security", "signing_enabled"]),
        (("user_security",), ["user_security"]),
        ([None, 1, 2.5], ["None", "1", "2.5"]),
        ([1], ["1"]),
        ([[]], ["[]"]),
        (b"\x01\x02", []),
        ({"dfs": 1}, []),
    ]
    for flags, expected in matrix:
        label = f"_normalize_security_flags({flags!r})"
        ours = _normalize_security_flags(flags)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_normalize_security_mode() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[Any, int]] = [
        (None, 0),
        (0, 0),
        (5, 5),
        (0x0F, 15),
        (0xFFFF, 65535),
        (True, 1),
        (False, 0),
        (3.14, 0),
        ("5", 0),
        ([], 0),
        ({}, 0),
        (object(), 0),
        (-1, -1),
        (2**40, 2**40),
    ]
    for mode, expected in matrix:
        label = f"_normalize_security_mode({mode!r})"
        ours = _normalize_security_mode(mode)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_build_banner() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[dict[str, Any], str | None]] = [
        ({"protocol": "SMB2"}, None),
        ({}, None),
        ({"protocol": "SMB1"}, "SMB1 negotiate OK; dialect=None, signing=disabled, auth=plaintext"),
        (
            {"protocol": "SMB1", "dialect": "(no common dialect)"},
            "SMB1 endpoint responded; no common dialect agreed",
        ),
        (
            {"protocol": "SMB1", "dialect": "NT LM 0.12", "signing_enabled": True},
            "SMB1 negotiate OK; dialect=NT LM 0.12, signing=enabled, auth=plaintext",
        ),
        (
            {
                "protocol": "SMB1",
                "dialect": "NT LM 0.12",
                "signing_required": True,
                "challenge_response": True,
                "challenge": "deadbeef",
            },
            "SMB1 negotiate OK; dialect=NT LM 0.12, signing=required, auth=challenge-response, challenge present",
        ),
        (
            {
                "protocol": "SMB1",
                "dialect": "Samba",
                "signing_enabled": True,
                "challenge_response": False,
            },
            "SMB1 negotiate OK; dialect=Samba, signing=enabled, auth=plaintext",
        ),
        (
            {
                "protocol": "SMB1",
                "dialect": "CorePlus",
                "signing_required": True,
            },
            "SMB1 negotiate OK; dialect=CorePlus, signing=required, auth=plaintext",
        ),
    ]
    for parsed, expected in matrix:
        label = f"_build_banner({parsed!r})"
        ours = _build_banner(parsed)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_normalize_target() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    valid: list[tuple[str, tuple[str, int]]] = [
        ("192.168.1.100", ("192.168.1.100", 445)),
        ("192.168.1.100:139", ("192.168.1.100", 139)),
        ("smb://192.168.1.100", ("192.168.1.100", 445)),
        ("smb://192.168.1.100:4455", ("192.168.1.100", 4455)),
        ("SMB://10.0.0.1:445", ("10.0.0.1", 445)),
        ("http://10.0.0.1", ("10.0.0.1", 445)),
        ("[::1]:445", ("::1", 445)),
        ("[::1]", ("::1", 445)),
        ("::1", ("::1", 445)),
        ("  10.0.0.1:80  ", ("10.0.0.1", 80)),
        ("10.0.0.1:80:90", ("10.0.0.1:80:90", 445)),
    ]
    invalid: list[str] = [
        "",
        "   ",
        "https://",
        "://",
        "://no-host",
        ":6379",
        "192.168.1.1:notaport",
        "192.168.1.1:70000",
        "redis://",
    ]
    for target, expected in valid:
        label = f"_normalize_target({target!r})"
        try:
            ours = _normalize_target(target)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}: {exc}", "NO_EXCEPTION"))
            continue
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    for target in invalid:
        label = f"_normalize_target({target!r}) [expect ValueError]"
        try:
            ours = _normalize_target(target)
        except ValueError:
            continue
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"WRONG_EXCEPTION {type(exc).__name__}", "ValueError"))
            continue
        mismatches.append((label, f"NO_RAISE {ours!r}", "ValueError"))
    return mismatches


def verify_build_smb2_negotiate_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    salt = b"\xab" * 32
    cases = [
        (
            DEFAULT_SMB2_DIALECTS,
            SMB2_SIGNING_ENABLED,
            0,
            b"\x00" * 16,
            salt,
            "defaults_with_fixed_salt",
        ),
        (
            (SMB2_DIALECT_311,),
            SMB2_SIGNING_ENABLED | SMB2_SIGNING_REQUIRED,
            SMB2_CAP_DFS | SMB2_CAP_ENCRYPTION,
            b"\x11" * 16,
            salt,
            "smb311_flags_caps",
        ),
        (
            (SMB2_DIALECT_002,),
            0,
            0,
            b"\x22" * 16,
            salt,
            "smb202_plain",
        ),
        ((), 0, 0, b"\x33" * 16, salt, "empty_dialects"),
        (
            (0x02FF, SMB2_DIALECT_311),
            1,
            SMB2_CAP_MULTI_CHANNEL,
            b"\x44" * 16,
            salt,
            "wildcard_plus_311",
        ),
    ]
    for dialects, security_mode, capabilities, client_guid, presalt, desc in cases:
        label = f"_build_smb2_negotiate_request({desc})"
        ours = _build_smb2_negotiate_request(
            dialects, security_mode, capabilities, client_guid, presalt
        )
        expected = oracle_build_smb2_negotiate_request(
            dialects, security_mode, capabilities, client_guid, presalt
        )
        if not isinstance(ours, bytes):
            mismatches.append((label, f"NON_BYTES {type(ours).__name__}", "bytes"))
            continue
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
        if not ours.startswith(SMB2_MAGIC):
            mismatches.append((label, "bad magic", SMB2_MAGIC.decode("latin1")))
        if len(ours) < SMB2_HEADER_LEN:
            mismatches.append((label, f"len={len(ours)}", f">={SMB2_HEADER_LEN}"))

    # Random salt path: structural invariants only, no byte comparison.
    rng = random.Random(20261220)
    for _ in range(50):
        dialects = tuple(
            rng.choice(
                [
                    SMB2_DIALECT_002,
                    0x0210,
                    0x0300,
                    0x0302,
                    SMB2_DIALECT_311,
                    0x02FF,
                ]
            )
            for _ in range(rng.randint(0, 6))
        )
        label = f"_build_smb2_negotiate_request(random_salt:{dialects!r})"
        ours = _build_smb2_negotiate_request(dialects, 1, 0, b"\x00" * 16, None)
        if not ours.startswith(SMB2_MAGIC):
            mismatches.append((label, "bad magic", SMB2_MAGIC.decode("latin1")))
        if len(ours) < SMB2_HEADER_LEN + SMB2_NEGOTIATE_BODY_LEN:
            mismatches.append((label, "too short", "header+body"))
        body_start = SMB2_HEADER_LEN
        if struct.unpack("<H", ours[body_start:body_start + 2])[0] != 36:
            mismatches.append((label, "body StructureSize != 36", "36"))
        dialect_count = struct.unpack("<H", ours[body_start + 2:body_start + 4])[0]
        if dialect_count != len(dialects):
            mismatches.append((label, f"DialectCount={dialect_count}", f"{len(dialects)}"))
        dialect_blob = b"".join(struct.pack("<H", d) for d in dialects)
        blob_start = body_start + 36
        ours_dialects = ours[blob_start:blob_start + 2 * len(dialects)]
        if ours_dialects != dialect_blob:
            mismatches.append((label, "dialect list bytes mismatch", dialect_blob.hex()))
        needs_preauth = SMB2_DIALECT_311 in dialects
        # NegotiateContextOffset/Count/Reserved2 at body offset 28.
        ctx_off = struct.unpack("<I", ours[body_start + 60:body_start + 64])[0]
        ctx_count = struct.unpack("<H", ours[body_start + 6:body_start + 8])[0]
        if needs_preauth:
            if ctx_off == 0 or ctx_count != 1:
                mismatches.append(
                    (label, f"ctx_off={ctx_off} ctx_count={ctx_count}", "nonzero/1")
                )
        else:
            if ctx_count != 0:
                mismatches.append((label, f"unexpected ctx_count={ctx_count}", "0"))

    return mismatches


def verify_parse_smb2_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []

    salt = b"\xab" * 32
    preauth_ctx = (
        struct.pack("<H", SMB2_PREAUTH_INTEGRITY)
        + struct.pack("<H", 42)
        + b"\x00" * 4
        + struct.pack("<H", 1)
        + struct.pack("<H", 32)
        + struct.pack("<H", SMB2_HASH_SHA512)
        + salt
        + b"\x00" * 2
    )
    enc_ctx = (
        struct.pack("<H", SMB2_ENCRYPTION_CAP)
        + struct.pack("<H", 12)
        + b"\x00" * 4
        + struct.pack("<H", 2)
        + struct.pack("<H", SMB2_CIPHER_AES128_CCM)
        + struct.pack("<H", SMB2_CIPHER_AES128_GCM)
        + b"\x00" * 2
    )
    unknown_ctx = (
        struct.pack("<H", 0x9999)
        + struct.pack("<H", 4)
        + b"\x00" * 4
        + b"\xde\xad\xbe\xef"
    )

    well_formed = [
        (
            oracle_make_smb2_response(
                negotiate_context_count=2,
                negotiate_context_offset=128,
                contexts=preauth_ctx + enc_ctx,
            ),
            {
                "protocol": "SMB2",
                "command": 0,
                "status": 0,
                "structure_size": 65,
                "security_mode": SMB2_SIGNING_ENABLED,
                "signing_enabled": True,
                "signing_required": False,
                "dialect_revision": 0x0311,
                "dialect": "SMB 3.1.1",
                "server_guid": "11" * 16,
                "capabilities": 0,
                "capability_flags": [],
                "max_transact_size": 1048576,
                "max_read_size": 1048576,
                "max_write_size": 1048576,
                "negotiate_context_count": 2,
                "negotiate_contexts": [
                    {
                        "type": SMB2_PREAUTH_INTEGRITY,
                        "type_name": "preauth_integrity",
                        "detail": {
                            "hash_algorithms": ["SHA-512"],
                            "salt_length": 32,
                        },
                    },
                    {
                        "type": SMB2_ENCRYPTION_CAP,
                        "type_name": "encryption",
                        "detail": {
                            "ciphers": ["AES-128-CCM", "AES-128-GCM"],
                        },
                    },
                ],
                "raw_preview": (SMB2_MAGIC + b"\x00" * 47)[:48].hex(),
                "error": None,
            },
            True,
        ),
        (
            oracle_make_smb2_response(
                0x0311, SMB2_SIGNING_ENABLED | SMB2_SIGNING_REQUIRED, 0x43
            ),
            {
                "protocol": "SMB2",
                "command": 0,
                "status": 0,
                "structure_size": 65,
                "security_mode": SMB2_SIGNING_ENABLED | SMB2_SIGNING_REQUIRED,
                "signing_enabled": True,
                "signing_required": True,
                "dialect_revision": 0x0311,
                "dialect": "SMB 3.1.1",
                "server_guid": "11" * 16,
                "capabilities": 0x43,
                "capability_flags": ["dfs", "large_mtu"],
                "max_transact_size": 1048576,
                "max_read_size": 1048576,
                "max_write_size": 1048576,
                "negotiate_context_count": 0,
                "negotiate_contexts": [],
                "raw_preview": (SMB2_MAGIC + b"\x00" * 47)[:48].hex(),
                "error": None,
            },
            True,
        ),
        (
            oracle_make_smb2_response(0x0202, 0, 0),
            {
                "protocol": "SMB2",
                "command": 0,
                "status": 0,
                "structure_size": 65,
                "security_mode": 0,
                "signing_enabled": False,
                "signing_required": False,
                "dialect_revision": 0x0202,
                "dialect": "SMB 2.0.2",
                "server_guid": "11" * 16,
                "capabilities": 0,
                "capability_flags": [],
                "max_transact_size": 1048576,
                "max_read_size": 1048576,
                "max_write_size": 1048576,
                "negotiate_context_count": 0,
                "negotiate_contexts": [],
                "raw_preview": (SMB2_MAGIC + b"\x00" * 47)[:48].hex(),
                "error": None,
            },
            True,
        ),
        (
            oracle_make_smb2_response(0x0311, 0, 0, b"\x22" * 16, 0, 0, b""),
            {
                "protocol": "SMB2",
                "command": 0,
                "status": 0,
                "structure_size": 65,
                "security_mode": 0,
                "signing_enabled": False,
                "signing_required": False,
                "dialect_revision": 0x0311,
                "dialect": "SMB 3.1.1",
                "server_guid": "22" * 16,
                "capabilities": 0,
                "capability_flags": [],
                "max_transact_size": 1048576,
                "max_read_size": 1048576,
                "max_write_size": 1048576,
                "negotiate_context_count": 0,
                "negotiate_contexts": [],
                "raw_preview": (SMB2_MAGIC + b"\x00" * 47)[:48].hex(),
                "error": None,
            },
            True,
        ),
        (
            oracle_make_smb2_response(0x1234, 0, 0, b"\x11" * 16, 1, 128, unknown_ctx),
            {
                "protocol": "SMB2",
                "command": 0,
                "status": 0,
                "structure_size": 65,
                "security_mode": 0,
                "signing_enabled": False,
                "signing_required": False,
                "dialect_revision": 0x1234,
                "dialect": "unknown (0x1234)",
                "server_guid": "11" * 16,
                "capabilities": 0,
                "capability_flags": [],
                "max_transact_size": 1048576,
                "max_read_size": 1048576,
                "max_write_size": 1048576,
                "negotiate_context_count": 1,
                "negotiate_contexts": [
                    {
                        "type": 0x9999,
                        "type_name": None,
                        "detail": None,
                    }
                ],
                "raw_preview": (SMB2_MAGIC + b"\x00" * 47)[:48].hex(),
                "error": None,
            },
            True,
        ),
    ]

    for data, expected, _ in well_formed:
        label = "_parse_smb2_response(well_formed)"
        try:
            ours = _parse_smb2_response(data, DEFAULT_SMB2_DIALECTS)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
        if ours.get("raw_preview") != data[:48].hex():
            mismatches.append(
                (label, f"raw_preview={ours.get('raw_preview')!r}", f"expected {data[:48].hex()!r}")
            )

    for data, desc, well_formed in generate_smb2_response_inputs():
        label = f"_parse_smb2_response({desc})"
        try:
            ours = _parse_smb2_response(data, DEFAULT_SMB2_DIALECTS)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        if ours.get("raw_preview") != data[:48].hex():
            mismatches.append(
                (label, f"raw_preview={ours.get('raw_preview')!r}", f"expected {data[:48].hex()!r}")
            )
        if not well_formed:
            continue
        expected = oracle_parse_smb2_response(data, DEFAULT_SMB2_DIALECTS)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)

    return mismatches


def verify_parse_preauth_integrity_context() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[bytes, dict[str, Any]]] = [
        (b"", {}),
        (b"\x00\x00", {}),
        (
            struct.pack("<H", 1) + struct.pack("<H", 0),
            {"hash_algorithms": [], "salt_length": 0},
        ),
        (
            struct.pack("<H", 2)
            + struct.pack("<H", 32)
            + struct.pack("<H", SMB2_HASH_SHA512)
            + struct.pack("<H", SMB2_HASH_SHA256)
            + b"\xab" * 32,
            {"hash_algorithms": ["SHA-512", "SHA-256"], "salt_length": 32},
        ),
        (
            struct.pack("<H", 5) + struct.pack("<H", 0) + struct.pack("<H", SMB2_HASH_SHA512),
            {"hash_algorithms": ["SHA-512"], "salt_length": 0},
        ),
        (
            struct.pack("<H", 1) + struct.pack("<H", 4) + struct.pack("<H", 0xFFFF),
            {"hash_algorithms": [None], "salt_length": 4},
        ),
    ]
    for ctx_data, expected in matrix:
        label = f"_parse_preauth_integrity_context({ctx_data!r})"
        ours = _parse_preauth_integrity_context(ctx_data)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_parse_encryption_capabilities() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[bytes, dict[str, Any]]] = [
        (b"", {}),
        (b"\x00\x00", {"ciphers": []}),
        (
            struct.pack("<H", 2)
            + struct.pack("<H", SMB2_CIPHER_AES128_CCM)
            + struct.pack("<H", SMB2_CIPHER_AES128_GCM),
            {"ciphers": ["AES-128-CCM", "AES-128-GCM"]},
        ),
        (
            struct.pack("<H", 3) + struct.pack("<H", SMB2_CIPHER_AES128_CCM),
            {"ciphers": ["AES-128-CCM"], "salt_length": None},
        ),
    ]
    for ctx_data, expected in matrix:
        label = f"_parse_encryption_capabilities({ctx_data!r})"
        ours = _parse_encryption_capabilities(ctx_data)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_decode_smb2_capabilities() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[int, list[str]]] = [
        (0, []),
        (SMB2_CAP_DFS, ["dfs"]),
        (SMB2_CAP_ENCRYPTION, ["encryption"]),
        (
            SMB2_CAP_DFS | SMB2_CAP_LEASING | SMB2_CAP_ENCRYPTION,
            ["dfs", "leasing", "encryption"],
        ),
        (
            SMB2_CAP_DFS
            | SMB2_CAP_LEASING
            | SMB2_CAP_LARGE_MTU
            | SMB2_CAP_MULTI_CHANNEL
            | SMB2_CAP_PERSISTENT_HANDLES
            | SMB2_CAP_DIRECTORY_LEASING
            | SMB2_CAP_ENCRYPTION,
            [
                "dfs",
                "leasing",
                "large_mtu",
                "multi_channel",
                "persistent_handles",
                "directory_leasing",
                "encryption",
            ],
        ),
        (-1, ["dfs", "leasing", "large_mtu", "multi_channel", "persistent_handles", "directory_leasing", "encryption"]),
        (2**40, []),
    ]
    for capabilities, expected in matrix:
        label = f"_decode_smb2_capabilities({capabilities})"
        ours = _decode_smb2_capabilities(capabilities)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_build_smb2_preauth_integrity_context() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    salts = [b"\xab" * 32, b"\x00" * 32, b"", bytes(range(16)), b"\xff" * 64]
    for salt in salts:
        label = f"_build_smb2_preauth_integrity_context(len={len(salt)})"
        ours = _build_smb2_preauth_integrity_context(salt)
        expected = oracle_build_smb2_preauth_integrity_context(salt)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


def verify_build_smb2_banner() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    matrix: list[tuple[dict[str, Any], str | None]] = [
        ({"protocol": "SMB1"}, None),
        ({}, None),
        (
            {"protocol": "SMB2"},
            "SMB2 negotiate OK; dialect=unknown, signing=disabled",
        ),
        (
            {
                "protocol": "SMB2",
                "dialect": "SMB 3.1.1",
                "signing_enabled": True,
                "capability_flags": ["dfs", "encryption"],
                "server_guid": "11" * 16,
            },
            "SMB2 negotiate OK; dialect=SMB 3.1.1, signing=enabled, caps=dfs,encryption, guid present",
        ),
        (
            {
                "protocol": "SMB2",
                "dialect": "SMB 2.0.2",
                "signing_required": True,
            },
            "SMB2 negotiate OK; dialect=SMB 2.0.2, signing=required",
        ),
        (
            {
                "protocol": "SMB2",
                "dialect": "unknown (0x1234)",
                "signing_enabled": True,
                "capability_flags": [],
                "server_guid": None,
            },
            "SMB2 negotiate OK; dialect=unknown (0x1234), signing=enabled",
        ),
        (
            {
                "protocol": "SMB2",
                "dialect": None,
                "server_guid": "22" * 16,
            },
            "SMB2 negotiate OK; dialect=unknown, signing=disabled, guid present",
        ),
    ]
    for parsed, expected in matrix:
        label = f"_build_smb2_banner({parsed!r})"
        ours = _build_smb2_banner(parsed)
        diff = _diff(label, ours, expected)
        if diff:
            mismatches.append(diff)
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_smb1_negotiate_request", verify_build_smb1_negotiate_request()),
        ("_parse_smb_response", verify_parse_smb_response()),
        ("_normalize_security_flags", verify_normalize_security_flags()),
        ("_normalize_security_mode", verify_normalize_security_mode()),
        ("_build_banner", verify_build_banner()),
        ("_normalize_target", verify_normalize_target()),
        ("_build_smb2_negotiate_request", verify_build_smb2_negotiate_request()),
        ("_parse_smb2_response", verify_parse_smb2_response()),
        ("_parse_preauth_integrity_context", verify_parse_preauth_integrity_context()),
        ("_parse_encryption_capabilities", verify_parse_encryption_capabilities()),
        ("_decode_smb2_capabilities", verify_decode_smb2_capabilities()),
        ("_build_smb2_preauth_integrity_context", verify_build_smb2_preauth_integrity_context()),
        ("_build_smb2_banner", verify_build_smb2_banner()),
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
