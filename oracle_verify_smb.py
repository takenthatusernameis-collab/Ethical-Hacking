#!/usr/bin/env python3
"""Independent oracle verification for ethscan.smb pure helpers.

This script verifies the pure helper functions in ethscan.smb against
stdlib oracles (struct / manual byte walking) over a hostile input matrix.

Functions verified:
- _normalize_target
- _build_smb1_negotiate_request
- _parse_smb_response
- _normalize_security_flags
- _normalize_security_mode
- _build_banner
- _build_smb2_preauth_integrity_context
- _build_smb2_negotiate_request
- _parse_smb2_negotiate_contexts
- _parse_preauth_integrity_context
- _parse_encryption_capabilities
- _decode_smb2_capabilities
- _parse_smb2_response
- _build_smb2_banner

The oracle re-implements the SMB1/SMB2 negotiate wire layouts and the
documented security-mode/capability decoding using only stdlib,
independently of the implementation. The script runs silently on success,
prints mismatches on failure, and exits with non-zero code if any oracle
mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.smb import (
    DEFAULT_DIALECTS,
    DEFAULT_PORT,
    DEFAULT_SMB2_DIALECTS,
    SMB1_MAGIC,
    SMB2_MAGIC,
    SMB2_CIPHER_AES128_CCM,
    SMB2_CIPHER_AES128_GCM,
    SMB2_DIALECT_002,
    SMB2_DIALECT_21,
    SMB2_DIALECT_30,
    SMB2_DIALECT_302,
    SMB2_DIALECT_311,
    SMB2_DIALECT_WILDCARD,
    SMB2_ENCRYPTION_CAP,
    SMB2_HASH_SHA256,
    SMB2_HASH_SHA512,
    SMB2_PREAUTH_INTEGRITY,
    SMB2_SIGNING_ENABLED,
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
    _parse_encryption_capabilities,
    _parse_preauth_integrity_context,
    _parse_smb2_negotiate_contexts,
    _parse_smb2_response,
    _parse_smb_response,
)
from ethscan.target import TargetSpecError

_SMB1_HEADER_LEN = 32
_SMB2_HEADER_LEN = 64

_SMB1_SECURITY_BITS: tuple[tuple[int, str], ...] = (
    (0x01, "user_security"),
    (0x02, "challenge_response"),
    (0x04, "signing_enabled"),
    (0x08, "signing_required"),
)

_SMB2_DIALECT_NAMES: dict[int, str] = {
    SMB2_DIALECT_002: "SMB 2.0.2",
    SMB2_DIALECT_21: "SMB 2.1",
    SMB2_DIALECT_30: "SMB 3.0",
    SMB2_DIALECT_302: "SMB 3.0.2",
    SMB2_DIALECT_311: "SMB 3.1.1",
    SMB2_DIALECT_WILDCARD: "SMB 2.x (wildcard)",
}

_SMB2_CONTEXT_NAMES: dict[int, str] = {
    SMB2_PREAUTH_INTEGRITY: "preauth_integrity",
    SMB2_ENCRYPTION_CAP: "encryption",
}

_SMB2_HASH_NAMES: dict[int, str] = {
    SMB2_HASH_SHA512: "SHA-512",
    SMB2_HASH_SHA256: "SHA-256",
}

_SMB2_CIPHER_NAMES: dict[int, str] = {
    SMB2_CIPHER_AES128_CCM: "AES-128-CCM",
    SMB2_CIPHER_AES128_GCM: "AES-128-GCM",
}

_SMB2_CAPABILITY_FLAGS: list[tuple[int, str]] = [
    (0x00000001, "dfs"),
    (0x00000002, "leasing"),
    (0x00000004, "large_mtu"),
    (0x00000008, "multi_channel"),
    (0x00000010, "persistent_handles"),
    (0x00000020, "directory_leasing"),
    (0x00000040, "encryption"),
]

_SMB1_KEYS: set[str] = {
    "protocol",
    "command",
    "status",
    "dialect",
    "dialect_index",
    "security_mode",
    "security_flags",
    "user_security",
    "challenge_response",
    "signing_enabled",
    "signing_required",
    "challenge",
    "raw_preview",
    "error",
}

_SMB2_KEYS: set[str] = {
    "protocol",
    "command",
    "status",
    "structure_size",
    "security_mode",
    "signing_enabled",
    "signing_required",
    "dialect_revision",
    "dialect",
    "server_guid",
    "capabilities",
    "capability_flags",
    "max_transact_size",
    "max_read_size",
    "max_write_size",
    "negotiate_context_count",
    "negotiate_contexts",
    "raw_preview",
    "error",
}


# ---------------------------------------------------------------------------
# Independent SMB1 wire-layout oracles
# ---------------------------------------------------------------------------


def oracle_build_smb1_negotiate_request(dialects: tuple[str, ...]) -> bytes:
    """Oracle for _build_smb1_negotiate_request (raw SMB1 negotiate request)."""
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
    blob = b"".join(b"\x02" + d.encode("ascii", "replace") + b"\x00" for d in dialects)
    buf += struct.pack("<H", len(blob))
    buf += blob
    return bytes(buf)


def oracle_build_smb1_negotiate_response(
    *,
    dialect_index: int = 0,
    security_mode: int = 0,
    challenge: bytes = b"\x00" * 8,
    command: int = SMB_COM_NEGOTIATE,
    status: int = 0,
    word_count: int = 0x11,
) -> bytes:
    """Oracle-encoded SMB1 negotiate response (wire contract the parser must honour)."""
    header = bytearray()
    header += SMB1_MAGIC
    header += struct.pack("<B", command)
    header += struct.pack("<I", status)
    header += b"\x00" * 23
    assert len(header) == _SMB1_HEADER_LEN
    params = bytearray()
    params += struct.pack("<H", dialect_index)
    params += struct.pack("<B", security_mode)
    params += b"\x00" * 31
    assert len(params) == word_count * 2
    body = bytes(params) + struct.pack("<H", len(challenge)) + challenge
    return bytes(header) + bytes([word_count]) + body


def oracle_expected_smb1(
    message: bytes,
    dialect_index: int,
    security_mode: int,
    challenge: bytes,
    command: int,
    status: int,
) -> dict[str, Any]:
    if dialect_index == 0xFFFF:
        dialect = "(no common dialect)"
    elif dialect_index < len(DEFAULT_DIALECTS):
        dialect = DEFAULT_DIALECTS[dialect_index]
    else:
        dialect = f"unknown (index {dialect_index})"
    flags: list[str] = []
    for bit, name in _SMB1_SECURITY_BITS:
        if security_mode & bit:
            flags.append(name)
    return {
        "protocol": "SMB1",
        "command": command,
        "status": status,
        "dialect": dialect,
        "dialect_index": dialect_index,
        "security_mode": security_mode,
        "security_flags": flags,
        "user_security": bool(security_mode & 0x01),
        "challenge_response": bool(security_mode & 0x02),
        "signing_enabled": bool(security_mode & 0x04),
        "signing_required": bool(security_mode & 0x08),
        "challenge": challenge[:8].hex() if len(challenge) >= 8 else None,
        "raw_preview": message[:48].hex(),
        "error": None,
    }


# ---------------------------------------------------------------------------
# Independent SMB2 wire-layout oracles
# ---------------------------------------------------------------------------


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
    *,
    dialects: tuple[int, ...] = DEFAULT_SMB2_DIALECTS,
    security_mode: int = SMB2_SIGNING_ENABLED,
    capabilities: int = 0,
    client_guid: bytes = b"\x00" * 16,
    preauth_salt: bytes | None = None,
) -> bytes:
    """Oracle for _build_smb2_negotiate_request (raw SMB2 negotiate request)."""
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

    dialects_end = _SMB2_HEADER_LEN + len(body)
    pad = (8 - (dialects_end % 8)) % 8
    body += b"\x00" * pad

    if needs_preauth:
        salt = preauth_salt if preauth_salt is not None else bytes(32)
        context_data = oracle_build_smb2_preauth_integrity_context(salt)
        context_offset = dialects_end + pad
        body[ctx_field_off:ctx_field_off + 4] = struct.pack("<I", context_offset)
        body[ctx_field_off + 4:ctx_field_off + 6] = struct.pack("<H", 1)
        body[ctx_field_off + 6:ctx_field_off + 8] = b"\x00\x00"
        body += context_data
        body += b"\x00" * ((8 - (len(context_data) % 8)) % 8)

    buf += body
    return bytes(buf)


def oracle_build_smb2_negotiate_response(
    *,
    command: int = 0,
    status: int = 0,
    structure_size: int = 65,
    security_mode: int = 0,
    dialect_revision: int = SMB2_DIALECT_311,
    server_guid: bytes = b"\x11" * 16,
    capabilities: int = 0,
    max_transact_size: int = 1048576,
    max_read_size: int = 1048576,
    max_write_size: int = 1048576,
    negotiate_context_count: int = 0,
    negotiate_context_offset: int = 0,
    contexts: bytes = b"",
) -> bytes:
    """Oracle-encoded SMB2 negotiate response (wire contract the parser must honour)."""
    header = bytearray()
    header += SMB2_MAGIC
    header += struct.pack("<H", 64)
    header += struct.pack("<H", 0)
    header += struct.pack("<I", status)
    header += struct.pack("<H", command)
    header += struct.pack("<H", 0)
    header += struct.pack("<I", 0)
    header += struct.pack("<I", 0)
    header += struct.pack("<Q", 0)
    header += b"\x00" * 4
    header += b"\x00" * 4
    header += b"\x00" * 8
    header += b"\x00" * 16
    assert len(header) == _SMB2_HEADER_LEN

    body = bytearray()
    body += struct.pack("<H", structure_size)
    body += struct.pack("<H", security_mode)
    body += struct.pack("<H", dialect_revision)
    body += struct.pack("<H", negotiate_context_count)
    body += server_guid
    body += struct.pack("<I", capabilities)
    body += struct.pack("<I", max_transact_size)
    body += struct.pack("<I", max_read_size)
    body += struct.pack("<I", max_write_size)
    body += b"\x00" * 8
    body += b"\x00" * 8
    body += b"\x00" * 4
    body += struct.pack("<I", negotiate_context_offset)
    assert len(body) == 64

    return bytes(header) + bytes(body) + contexts


def oracle_expected_contexts(data: bytes, ctx_offset: int) -> list[dict[str, Any]]:
    contexts: list[dict[str, Any]] = []
    pos = ctx_offset
    while pos + 8 <= len(data):
        ctx_type = struct.unpack("<H", data[pos:pos + 2])[0]
        data_len = struct.unpack("<H", data[pos + 2:pos + 4])[0]
        ctx_data = data[pos + 8:pos + 8 + data_len]
        entry: dict[str, Any] = {
            "type": ctx_type,
            "type_name": _SMB2_CONTEXT_NAMES.get(ctx_type),
            "detail": None,
        }
        if ctx_type == SMB2_PREAUTH_INTEGRITY:
            entry["detail"] = oracle_expected_preauth(ctx_data)
        elif ctx_type == SMB2_ENCRYPTION_CAP:
            entry["detail"] = oracle_expected_encryption(ctx_data)
        contexts.append(entry)
        pos += 8 + data_len
        pos += (8 - (data_len % 8)) % 8
    return contexts


def oracle_expected_preauth(ctx_data: bytes) -> dict[str, Any]:
    if len(ctx_data) < 4:
        return {}
    hash_count = struct.unpack("<H", ctx_data[0:2])[0]
    salt_length = struct.unpack("<H", ctx_data[2:4])[0]
    algos: list[Any] = []
    off = 4
    available = (len(ctx_data) - 4) // 2
    for _ in range(min(hash_count, available)):
        algos.append(_SMB2_HASH_NAMES.get(struct.unpack("<H", ctx_data[off:off + 2])[0]))
        off += 2
    return {"hash_algorithms": algos, "salt_length": salt_length}


def oracle_expected_encryption(ctx_data: bytes) -> dict[str, Any]:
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


def oracle_expected_smb2(
    message: bytes,
    *,
    command: int = 0,
    status: int = 0,
    structure_size: int = 65,
    security_mode: int = 0,
    dialect_revision: int = SMB2_DIALECT_311,
    server_guid: bytes = b"\x11" * 16,
    capabilities: int = 0,
    max_transact_size: int = 1048576,
    max_read_size: int = 1048576,
    max_write_size: int = 1048576,
    negotiate_context_count: int = 0,
    negotiate_context_offset: int = 0,
) -> dict[str, Any]:
    flags = [name for bit, name in _SMB2_CAPABILITY_FLAGS if capabilities & bit]
    contexts: list[dict[str, Any]] = []
    if (
        negotiate_context_offset
        and negotiate_context_count
        and negotiate_context_offset + 8 <= len(message)
    ):
        contexts = oracle_expected_contexts(message, negotiate_context_offset)
    return {
        "protocol": "SMB2",
        "command": command,
        "status": status,
        "structure_size": structure_size,
        "security_mode": security_mode,
        "signing_enabled": bool(security_mode & 0x0001),
        "signing_required": bool(security_mode & 0x0002),
        "dialect_revision": dialect_revision,
        "dialect": _SMB2_DIALECT_NAMES.get(
            dialect_revision, f"unknown (0x{dialect_revision:04x})"
        ),
        "server_guid": server_guid.hex(),
        "capabilities": capabilities,
        "capability_flags": flags,
        "max_transact_size": max_transact_size,
        "max_read_size": max_read_size,
        "max_write_size": max_write_size,
        "negotiate_context_count": negotiate_context_count,
        "negotiate_contexts": contexts,
        "raw_preview": message[:48].hex(),
        "error": None,
    }


# ---------------------------------------------------------------------------
# Hostile input generators
# ---------------------------------------------------------------------------


class Smb1Case(NamedTuple):
    message: bytes
    desc: str


class Smb2Case(NamedTuple):
    message: bytes
    desc: str


def generate_smb1_inputs() -> list[Smb1Case]:
    cases: list[Smb1Case] = []
    challenges = [b"", b"\x01\x02\x03", b"\xaa" * 7, b"\xbb" * 8, b"\xcc" * 40]
    for dialect_index in [0, 1, 2, 3, 9, 0xFFFF]:
        for security_mode in range(16):
            for challenge in challenges:
                cases.append(
                    Smb1Case(
                        oracle_build_smb1_negotiate_response(
                            dialect_index=dialect_index,
                            security_mode=security_mode,
                            challenge=challenge,
                        ),
                        f"smb1_dialect_{dialect_index}_mode_{security_mode}_challenge_{len(challenge)}",
                    )
                )
    for command in [0, SMB_COM_NEGOTIATE, 0xFF]:
        for status in [0, 0xC0000022, 2**32 - 1]:
            cases.append(
                Smb1Case(
                    oracle_build_smb1_negotiate_response(
                        command=command, status=status, challenge=b"\xee" * 8
                    ),
                    f"smb1_command_{command}_status_{status}",
                )
            )
    rng = random.Random(20261218)
    alphabet = "abcXYZ019 ._/-:@,+=\xff\xfe"
    for i in range(300):
        dialects = tuple(
            "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
            for _ in range(rng.randint(0, 6))
        )
        cases.append(
            Smb1Case(
                oracle_build_smb1_negotiate_request(dialects),
                f"smb1_request_random_{i}",
            )
        )
    for cut in range(1, len(oracle_build_smb1_negotiate_response(challenge=b"\xcc" * 40))):
        cases.append(
            Smb1Case(
                oracle_build_smb1_negotiate_response(challenge=b"\xcc" * 40)[:cut],
                f"smb1_truncated_cut_{cut}",
            )
        )
    for length in range(0, 41):
        cases.append(Smb1Case(b"\x00" * length, f"smb1_short_zeros_{length}"))
    for _ in range(300):
        cases.append(
            Smb1Case(
                bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 200))),
                "smb1_random_bytes",
            )
        )
    cases.append(Smb1Case(b"\xff" * 64, "smb1_all_ff_64"))
    cases.append(Smb1Case(b"\xff" * 300, "smb1_all_ff_300"))
    cases.append(Smb1Case(b"\x00" * 300, "smb1_all_zero_300"))
    cases.append(Smb1Case(bytes([0, 1, 9, 10, 13, 31, 127]) * 10, "smb1_control_chars"))
    cases.append(Smb1Case(bytes([0x80, 0x81, 0xFE, 0xFF]) * 20, "smb1_high_bytes"))
    full = oracle_build_smb1_negotiate_response(challenge=b"\xcc" * 40)
    cases.append(Smb1Case(full + b"\x00" * 50, "smb1_well_formed_plus_garbage"))
    cases.append(Smb1Case(full + full, "smb1_two_concatenated_messages"))
    return cases


def generate_smb2_inputs() -> list[Smb2Case]:
    cases: list[Smb2Case] = []
    base = oracle_build_smb2_negotiate_response(
        security_mode=0x0001,
        dialect_revision=SMB2_DIALECT_21,
        capabilities=0x00000041,
        server_guid=bytes(range(16)),
        max_transact_size=0x1000,
        max_read_size=0x2000,
        max_write_size=0x3000,
    )
    preauth_ctx = (
        oracle_build_smb2_preauth_integrity_context(b"\xab" * 32)
        + b"\x00" * ((8 - (len(oracle_build_smb2_preauth_integrity_context(b"\xab" * 32)) % 8)) % 8)
    )
    enc_ctx = (
        oracle_build_encryption_context_raw([SMB2_CIPHER_AES128_CCM, SMB2_CIPHER_AES128_GCM])
        + b"\x00" * ((8 - (len(oracle_build_encryption_context_raw([SMB2_CIPHER_AES128_CCM, SMB2_CIPHER_AES128_GCM])) % 8)) % 8)
    )
    ctx_block = preauth_ctx + enc_ctx
    cases.append(
        Smb2Case(
            oracle_build_smb2_negotiate_response(
                negotiate_context_count=2,
                negotiate_context_offset=_SMB2_HEADER_LEN + 64,
                contexts=ctx_block,
            ),
            "smb2_with_contexts",
        )
    )
    for dialect_revision in [
        SMB2_DIALECT_002,
        SMB2_DIALECT_21,
        SMB2_DIALECT_30,
        SMB2_DIALECT_302,
        SMB2_DIALECT_311,
        SMB2_DIALECT_WILDCARD,
        0x0999,
    ]:
        cases.append(
            Smb2Case(
                oracle_build_smb2_negotiate_response(dialect_revision=dialect_revision),
                f"smb2_dialect_{dialect_revision:04x}",
            )
        )
    for security_mode in [0x0000, 0x0001, 0x0002, 0x0003, 0x0007]:
        cases.append(
            Smb2Case(
                oracle_build_smb2_negotiate_response(security_mode=security_mode),
                f"smb2_security_mode_{security_mode:04x}",
            )
        )
    for capabilities in [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x7F, 0x55, 0x2A, 0xFFFFFFFF]:
        cases.append(
            Smb2Case(
                oracle_build_smb2_negotiate_response(capabilities=capabilities),
                f"smb2_capabilities_{capabilities:08x}",
            )
        )
    cases.append(
        Smb2Case(
            oracle_build_smb2_negotiate_response(
                command=0, status=0xC0000022, structure_size=65
            ),
            "smb2_command_status",
        )
    )
    unknown_ctx = oracle_build_unknown_context_raw(0x0009, b"\xde\xad\xbe\xef")
    cases.append(
        Smb2Case(
            oracle_build_smb2_negotiate_response(
                negotiate_context_count=1,
                negotiate_context_offset=_SMB2_HEADER_LEN + 64,
                contexts=unknown_ctx,
            ),
            "smb2_unknown_context",
        )
    )
    rng = random.Random(20261218)
    for i in range(300):
        cases.append(
            Smb2Case(
                bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 256))),
                f"smb2_random_bytes_{i}",
            )
        )
    for cut in range(1, len(base) + 1):
        cases.append(Smb2Case(base[:cut], f"smb2_truncated_cut_{cut}"))
    for length in range(0, 41):
        cases.append(Smb2Case(b"\x00" * length, f"smb2_short_zeros_{length}"))
    cases.append(Smb2Case(b"\xff" * 64, "smb2_all_ff_64"))
    cases.append(Smb2Case(b"\x00" * 300, "smb2_all_zero_300"))
    cases.append(Smb2Case(base + b"\x00" * 50, "smb2_well_formed_plus_garbage"))
    return cases


def oracle_build_encryption_context_raw(ciphers: list[int]) -> bytes:
    data = struct.pack("<H", len(ciphers))
    for cipher in ciphers:
        data += struct.pack("<H", cipher)
    ctx = bytearray()
    ctx += struct.pack("<H", SMB2_ENCRYPTION_CAP)
    ctx += struct.pack("<H", len(data))
    ctx += b"\x00" * 4
    ctx += data
    return bytes(ctx)


def oracle_build_unknown_context_raw(ctx_type: int, payload: bytes) -> bytes:
    ctx = bytearray()
    ctx += struct.pack("<H", ctx_type)
    ctx += struct.pack("<H", len(payload))
    ctx += b"\x00" * 4
    ctx += payload
    return bytes(ctx)


# ---------------------------------------------------------------------------
# Verification functions
# ---------------------------------------------------------------------------


def verify_build_smb1_negotiate_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    dialect_sets: list[tuple[str, ...]] = [
        (),
        ("NT LM 0.12",),
        ("Samba", "Core", "CorePlus"),
        DEFAULT_DIALECTS,
        ("\xff\xfeWeirdDialect",),
        ("A" * 40,),
        ("NT LM 0.12", "NT LM 0.12"),
    ]
    for dialects in dialect_sets:
        label = f"_build_smb1_negotiate_request({dialects!r})"
        try:
            ours = _build_smb1_negotiate_request(dialects)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb1_negotiate_request(dialects)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_parse_smb_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_smb1_inputs():
        label = f"_parse_smb_response({case.desc})"
        try:
            ours = _parse_smb_response(case.message)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        if set(ours) != _SMB1_KEYS:
            mismatches.append((label, f"KEYS {sorted(ours)}", "expected SMB1 key set"))
            continue
        if not isinstance(ours["security_flags"], list):
            mismatches.append((label, f"security_flags {type(ours['security_flags'])}", "list"))
            continue
        if ours["error"] is not None and not isinstance(ours["error"], str):
            mismatches.append((label, f"error {type(ours['error'])}", "str or None"))
            continue
        if case.desc.startswith("smb1_truncated") or not case.desc.startswith("smb1_"):
            continue
        if case.desc.startswith("smb1_request_random") or case.desc.startswith("smb1_random_bytes"):
            continue
        if case.desc.startswith("smb1_short_zeros"):
            continue
        if case.desc.startswith("smb1_all_") or case.desc.startswith("smb1_control") or case.desc.startswith("smb1_high"):
            continue
        if case.desc.startswith("smb1_well_formed_plus_garbage") or case.desc.startswith("smb1_two_concatenated"):
            continue
        # Well-formed cases: exact field equality with the oracle.
        expected = oracle_expected_smb1(
            case.message,
            _dialect_index_of(case.message),
            _security_mode_of(case.message),
            _challenge_of(case.message),
            case.message[4] if len(case.message) > 4 else 0,
            struct.unpack("<I", case.message[5:9])[0] if len(case.message) >= 9 else 0,
        )
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def _dialect_index_of(message: bytes) -> int:
    if len(message) < 35:
        return 0
    return struct.unpack("<H", message[33:35])[0]


def _security_mode_of(message: bytes) -> int:
    if len(message) < 36:
        return 0
    return message[35]


def _challenge_of(message: bytes) -> bytes:
    if len(message) < 71:
        return b""
    bytecount = struct.unpack("<H", message[67:69])[0] if len(message) >= 69 else 0
    return message[69:69 + bytecount]


def verify_normalize_security_flags() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    well_formed = ["user_security", "challenge_response", "signing_enabled", "signing_required"]
    hostile = [
        None,
        "user_security",
        "plain string",
        3.14,
        True,
        [],
        {},
        b"\x01\x02",
        object(),
        ["user_security", 5, None],
        ("a", "b"),
        ["user_security", ["nested"]],
    ]
    for value in hostile:
        label = f"_normalize_security_flags({value!r})"
        try:
            ours = _normalize_security_flags(value)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, list) or not all(isinstance(item, str) for item in ours):
            mismatches.append((label, repr(ours), "list of str"))
            continue
    ours = _normalize_security_flags(well_formed)
    expected = list(well_formed)
    if ours != expected:
        mismatches.append(("_normalize_security_flags(well_formed)", repr(ours), repr(expected)))
    ours = _normalize_security_flags([])
    if ours != []:
        mismatches.append(("_normalize_security_flags([])", repr(ours), "[]"))
    return mismatches


def verify_normalize_security_mode() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    hostile = [None, "0x0f", 3.14, [], {}, b"\x01", object(), ""]
    for value in hostile:
        label = f"_normalize_security_mode({value!r})"
        try:
            ours = _normalize_security_mode(value)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, int) or isinstance(ours, bool):
            mismatches.append((label, repr(ours), "int (not bool)"))
            continue
        if ours != 0:
            mismatches.append((label, repr(ours), "0"))
    for value in [True, False]:
        label = f"_normalize_security_mode({value!r})"
        ours = _normalize_security_mode(value)
        if ours != int(value):
            mismatches.append((label, repr(ours), repr(int(value))))
    for value in [0, 0x0F, 0xFFFF, -1, 2**32 - 1]:
        label = f"_normalize_security_mode({value!r})"
        ours = _normalize_security_mode(value)
        if ours != value:
            mismatches.append((label, repr(ours), repr(value)))
    return mismatches


def verify_build_banner() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    base = {
        "protocol": "SMB1",
        "dialect": "NT LM 0.12",
        "signing_required": True,
        "signing_enabled": False,
        "challenge_response": True,
        "challenge": "ab",
    }
    cases = [
        ("signing_required", dict(base, signing_required=True, signing_enabled=False), "SMB1 negotiate OK; dialect=NT LM 0.12, signing=required, auth=challenge-response, challenge present"),
        ("signing_enabled", dict(base, signing_required=False, signing_enabled=True), "SMB1 negotiate OK; dialect=NT LM 0.12, signing=enabled, auth=challenge-response, challenge present"),
        ("signing_disabled", dict(base, signing_required=False, signing_enabled=False, challenge_response=False), "SMB1 negotiate OK; dialect=NT LM 0.12, signing=disabled, auth=plaintext, challenge present"),
        ("no_challenge", dict(base, challenge=None), "SMB1 negotiate OK; dialect=NT LM 0.12, signing=required, auth=challenge-response"),
        ("no_common_dialect", dict(base, dialect="(no common dialect)"), "SMB1 endpoint responded; no common dialect agreed"),
        ("not_smb1", dict(base, protocol="SMB2"), None),
        ("unknown_dialect", dict(base, dialect="unknown (index 9)"), "SMB1 negotiate OK; dialect=unknown (index 9), signing=required, auth=challenge-response, challenge present"),
    ]
    for label, parsed, expected in cases:
        label_full = f"_build_banner({label})"
        try:
            ours = _build_banner(parsed)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label_full, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if ours != expected:
            mismatches.append((label_full, repr(ours), repr(expected)))
    return mismatches


def verify_build_smb2_banner() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    base = {
        "protocol": "SMB2",
        "dialect": "SMB 3.1.1",
        "signing_required": False,
        "signing_enabled": True,
        "capability_flags": ["dfs", "encryption"],
        "server_guid": "11" * 16,
    }
    cases = [
        ("full", dict(base), "SMB2 negotiate OK; dialect=SMB 3.1.1, signing=enabled, caps=dfs,encryption, guid present"),
        ("signing_required", dict(base, signing_required=True, signing_enabled=False), "SMB2 negotiate OK; dialect=SMB 3.1.1, signing=required, caps=dfs,encryption, guid present"),
        ("no_caps", dict(base, capability_flags=[]), "SMB2 negotiate OK; dialect=SMB 3.1.1, signing=enabled, guid present"),
        ("no_guid", dict(base, server_guid=None), "SMB2 negotiate OK; dialect=SMB 3.1.1, signing=enabled, caps=dfs,encryption"),
        ("not_smb2", dict(base, protocol="SMB1"), None),
    ]
    for label, parsed, expected in cases:
        label_full = f"_build_smb2_banner({label})"
        try:
            ours = _build_smb2_banner(parsed)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label_full, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if ours != expected:
            mismatches.append((label_full, repr(ours), repr(expected)))
    return mismatches


def verify_parse_smb2_response() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_smb2_inputs():
        label = f"_parse_smb2_response({case.desc})"
        try:
            ours = _parse_smb2_response(case.message)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue
        if set(ours) != _SMB2_KEYS:
            mismatches.append((label, f"KEYS {sorted(ours)}", "expected SMB2 key set"))
            continue
        if not isinstance(ours["capability_flags"], list):
            mismatches.append((label, f"capability_flags {type(ours['capability_flags'])}", "list"))
            continue
        if not isinstance(ours["negotiate_contexts"], list):
            mismatches.append((label, f"negotiate_contexts {type(ours['negotiate_contexts'])}", "list"))
            continue
        if ours["error"] is not None and not isinstance(ours["error"], str):
            mismatches.append((label, f"error {type(ours['error'])}", "str or None"))
            continue
        if not case.desc.startswith("smb2_"):
            continue
        if case.desc.startswith("smb2_random_bytes") or case.desc.startswith("smb2_short_zeros"):
            continue
        if case.desc.startswith("smb2_all_") or case.desc.startswith("smb2_well_formed_plus_garbage"):
            continue
        expected = _expected_from_case(case)
        if expected is not None and ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def _expected_from_case(case: Smb2Case) -> dict[str, Any] | None:
    message = case.message
    desc = case.desc
    if desc == "smb2_with_contexts":
        return oracle_expected_smb2(
            message,
            command=0,
            status=0,
            structure_size=65,
            security_mode=0,
            dialect_revision=SMB2_DIALECT_311,
            server_guid=b"\x11" * 16,
            capabilities=0,
            max_transact_size=1048576,
            max_read_size=1048576,
            max_write_size=1048576,
            negotiate_context_count=2,
            negotiate_context_offset=_SMB2_HEADER_LEN + 64,
        )
    if desc.startswith("smb2_dialect_"):
        revision = int(desc.rsplit("_", 1)[1], 16)
        return oracle_expected_smb2(message, dialect_revision=revision)
    if desc.startswith("smb2_security_mode_"):
        mode = int(desc.rsplit("_", 1)[1], 16)
        return oracle_expected_smb2(message, security_mode=mode)
    if desc.startswith("smb2_capabilities_"):
        caps = int(desc.rsplit("_", 1)[1], 16)
        return oracle_expected_smb2(message, capabilities=caps)
    if desc == "smb2_command_status":
        return oracle_expected_smb2(message, command=0, status=0xC0000022)
    if desc == "smb2_unknown_context":
        return oracle_expected_smb2(
            message,
            negotiate_context_count=1,
            negotiate_context_offset=_SMB2_HEADER_LEN + 64,
        )
    return None


def verify_smb2_context_subparsers() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    preauth_data = (
        struct.pack("<H", 2)
        + struct.pack("<H", 16)
        + struct.pack("<H", SMB2_HASH_SHA512)
        + struct.pack("<H", SMB2_HASH_SHA256)
        + b"\xab" * 16
    )
    expected_preauth = {
        "hash_algorithms": ["SHA-512", "SHA-256"],
        "salt_length": 16,
    }
    ours = _parse_preauth_integrity_context(preauth_data)
    if ours != expected_preauth:
        mismatches.append(("_parse_preauth_integrity_context(known)", repr(ours), repr(expected_preauth)))
    ours = _parse_preauth_integrity_context(b"")
    if ours != {}:
        mismatches.append(("_parse_preauth_integrity_context(empty)", repr(ours), "{}"))
    ours = _parse_preauth_integrity_context(b"\x00\x00")
    if ours != {}:
        mismatches.append(("_parse_preauth_integrity_context(too_short)", repr(ours), "{}"))

    enc_data = (
        struct.pack("<H", 3)
        + struct.pack("<H", SMB2_CIPHER_AES128_CCM)
        + struct.pack("<H", SMB2_CIPHER_AES128_GCM)
        + struct.pack("<H", 0xFFFF)
    )
    expected_enc = {"ciphers": ["AES-128-CCM", "AES-128-GCM", None]}
    ours = _parse_encryption_capabilities(enc_data)
    if ours != expected_enc:
        mismatches.append(("_parse_encryption_capabilities(known)", repr(ours), repr(expected_enc)))
    ours = _parse_encryption_capabilities(b"")
    if ours != {}:
        mismatches.append(("_parse_encryption_capabilities(empty)", repr(ours), "{}"))

    ctx_block = (
        oracle_build_smb2_preauth_integrity_context(b"\xab" * 32)
        + b"\x00" * ((8 - (len(oracle_build_smb2_preauth_integrity_context(b"\xab" * 32)) % 8)) % 8)
    )
    ctx_block += (
        oracle_build_encryption_context_raw([SMB2_CIPHER_AES128_CCM])
        + b"\x00" * ((8 - (len(oracle_build_encryption_context_raw([SMB2_CIPHER_AES128_CCM])) % 8)) % 8)
    )
    expected_contexts = oracle_expected_contexts(ctx_block, 0)
    parsed_ctxs = _parse_smb2_negotiate_contexts(ctx_block, 0)
    if parsed_ctxs != expected_contexts:
        mismatches.append(("_parse_smb2_negotiate_contexts(known)", repr(parsed_ctxs), repr(expected_contexts)))
    parsed_ctxs = _parse_smb2_negotiate_contexts(b"", 0)
    if parsed_ctxs != []:
        mismatches.append(("_parse_smb2_negotiate_contexts(empty)", repr(parsed_ctxs), "[]"))
    parsed_ctxs = _parse_smb2_negotiate_contexts(bytes((7 * i + 3) % 256 for i in range(20)), 5)
    if not isinstance(parsed_ctxs, list):
        mismatches.append(("_parse_smb2_negotiate_contexts(hostile_offset)", f"NON_LIST {type(parsed_ctxs)}", "list"))
    for length in [0, 1, 7, 64, 200]:
        blob = bytes(random.Random(7).randint(0, 255) for _ in range(length))
        parsed_ctxs = _parse_smb2_negotiate_contexts(blob, random.Random(7).randint(0, length))
        if not isinstance(parsed_ctxs, list):
            mismatches.append((f"_parse_smb2_negotiate_contexts(fuzz_{length})", f"NON_LIST {type(parsed_ctxs)}", "list"))
    return mismatches


def verify_decode_smb2_capabilities() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for capabilities in [0, 1, 2, 4, 8, 16, 32, 64, 0x7F, 0x55, 0x2A, 0xFFFFFFFF, 2**32 - 1]:
        label = f"_decode_smb2_capabilities({capabilities})"
        ours = _decode_smb2_capabilities(capabilities)
        expected = [name for bit, name in _SMB2_CAPABILITY_FLAGS if capabilities & bit]
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


def verify_normalize_target() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    valid: list[tuple[str, tuple[str, int]]] = [
        ("192.168.1.5", ("192.168.1.5", DEFAULT_PORT)),
        ("192.168.1.5:1445", ("192.168.1.5", 1445)),
        ("localhost:445", ("localhost", 445)),
        ("[::1]:445", ("::1", 445)),
        ("[::1]", ("::1", DEFAULT_PORT)),
        ("::1", ("::1", DEFAULT_PORT)),
        ("fe80::1%eth0", ("fe80::1%eth0", DEFAULT_PORT)),
        ("smb://server:445/share", ("server", 445)),
        ("smb://server", ("server", DEFAULT_PORT)),
        ("smb://[::1]:445/", ("::1", 445)),
        ("  10.0.0.1:9999  ", ("10.0.0.1", 9999)),
    ]
    invalid = ["", "   ", "://", "bad:port", "10.0.0.1:99999", "smb://bad:x", "[::1]:notaport"]
    for target, expected in valid:
        label = f"_normalize_target({target!r})"
        try:
            ours = _normalize_target(target)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}: {exc}", "NO_EXCEPTION"))
            continue
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    for target in invalid:
        label = f"_normalize_target({target!r})"
        try:
            ours = _normalize_target(target)
        except TargetSpecError:
            continue
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}: {exc}", "TargetSpecError"))
            continue
        mismatches.append((label, repr(ours), "TargetSpecError"))
    return mismatches


def verify_build_smb2_negotiate_request() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    salt = bytes(range(1, 33))
    cases: list[tuple[str, tuple, dict[str, Any]]] = [
        ("default", (),
        {"dialects": DEFAULT_SMB2_DIALECTS, "security_mode": SMB2_SIGNING_ENABLED, "capabilities": 0, "client_guid": b"\x00" * 16, "preauth_salt": salt}),
        ("single_202", (), {"dialects": (SMB2_DIALECT_002,)}),
        ("wildcard", (), {"dialects": (SMB2_DIALECT_WILDCARD,)}),
        ("full", (), {"dialects": (SMB2_DIALECT_311, SMB2_DIALECT_21), "security_mode": 0x0003, "capabilities": 0x00000041, "client_guid": bytes(range(16)), "preauth_salt": salt}),
        ("no_preauth", (), {"dialects": (SMB2_DIALECT_30, SMB2_DIALECT_302)}),
        ("all_caps", (), {"capabilities": 0xFFFFFFFF, "preauth_salt": salt}),
    ]
    for label, _unused, kwargs in cases:
        label_full = f"_build_smb2_negotiate_request({label})"
        try:
            ours = _build_smb2_negotiate_request(**kwargs)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label_full, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb2_negotiate_request(**kwargs)
        if ours != expected:
            mismatches.append((label_full, repr(ours), repr(expected)))
    return mismatches


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_smb1_negotiate_request", verify_build_smb1_negotiate_request()),
        ("_parse_smb_response", verify_parse_smb_response()),
        ("_normalize_security_flags", verify_normalize_security_flags()),
        ("_normalize_security_mode", verify_normalize_security_mode()),
        ("_build_banner", verify_build_banner()),
        ("_build_smb2_banner", verify_build_smb2_banner()),
        ("_parse_smb2_response", verify_parse_smb2_response()),
        ("_parse_smb2_negotiate_contexts / sub-parsers", verify_smb2_context_subparsers()),
        ("_decode_smb2_capabilities", verify_decode_smb2_capabilities()),
        ("_normalize_target", verify_normalize_target()),
        ("_build_smb2_negotiate_request", verify_build_smb2_negotiate_request()),
        ("_build_smb2_preauth_integrity_context", verify_build_smb2_preauth_integrity_contexts()),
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


def verify_build_smb2_preauth_integrity_contexts() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    salts = [b"", b"\x00" * 16, b"\xab" * 32, bytes(range(256))[:32], bytes(32)]
    for salt in salts:
        label = f"_build_smb2_preauth_integrity_context(salt_len={len(salt)})"
        try:
            ours = _build_smb2_preauth_integrity_context(salt)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_build_smb2_preauth_integrity_context(salt)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))
    return mismatches


if __name__ == "__main__":
    sys.exit(main())
