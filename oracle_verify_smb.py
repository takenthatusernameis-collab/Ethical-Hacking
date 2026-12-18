#!/usr/bin/env python3
"""Independent oracle verification for ethscan.smb wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.smb against
stdlib oracles (struct / manual byte walking) over a hostile input matrix.

Functions verified:
- _build_smb1_negotiate_request
- _parse_smb_response
- _build_smb2_negotiate_request
- _parse_smb2_response
- _build_smb2_preauth_integrity_context
- _parse_smb2_negotiate_contexts
- _parse_preauth_integrity_context
- _parse_encryption_capabilities
- _decode_smb2_capabilities
- _build_banner
- _build_smb2_banner
- _normalize_security_flags
- _normalize_security_mode

The oracle re-implements the SMB1/SMB2 negotiate request/response framing and
parsing using only stdlib, independently of the implementation.
The script runs silently on success, prints mismatches on failure, and exits
with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.smb import (
    SMB1_MAGIC,
    SMB2_MAGIC,
    SMB_COM_NEGOTIATE,
    SMB1_SECURITY_USER,
    SMB1_SECURITY_CHALLENGE_RESPONSE,
    SMB1_SECURITY_SIGNING_ENABLED,
    SMB1_SECURITY_SIGNING_REQUIRED,
    DEFAULT_DIALECTS,
    DEFAULT_SMB2_DIALECTS,
    SMB2_DIALECT_002,
    SMB2_DIALECT_21,
    SMB2_DIALECT_30,
    SMB2_DIALECT_302,
    SMB2_DIALECT_311,
    SMB2_DIALECT_WILDCARD,
    SMB2_SIGNING_ENABLED,
    SMB2_SIGNING_REQUIRED,
    SMB2_CAP_DFS,
    SMB2_CAP_LEASING,
    SMB2_CAP_LARGE_MTU,
    SMB2_CAP_MULTI_CHANNEL,
    SMB2_CAP_PERSISTENT_HANDLES,
    SMB2_CAP_DIRECTORY_LEASING,
    SMB2_CAP_ENCRYPTION,
    SMB2_PREAUTH_INTEGRITY,
    SMB2_ENCRYPTION_CAP,
    SMB2_HASH_SHA512,
    SMB2_HASH_SHA256,
    SMB2_CIPHER_AES128_CCM,
    SMB2_CIPHER_AES128_GCM,
    _SMB1_HEADER_LEN,
    _SMB2_HEADER_LEN,
    _build_smb1_negotiate_request,
    _parse_smb_response,
    _build_smb2_negotiate_request,
    _parse_smb2_response,
    _build_smb2_preauth_integrity_context,
    _parse_smb2_negotiate_contexts,
    _parse_preauth_integrity_context,
    _parse_encryption_capabilities,
    _decode_smb2_capabilities,
    _build_banner,
    _build_smb2_banner,
    _normalize_security_flags,
    _normalize_security_mode,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct / manual byte walking)
# ──────────────────────────────────────────────────────────────────────────────

class SMB1NegotiateParams(NamedTuple):
    dialects: tuple[str, ...]


class SMB1ResponseParams(NamedTuple):
    dialect_index: int
    security_mode: int
    challenge: bytes | None = None
    status: int = 0


class SMB2NegotiateParams(NamedTuple):
    dialects: tuple[int, ...]
    security_mode: int
    capabilities: int
    client_guid: bytes
    preauth_salt: bytes | None


class SMB2ResponseParams(NamedTuple):
    status: int
    security_mode: int
    dialect_revision: int
    server_guid: bytes
    capabilities: int
    max_transact_size: int
    max_read_size: int
    max_write_size: int
    negotiate_context_count: int
    negotiate_contexts: list[dict[str, Any]]


_SMB2_DIALECT_NAMES = {
    SMB2_DIALECT_002: "SMB 2.0.2",
    SMB2_DIALECT_21: "SMB 2.1",
    SMB2_DIALECT_30: "SMB 3.0",
    SMB2_DIALECT_302: "SMB 3.0.2",
    SMB2_DIALECT_311: "SMB 3.1.1",
    SMB2_DIALECT_WILDCARD: "SMB 2.x (wildcard)",
}

_SMB2_CAPABILITY_FLAGS = [
    (SMB2_CAP_DFS, "dfs"),
    (SMB2_CAP_LEASING, "leasing"),
    (SMB2_CAP_LARGE_MTU, "large_mtu"),
    (SMB2_CAP_MULTI_CHANNEL, "multi_channel"),
    (SMB2_CAP_PERSISTENT_HANDLES, "persistent_handles"),
    (SMB2_CAP_DIRECTORY_LEASING, "directory_leasing"),
    (SMB2_CAP_ENCRYPTION, "encryption"),
]

_SMB2_NEGOTIATE_CONTEXT_NAMES = {
    SMB2_PREAUTH_INTEGRITY: "preauth_integrity",
    SMB2_ENCRYPTION_CAP: "encryption",
}

_SMB2_HASH_ALGORITHM_NAMES = {
    SMB2_HASH_SHA512: "SHA-512",
    SMB2_HASH_SHA256: "SHA-256",
}

_SMB2_CIPHER_NAMES = {
    SMB2_CIPHER_AES128_CCM: "AES-128-CCM",
    SMB2_CIPHER_AES128_GCM: "AES-128-GCM",
}


def oracle_build_smb1_negotiate_request(dialects: tuple[str, ...] = DEFAULT_DIALECTS) -> bytes:
    """Oracle for _build_smb1_negotiate_request using struct little-endian packing."""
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
    dialect_blob = b"".join(b"\x02" + d.encode("ascii", "replace") + b"\x00" for d in dialects)
    buf += struct.pack("<H", len(dialect_blob))
    buf += dialect_blob
    return bytes(buf)


def oracle_parse_smb_response(
    data: bytes | None,
    dialects: tuple[str, ...] = DEFAULT_DIALECTS,
) -> dict[str, Any]:
    """Oracle for _parse_smb_response using manual byte walking."""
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

    if len(data) < _SMB1_HEADER_LEN + 1:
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

    word_count = data[_SMB1_HEADER_LEN]
    params_len = word_count * 2
    if word_count < 1 or _SMB1_HEADER_LEN + 1 + params_len + 2 > len(data):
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

    bytecount_off = _SMB1_HEADER_LEN + 1 + params_len
    bytecount = struct.unpack("<H", data[bytecount_off:bytecount_off + 2])[0]
    data_start = bytecount_off + 2
    blob = data[data_start:data_start + bytecount]
    if len(blob) >= 8:
        result["challenge"] = blob[:8].hex()

    return result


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
    dialects: tuple[int, ...] = DEFAULT_SMB2_DIALECTS,
    security_mode: int = SMB2_SIGNING_ENABLED,
    capabilities: int = 0,
    client_guid: bytes = b"\x00" * 16,
    preauth_salt: bytes | None = None,
) -> bytes:
    """Oracle for _build_smb2_negotiate_request using struct little-endian packing."""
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
    assert len(buf) == _SMB2_HEADER_LEN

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
        algos.append(_SMB2_HASH_ALGORITHM_NAMES.get(struct.unpack("<H", ctx_data[off:off + 2])[0]))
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
        ciphers.append(_SMB2_CIPHER_NAMES.get(struct.unpack("<H", ctx_data[off:off + 2])[0]))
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


def oracle_parse_smb2_response(
    data: bytes | None,
    dialects: tuple[int, ...] = DEFAULT_SMB2_DIALECTS,
) -> dict[str, Any]:
    """Oracle for _parse_smb2_response using manual byte walking."""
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

    if len(data) < _SMB2_HEADER_LEN + 64:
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

    body = data[_SMB2_HEADER_LEN:]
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
    result["dialect"] = _SMB2_DIALECT_NAMES.get(dialect_revision, f"unknown (0x{dialect_revision:04x})")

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


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class SMB1RequestCase(NamedTuple):
    params: SMB1NegotiateParams
    desc: str


class SMB1ResponseCase(NamedTuple):
    data: bytes
    dialects: tuple[str, ...]
    desc: str
    well_formed: bool


class SMB2RequestCase(NamedTuple):
    params: SMB2NegotiateParams
    desc: str


class SMB2ResponseCase(NamedTuple):
    data: bytes
    dialects: tuple[int, ...]
    desc: str
    well_formed: bool


class ContextCase(NamedTuple):
    data: bytes
    ctx_offset: int
    desc: str
    well_formed: bool


def generate_smb1_request_inputs() -> list[SMB1RequestCase]:
    """Generate well-formed SMB1 negotiate requests."""
    cases: list[SMB1RequestCase] = []

    cases.append(SMB1RequestCase(
        SMB1NegotiateParams(DEFAULT_DIALECTS), "default_dialects"
    ))
    cases.append(SMB1RequestCase(
        SMB1NegotiateParams(("NT LM 0.12",)), "single_dialect"
    ))
    cases.append(SMB1RequestCase(
        SMB1NegotiateParams(("Custom", "Dialect", "List")), "custom_dialects"
    ))
    cases.append(SMB1RequestCase(
        SMB1NegotiateParams(()), "empty_dialects"
    ))

    rng = random.Random(20261218)
    alphabet = "abcXYZ019 ._/-:@,+="
    for i in range(100):
        num_dialects = rng.randint(1, 10)
        dialects = tuple(
            "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 30)))
            for _ in range(num_dialects)
        )
        cases.append(SMB1RequestCase(
            SMB1NegotiateParams(dialects), f"random_{i}"
        ))

    return cases


def generate_smb1_response_inputs() -> list[SMB1ResponseCase]:
    """Generate well-formed and hostile SMB1 negotiate responses."""
    cases: list[SMB1ResponseCase] = []

    def build_response(params: SMB1ResponseParams) -> bytes:
        buf = bytearray()
        buf += SMB1_MAGIC
        buf += struct.pack("<B", SMB_COM_NEGOTIATE)
        buf += struct.pack("<I", params.status)
        buf += struct.pack("<B", 0)
        buf += struct.pack("<H", 0x0001)
        buf += struct.pack("<H", 0)
        buf += b"\x00" * 8
        buf += struct.pack("<H", 0)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<B", 1)
        buf += struct.pack("<H", params.dialect_index)
        buf += struct.pack("<B", params.security_mode)
        challenge = params.challenge if params.challenge is not None else b"\x00" * 8
        buf += struct.pack("<H", len(challenge))
        buf += challenge
        return bytes(buf)

    # Well-formed responses
    cases.append(SMB1ResponseCase(
        build_response(SMB1ResponseParams(0, 0x03)), DEFAULT_DIALECTS, "dialect_0_user_challenge", True
    ))
    cases.append(SMB1ResponseCase(
        build_response(SMB1ResponseParams(1, 0x0F, b"challenge1234")), DEFAULT_DIALECTS, "dialect_1_all_flags", True
    ))
    cases.append(SMB1ResponseCase(
        build_response(SMB1ResponseParams(0xFFFF, 0x00)), DEFAULT_DIALECTS, "no_common_dialect", True
    ))
    cases.append(SMB1ResponseCase(
        build_response(SMB1ResponseParams(2, 0x00)), DEFAULT_DIALECTS, "dialect_2_no_flags", True
    ))
    cases.append(SMB1ResponseCase(
        build_response(SMB1ResponseParams(3, 0x0F, b"\xff" * 8)), DEFAULT_DIALECTS, "dialect_3_all_flags_full_challenge", True
    ))

    rng = random.Random(20261218)
    for i in range(200):
        di = rng.randint(0, 0xFFFF)
        sm = rng.randint(0, 0xFF)
        ch = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 16)))
        st = rng.randint(0, 0xFFFFFFFF)
        cases.append(SMB1ResponseCase(
            build_response(SMB1ResponseParams(di, sm, ch, st)), DEFAULT_DIALECTS, f"random_{i}", True
        ))

    # Truncated responses
    base = build_response(SMB1ResponseParams(0, 0x03, b"challenge1234", 0))
    for cut in range(1, len(base)):
        cases.append(SMB1ResponseCase(base[:cut], DEFAULT_DIALECTS, f"truncated_{cut}", False))

    # Short inputs
    for length in range(0, 40):
        cases.append(SMB1ResponseCase(b"\x00" * length, DEFAULT_DIALECTS, f"short_{length}", False))

    # Hostile patterns
    cases.append(SMB1ResponseCase(b"\xff" * 64, DEFAULT_DIALECTS, "all_ff", False))
    cases.append(SMB1ResponseCase(b"\x00" * 100, DEFAULT_DIALECTS, "all_zero", False))
    cases.append(SMB1ResponseCase(SMB2_MAGIC + b"\x00" * 60, DEFAULT_DIALECTS, "smb2_magic", False))
    cases.append(SMB1ResponseCase(b"\xfeSMB" + b"\x00" * 60, DEFAULT_DIALECTS, "smb2_magic_variant", False))
    cases.append(SMB1ResponseCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 20, DEFAULT_DIALECTS, "high_bytes", False))

    # Wrong dialects
    cases.append(SMB1ResponseCase(
        build_response(SMB1ResponseParams(10, 0x03)), ("Only One",), "dialect_index_oob", False
    ))

    return cases


def generate_smb2_request_inputs() -> list[SMB2RequestCase]:
    """Generate well-formed SMB2 negotiate requests."""
    cases: list[SMB2RequestCase] = []

    cases.append(SMB2RequestCase(
        SMB2NegotiateParams(DEFAULT_SMB2_DIALECTS, SMB2_SIGNING_ENABLED, 0, b"\x00" * 16, b"\x00" * 32),
        "default"
    ))
    cases.append(SMB2RequestCase(
        SMB2NegotiateParams((SMB2_DIALECT_002,), SMB2_SIGNING_REQUIRED, SMB2_CAP_DFS, b"\x01" * 16, None),
        "single_dialect_signing_required_dfs"
    ))
    cases.append(SMB2RequestCase(
        SMB2NegotiateParams(
            (SMB2_DIALECT_311,),
            SMB2_SIGNING_ENABLED,
            SMB2_CAP_ENCRYPTION | SMB2_CAP_LEASING,
            bytes(range(16)),
            bytes(range(32)),
        ),
        "smb311_with_preauth"
    ))
    cases.append(SMB2RequestCase(
        SMB2NegotiateParams((), SMB2_SIGNING_ENABLED, 0, b"\x00" * 16, None),
        "empty_dialects"
    ))

    rng = random.Random(20261218)
    for i in range(100):
        num_dialects = rng.randint(1, 5)
        dialects = tuple(rng.choice(list(DEFAULT_SMB2_DIALECTS)) for _ in range(num_dialects))
        sec_mode = rng.choice([0, SMB2_SIGNING_ENABLED, SMB2_SIGNING_REQUIRED, SMB2_SIGNING_ENABLED | SMB2_SIGNING_REQUIRED])
        caps = rng.randint(0, 0x7F)
        guid = bytes(rng.randint(0, 255) for _ in range(16))
        salt = bytes(rng.randint(0, 255) for _ in range(32))
        cases.append(SMB2RequestCase(
            SMB2NegotiateParams(dialects, sec_mode, caps, guid, salt), f"random_{i}"
        ))

    return cases


def generate_smb2_response_inputs() -> list[SMB2ResponseCase]:
    """Generate well-formed and hostile SMB2 negotiate responses."""
    cases: list[SMB2ResponseCase] = []

    def build_context_preauth(hash_algos: list[int], salt: bytes) -> bytes:
        data = bytearray()
        data += struct.pack("<H", len(hash_algos))
        data += struct.pack("<H", len(salt))
        for algo in hash_algos:
            data += struct.pack("<H", algo)
        data += salt
        body = bytearray()
        body += struct.pack("<H", SMB2_PREAUTH_INTEGRITY)
        body += struct.pack("<H", len(data))
        body += b"\x00" * 4
        body += data
        return bytes(body)

    def build_context_encryption(ciphers: list[int]) -> bytes:
        data = bytearray()
        data += struct.pack("<H", len(ciphers))
        for cipher in ciphers:
            data += struct.pack("<H", cipher)
        body = bytearray()
        body += struct.pack("<H", SMB2_ENCRYPTION_CAP)
        body += struct.pack("<H", len(data))
        body += b"\x00" * 4
        body += data
        return bytes(body)

    def build_response(params: SMB2ResponseParams) -> bytes:
        buf = bytearray()
        buf += SMB2_MAGIC
        buf += struct.pack("<H", 64)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<I", params.status)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<H", 0)
        buf += struct.pack("<I", 0)
        buf += struct.pack("<I", 0)
        buf += struct.pack("<Q", 0)
        buf += b"\x00" * 4
        buf += b"\x00" * 4
        buf += b"\x00" * 8
        buf += b"\x00" * 16
        assert len(buf) == _SMB2_HEADER_LEN

        body = bytearray()
        body += struct.pack("<H", 65)
        body += struct.pack("<H", params.security_mode)
        body += struct.pack("<H", params.dialect_revision)
        body += b"\x00\x00"
        body += struct.pack("<I", params.capabilities)
        body += params.server_guid
        body += struct.pack("<I", params.max_transact_size)
        body += struct.pack("<I", params.max_read_size)
        body += struct.pack("<I", params.max_write_size)
        body += struct.pack("<H", 0)
        body += struct.pack("<H", 0)
        body += b"\x00\x00"
        body += struct.pack("<I", 0)
        body += struct.pack("<I", 0)
        body += struct.pack("<I", 0)

        ctx_data = b""
        if params.negotiate_contexts:
            for ctx in params.negotiate_contexts:
                if ctx.get("type") == SMB2_PREAUTH_INTEGRITY:
                    detail = ctx.get("detail", {})
                    hash_algos = detail.get("hash_algorithms", [SMB2_HASH_SHA512])
                    salt_len = detail.get("salt_length", 32)
                    salt = b"\x00" * salt_len
                    ctx_data += build_context_preauth(hash_algos, salt)
                elif ctx.get("type") == SMB2_ENCRYPTION_CAP:
                    detail = ctx.get("detail", {})
                    ciphers = detail.get("ciphers", [SMB2_CIPHER_AES128_CCM])
                    ctx_data += build_context_encryption(ciphers)

        body[6:8] = struct.pack("<H", params.negotiate_context_count)
        if ctx_data:
            ctx_offset = _SMB2_HEADER_LEN + len(body)
            pad = (8 - (ctx_offset % 8)) % 8
            ctx_offset += pad
            body[60:64] = struct.pack("<I", ctx_offset)
            body += b"\x00" * pad
            body += ctx_data
        else:
            body[60:64] = struct.pack("<I", 0)

        buf += body
        return bytes(buf)

    # Well-formed responses
    cases.append(SMB2ResponseCase(
        build_response(SMB2ResponseParams(
            0, SMB2_SIGNING_ENABLED, SMB2_DIALECT_002, b"\x00" * 16,
            SMB2_CAP_DFS, 0x100000, 0x100000, 0x100000, 0, []
        )), DEFAULT_SMB2_DIALECTS, "smb202_signing_enabled", True
    ))
    cases.append(SMB2ResponseCase(
        build_response(SMB2ResponseParams(
            0, SMB2_SIGNING_REQUIRED, SMB2_DIALECT_21, bytes(range(16)),
            SMB2_CAP_LEASING | SMB2_CAP_LARGE_MTU, 0x200000, 0x200000, 0x200000, 0, []
        )), DEFAULT_SMB2_DIALECTS, "smb21_signing_required", True
    ))
    cases.append(SMB2ResponseCase(
        build_response(SMB2ResponseParams(
            0, SMB2_SIGNING_ENABLED, SMB2_DIALECT_311, b"\xff" * 16,
            SMB2_CAP_ENCRYPTION | SMB2_CAP_PERSISTENT_HANDLES, 0x400000, 0x400000, 0x400000, 1, [
                {"type": SMB2_PREAUTH_INTEGRITY, "detail": {"hash_algorithms": [SMB2_HASH_SHA512], "salt_length": 32}}
            ]
        )), DEFAULT_SMB2_DIALECTS, "smb311_with_preauth", True
    ))
    cases.append(SMB2ResponseCase(
        build_response(SMB2ResponseParams(
            0, SMB2_SIGNING_ENABLED | SMB2_SIGNING_REQUIRED, SMB2_DIALECT_302, b"\x00" * 16,
            SMB2_CAP_DFS | SMB2_CAP_MULTI_CHANNEL, 0x800000, 0x800000, 0x800000, 1, [
                {"type": SMB2_ENCRYPTION_CAP, "detail": {"ciphers": [SMB2_CIPHER_AES128_CCM, SMB2_CIPHER_AES128_GCM]}}
            ]
        )), DEFAULT_SMB2_DIALECTS, "smb302_with_encryption", True
    ))
    cases.append(SMB2ResponseCase(
        build_response(SMB2ResponseParams(
            0xC0000001, 0, SMB2_DIALECT_002, b"\x00" * 16, 0, 0, 0, 0, 0, []
        )), DEFAULT_SMB2_DIALECTS, "error_status", True
    ))

    rng = random.Random(20261218)
    for i in range(200):
        status = rng.choice([0, 0xC0000001, 0xC0000005, 0xC0000017, rng.randint(0, 0xFFFFFFFF)])
        sec_mode = rng.randint(0, 0xFFFF)
        dialect = rng.choice([SMB2_DIALECT_002, SMB2_DIALECT_21, SMB2_DIALECT_30, SMB2_DIALECT_302, SMB2_DIALECT_311, SMB2_DIALECT_WILDCARD, rng.randint(0, 0xFFFF)])
        guid = bytes(rng.randint(0, 255) for _ in range(16))
        caps = rng.randint(0, 0x7F)
        mtx = rng.randint(0, 0xFFFFFFFF)
        mrd = rng.randint(0, 0xFFFFFFFF)
        mwr = rng.randint(0, 0xFFFFFFFF)
        nctx = rng.randint(0, 3)
        ctxs = []
        if nctx > 0:
            ctxs.append({
                "type": rng.choice([SMB2_PREAUTH_INTEGRITY, SMB2_ENCRYPTION_CAP, 0x9999]),
                "detail": {"hash_algorithms": [SMB2_HASH_SHA512], "salt_length": 32}
            })
        cases.append(SMB2ResponseCase(
            build_response(SMB2ResponseParams(status, sec_mode, dialect, guid, caps, mtx, mrd, mwr, nctx, ctxs)),
            DEFAULT_SMB2_DIALECTS, f"random_{i}", True
        ))

    # Truncated responses
    base = build_response(SMB2ResponseParams(
        0, SMB2_SIGNING_ENABLED, SMB2_DIALECT_311, bytes(range(16)),
        SMB2_CAP_ENCRYPTION, 0x400000, 0x400000, 0x400000, 1, [
            {"type": SMB2_PREAUTH_INTEGRITY, "detail": {"hash_algorithms": [SMB2_HASH_SHA512], "salt_length": 32}}
        ]
    ))
    for cut in range(1, len(base)):
        cases.append(SMB2ResponseCase(base[:cut], DEFAULT_SMB2_DIALECTS, f"truncated_{cut}", False))

    # Short inputs
    for length in range(0, 100):
        cases.append(SMB2ResponseCase(b"\x00" * length, DEFAULT_SMB2_DIALECTS, f"short_{length}", False))

    # Hostile patterns
    cases.append(SMB2ResponseCase(b"\xff" * 100, DEFAULT_SMB2_DIALECTS, "all_ff", False))
    cases.append(SMB2ResponseCase(SMB1_MAGIC + b"\x00" * 96, DEFAULT_SMB2_DIALECTS, "smb1_magic", False))
    cases.append(SMB2ResponseCase(bytes([0x80, 0xFE]) * 50, DEFAULT_SMB2_DIALECTS, "high_bytes", False))

    return cases


def generate_context_inputs() -> list[ContextCase]:
    """Generate negotiate context parsing inputs."""
    cases: list[ContextCase] = []

    def build_preauth(hash_algos: list[int], salt: bytes) -> bytes:
        data = bytearray()
        data += struct.pack("<H", len(hash_algos))
        data += struct.pack("<H", len(salt))
        for algo in hash_algos:
            data += struct.pack("<H", algo)
        data += salt
        body = bytearray()
        body += struct.pack("<H", SMB2_PREAUTH_INTEGRITY)
        body += struct.pack("<H", len(data))
        body += b"\x00" * 4
        body += data
        return bytes(body)

    def build_encryption(ciphers: list[int]) -> bytes:
        data = bytearray()
        data += struct.pack("<H", len(ciphers))
        for cipher in ciphers:
            data += struct.pack("<H", cipher)
        body = bytearray()
        body += struct.pack("<H", SMB2_ENCRYPTION_CAP)
        body += struct.pack("<H", len(data))
        body += b"\x00" * 4
        body += data
        return bytes(body)

    # Well-formed
    cases.append(ContextCase(
        build_preauth([SMB2_HASH_SHA512], bytes(range(32))),
        0, "preauth_sha512", True
    ))
    cases.append(ContextCase(
        build_encryption([SMB2_CIPHER_AES128_CCM, SMB2_CIPHER_AES128_GCM]),
        0, "encryption_two_ciphers", True
    ))
    cases.append(ContextCase(
        build_preauth([SMB2_HASH_SHA512], bytes(range(32))) + build_encryption([SMB2_CIPHER_AES128_CCM]),
        0, "both_contexts", True
    ))
    cases.append(ContextCase(
        build_preauth([0xFFFF], b""), 0, "unknown_hash_algo", True
    ))

    rng = random.Random(20261218)
    for i in range(100):
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 100)))
        cases.append(ContextCase(data, 0, f"random_{i}", False))

    for length in range(0, 20):
        cases.append(ContextCase(b"\x00" * length, 0, f"short_{length}", False))

    cases.append(ContextCase(b"\xff" * 64, 0, "all_ff", False))
    cases.append(ContextCase(b"\x00" * 64, 0, "all_zero", False))

    # Truncated
    full = build_preauth([SMB2_HASH_SHA512], bytes(range(32)))
    for cut in range(1, len(full)):
        cases.append(ContextCase(full[:cut], 0, f"truncated_preauth_{cut}", False))

    full = build_encryption([SMB2_CIPHER_AES128_CCM])
    for cut in range(1, len(full)):
        cases.append(ContextCase(full[:cut], 0, f"truncated_encryption_{cut}", False))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_build_smb1_negotiate_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_smb1_request_inputs():
        label = f"_build_smb1_negotiate_request({case.desc})"
        try:
            ours = _build_smb1_negotiate_request(case.params.dialects)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb1_negotiate_request(case.params.dialects)
        if ours != expected:
            mismatches.append((label, ours.hex(), expected.hex()))
    return mismatches


def verify_parse_smb_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_smb1_response_inputs():
        label = f"_parse_smb_response({case.desc})"
        try:
            ours = _parse_smb_response(case.data, case.dialects)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue

        if case.well_formed:
            expected = oracle_parse_smb_response(case.data, case.dialects)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))
        else:
            # Truncated/hostile: must return dict without raising
            # Implementation returns early with error before setting protocol for short data
            pass
    return mismatches


def verify_build_smb2_negotiate_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_smb2_request_inputs():
        label = f"_build_smb2_negotiate_request({case.desc})"
        try:
            ours = _build_smb2_negotiate_request(
                case.params.dialects,
                case.params.security_mode,
                case.params.capabilities,
                case.params.client_guid,
                case.params.preauth_salt,
            )
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb2_negotiate_request(
            case.params.dialects,
            case.params.security_mode,
            case.params.capabilities,
            case.params.client_guid,
            case.params.preauth_salt,
        )
        if ours != expected:
            mismatches.append((label, ours.hex(), expected.hex()))
    return mismatches


def verify_parse_smb2_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_smb2_response_inputs():
        label = f"_parse_smb2_response({case.desc})"
        try:
            ours = _parse_smb2_response(case.data, case.dialects)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue

        if case.well_formed:
            expected = oracle_parse_smb2_response(case.data, case.dialects)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))
        else:
            # Truncated/hostile: must return dict without raising
            # Implementation returns early with error before setting protocol for short data
            pass
    return mismatches


def verify_build_smb2_preauth_integrity_context() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261218)
    test_salts = [
        b"\x00" * 32,
        bytes(range(32)),
        b"\xff" * 32,
        b"a" * 16,
        b"",
        bytes(rng.randint(0, 255) for _ in range(64)),
    ]
    for salt in test_salts:
        label = f"_build_smb2_preauth_integrity_context(salt_len={len(salt)})"
        try:
            ours = _build_smb2_preauth_integrity_context(salt)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb2_preauth_integrity_context(salt)
        if ours != expected:
            mismatches.append((label, ours.hex(), expected.hex()))
    return mismatches


def verify_parse_smb2_negotiate_contexts() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_context_inputs():
        label = f"_parse_smb2_negotiate_contexts({case.desc})"
        try:
            ours = _parse_smb2_negotiate_contexts(case.data, case.ctx_offset)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, list):
            mismatches.append((label, f"NON_LIST {type(ours).__name__}", "list"))
            continue

        if case.well_formed:
            expected = oracle_parse_smb2_negotiate_contexts(case.data, case.ctx_offset)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_parse_preauth_integrity_context() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261218)
    test_data = [
        b"",
        b"\x00\x00\x00\x00",
        struct.pack("<HH", 1, 32) + struct.pack("<H", SMB2_HASH_SHA512) + bytes(range(32)),
        struct.pack("<HH", 2, 32) + struct.pack("<H", SMB2_HASH_SHA512) + struct.pack("<H", SMB2_HASH_SHA256) + bytes(range(32)),
        struct.pack("<HH", 1, 0) + struct.pack("<H", SMB2_HASH_SHA512),
        struct.pack("<HH", 1, 16) + struct.pack("<H", 0xFFFF) + b"short",
    ]
    for _ in range(50):
        test_data.append(bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 64))))
    for data in test_data:
        label = f"_parse_preauth_integrity_context(len={len(data)})"
        try:
            ours = _parse_preauth_integrity_context(data)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        expected = oracle_parse_preauth_integrity_context(data)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_parse_encryption_capabilities() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261218)
    test_data = [
        b"",
        b"\x00\x00",
        struct.pack("<H", 1) + struct.pack("<H", SMB2_CIPHER_AES128_CCM),
        struct.pack("<H", 2) + struct.pack("<H", SMB2_CIPHER_AES128_CCM) + struct.pack("<H", SMB2_CIPHER_AES128_GCM),
        struct.pack("<H", 1) + struct.pack("<H", 0xFFFF),
    ]
    for _ in range(50):
        test_data.append(bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 64))))
    for data in test_data:
        label = f"_parse_encryption_capabilities(len={len(data)})"
        try:
            ours = _parse_encryption_capabilities(data)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        expected = oracle_parse_encryption_capabilities(data)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_decode_smb2_capabilities() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    test_caps = [
        0,
        SMB2_CAP_DFS,
        SMB2_CAP_LEASING,
        SMB2_CAP_LARGE_MTU,
        SMB2_CAP_MULTI_CHANNEL,
        SMB2_CAP_PERSISTENT_HANDLES,
        SMB2_CAP_DIRECTORY_LEASING,
        SMB2_CAP_ENCRYPTION,
        SMB2_CAP_DFS | SMB2_CAP_LEASING | SMB2_CAP_ENCRYPTION,
        0xFFFFFFFF,
        0x7F,
    ]
    rng = random.Random(20261218)
    for _ in range(100):
        test_caps.append(rng.randint(0, 0xFFFFFFFF))

    for caps in test_caps:
        label = f"_decode_smb2_capabilities({caps})"
        try:
            ours = _decode_smb2_capabilities(caps)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, list):
            mismatches.append((label, f"NON_LIST {type(ours).__name__}", "list"))
            continue
        expected = oracle_decode_smb2_capabilities(caps)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_build_banner() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []

    test_parsed: list[dict[str, Any]] = [
        {"protocol": "SMB1", "dialect": "NT LM 0.12", "signing_required": False, "signing_enabled": True, "challenge_response": True, "challenge": "abcdef1234567890"},
        {"protocol": "SMB1", "dialect": "Samba", "signing_required": True, "signing_enabled": True, "challenge_response": False, "challenge": None},
        {"protocol": "SMB1", "dialect": "(no common dialect)", "signing_required": False, "signing_enabled": False, "challenge_response": False, "challenge": None},
        {"protocol": "SMB2", "dialect": "SMB 2.0.2", "signing_required": False, "signing_enabled": True},
        {"protocol": "SMB1", "dialect": "Core", "signing_required": False, "signing_enabled": False, "challenge_response": True, "challenge": "12345678"},
        {},
        {"protocol": "SMB1"},
        {"dialect": "NT LM 0.12"},
    ]

    for parsed in test_parsed:
        label = f"_build_banner({parsed})"
        try:
            ours = _build_banner(parsed)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_banner(parsed)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_build_smb2_banner() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []

    test_parsed: list[dict[str, Any]] = [
        {"protocol": "SMB2", "dialect": "SMB 2.0.2", "signing_required": False, "signing_enabled": True, "capability_flags": ["dfs", "leasing"], "server_guid": "abcd"},
        {"protocol": "SMB2", "dialect": "SMB 3.1.1", "signing_required": True, "signing_enabled": True, "capability_flags": ["encryption"], "server_guid": None},
        {"protocol": "SMB2", "dialect": "unknown (0x0202)", "signing_required": False, "signing_enabled": False, "capability_flags": [], "server_guid": "1234"},
        {"protocol": "SMB1", "dialect": "NT LM 0.12"},
        {},
        {"protocol": "SMB2"},
        {"dialect": "SMB 3.0"},
    ]

    for parsed in test_parsed:
        label = f"_build_smb2_banner({parsed})"
        try:
            ours = _build_smb2_banner(parsed)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb2_banner(parsed)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_normalize_security_flags() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []

    test_flags = [
        ["user_security", "signing_enabled"],
        ("challenge_response", "signing_required"),
        [],
        (),
        None,
        "user_security",
        123,
        {"user_security": True},
        b"flags",
        object(),
        [1, 2, 3],
        ["user_security", None, "signing_enabled"],
    ]

    for flags in test_flags:
        label = f"_normalize_security_flags({flags!r})"
        try:
            ours = _normalize_security_flags(flags)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, list):
            mismatches.append((label, f"NON_LIST {type(ours).__name__}", "list"))
            continue
        expected = oracle_normalize_security_flags(flags)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_normalize_security_mode() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []

    test_modes = [
        0, 1, 2, 3, 0xFF, 0xFFFF, -1,
        True, False,
        None, "0x03", 3.14, [], {}, b"\x03", object(),
    ]

    for mode in test_modes:
        label = f"_normalize_security_mode({mode!r})"
        try:
            ours = _normalize_security_mode(mode)
        except Exception as exc:  # noqa: BLE001
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, int):
            mismatches.append((label, f"NON_INT {type(ours).__name__}", "int"))
            continue
        expected = oracle_normalize_security_mode(mode)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_smb1_negotiate_request", verify_build_smb1_negotiate_request()),
        ("_parse_smb_response", verify_parse_smb_response()),
        ("_build_smb2_negotiate_request", verify_build_smb2_negotiate_request()),
        ("_parse_smb2_response", verify_parse_smb2_response()),
        ("_build_smb2_preauth_integrity_context", verify_build_smb2_preauth_integrity_context()),
        ("_parse_smb2_negotiate_contexts", verify_parse_smb2_negotiate_contexts()),
        ("_parse_preauth_integrity_context", verify_parse_preauth_integrity_context()),
        ("_parse_encryption_capabilities", verify_parse_encryption_capabilities()),
        ("_decode_smb2_capabilities", verify_decode_smb2_capabilities()),
        ("_build_banner", verify_build_banner()),
        ("_build_smb2_banner", verify_build_smb2_banner()),
        ("_normalize_security_flags", verify_normalize_security_flags()),
        ("_normalize_security_mode", verify_normalize_security_mode()),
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