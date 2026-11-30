"""Property tests locking the ``smb`` response parsers.

``_parse_smb_response`` decodes an SMB1 ``SMB_COM_NEGOTIATE`` response and
``_parse_smb2_response`` decodes an SMB2 ``SMB2_NEGOTIATE`` response (plus the
``_parse_smb2_negotiate_contexts`` / ``_parse_preauth_integrity_context`` /
``_parse_encryption_capabilities`` sub-parsers). The existing ``test_smb*``
tests only exercise a handful of fixed examples, so a regression in dialect /
security-mode / capability / negotiate-context extraction would still pass them.

These tests use *independent* from-scratch encoders (none call any ``ethscan``
helper): a structured response is encoded, then the parser must reproduce
exactly the expected dict. A hostile-byte fuzz plus an exhaustive truncation
sweep prove the parsers only ever return a dict/list (never raise
``IndexError``/``struct.error``/etc.) on attacker-controlled input.
"""

from __future__ import annotations

import random
import struct
from typing import Any

import pytest

from ethscan.smb import (
    DEFAULT_DIALECTS,
    SMB1_MAGIC,
    SMB2_MAGIC,
    SMB2_CIPHER_AES128_CCM,
    SMB2_CIPHER_AES128_GCM,
    SMB2_DIALECT_002,
    SMB2_DIALECT_21,
    SMB2_DIALECT_30,
    SMB2_DIALECT_302,
    SMB2_DIALECT_311,
    SMB2_ENCRYPTION_CAP,
    SMB2_HASH_SHA256,
    SMB2_HASH_SHA512,
    SMB2_PREAUTH_INTEGRITY,
    SMB_COM_NEGOTIATE,
    _parse_encryption_capabilities,
    _parse_preauth_integrity_context,
    _parse_smb2_negotiate_contexts,
    _parse_smb2_response,
    _parse_smb_response,
)

_PROPERTY_SEED = 20261132

# Independent copies of the protocol name tables (the wire contract the parsers
# must honour). Kept local so the test does not call any ethscan mapping helper.
_SMB2_DIALECT_NAMES: dict[int, str] = {
    SMB2_DIALECT_002: "SMB 2.0.2",
    SMB2_DIALECT_21: "SMB 2.1",
    SMB2_DIALECT_30: "SMB 3.0",
    SMB2_DIALECT_302: "SMB 3.0.2",
    SMB2_DIALECT_311: "SMB 3.1.1",
    0x02FF: "SMB 2.x (wildcard)",
}

# Ordered (bit, name) capability table, matching MS-SMB2 2.2.3 / 2.2.5 order.
_SMB2_CAPABILITY_FLAGS: list[tuple[int, str]] = [
    (0x00000001, "dfs"),
    (0x00000002, "leasing"),
    (0x00000004, "large_mtu"),
    (0x00000008, "multi_channel"),
    (0x00000010, "persistent_handles"),
    (0x00000020, "directory_leasing"),
    (0x00000040, "encryption"),
]

_SMB2_HASH_NAMES: dict[int, str] = {
    SMB2_HASH_SHA512: "SHA-512",
    SMB2_HASH_SHA256: "SHA-256",
}

_SMB2_CIPHER_NAMES: dict[int, str] = {
    SMB2_CIPHER_AES128_CCM: "AES-128-CCM",
    SMB2_CIPHER_AES128_GCM: "AES-128-GCM",
}

_SMB2_CONTEXT_NAMES: dict[int, str] = {
    SMB2_PREAUTH_INTEGRITY: "preauth_integrity",
    SMB2_ENCRYPTION_CAP: "encryption",
}

_SMB1_SECURITY_BITS: list[tuple[int, str, str]] = [
    (0x01, "user_security", "user_security"),
    (0x02, "challenge_response", "challenge_response"),
    (0x04, "signing_enabled", "signing_enabled"),
    (0x08, "signing_required", "signing_required"),
]


# ---------------------------------------------------------------------------
# Independent encoders (from scratch; no ethscan helper called)
# ---------------------------------------------------------------------------


def _build_smb1_response(
    dialect_index: int,
    security_mode: int,
    data: bytes,
    *,
    command: int = SMB_COM_NEGOTIATE,
    status: int = 0,
) -> bytes:
    """Build a raw SMB1 ``SMB_COM_NEGOTIATE`` response message."""
    header = (
        SMB1_MAGIC
        + bytes([command])
        + struct.pack("<I", status)
        + b"\x00" * 23
    )
    assert len(header) == 32
    # 17 parameter words: DialectIndex(2) + SecurityMode(1) + 31 reserved bytes.
    params = struct.pack("<H", dialect_index) + bytes([security_mode]) + b"\x00" * 31
    return header + bytes([0x11]) + params + struct.pack("<H", len(data)) + data


def _build_smb2_header(*, command: int = 0, status: int = 0) -> bytes:
    header = bytearray()
    header += SMB2_MAGIC
    header += struct.pack("<H", 64)          # StructureSize
    header += struct.pack("<H", 0)           # CreditCharge
    header += struct.pack("<I", status)      # Status
    header += struct.pack("<H", command)     # Command
    header += struct.pack("<H", 0)           # CreditRequest
    header += struct.pack("<I", 0)           # Flags
    header += struct.pack("<I", 0)           # NextCommand
    header += struct.pack("<Q", 0)           # MessageId
    header += b"\x00" * 4                    # ProcessId
    header += b"\x00" * 4                    # TreeId
    header += b"\x00" * 8                    # SessionId
    header += b"\x00" * 16                   # Signature
    assert len(header) == 64
    return bytes(header)


def _build_smb2_body(
    *,
    structure_size: int = 65,
    security_mode: int = 0,
    dialect_revision: int = SMB2_DIALECT_311,
    negotiate_context_count: int = 0,
    server_guid: bytes = b"\x11" * 16,
    capabilities: int = 0,
    max_transact: int = 1048576,
    max_read: int = 1048576,
    max_write: int = 1048576,
    negotiate_context_offset: int = 0,
) -> bytes:
    body = bytearray()
    body += struct.pack("<H", structure_size)
    body += struct.pack("<H", security_mode)
    body += struct.pack("<H", dialect_revision)
    body += struct.pack("<H", negotiate_context_count)
    body += server_guid
    body += struct.pack("<I", capabilities)
    body += struct.pack("<I", max_transact)
    body += struct.pack("<I", max_read)
    body += struct.pack("<I", max_write)
    body += b"\x00" * 8                       # SystemTime
    body += b"\x00" * 8                       # ServerStartTime
    body += b"\x00" * 4                       # Buffer
    body += struct.pack("<I", negotiate_context_offset)
    assert len(body) == 64
    return bytes(body)


def _build_preauth_context(hash_algorithms: list[int], salt: bytes) -> bytes:
    data = struct.pack("<H", len(hash_algorithms)) + struct.pack("<H", len(salt))
    for algo in hash_algorithms:
        data += struct.pack("<H", algo)
    data += salt
    ctx = (
        struct.pack("<H", SMB2_PREAUTH_INTEGRITY)
        + struct.pack("<H", len(data))
        + b"\x00" * 4
        + data
    )
    ctx += b"\x00" * ((8 - (len(ctx) % 8)) % 8)
    return ctx


def _build_encryption_context(ciphers: list[int]) -> bytes:
    data = struct.pack("<H", len(ciphers))
    for cipher in ciphers:
        data += struct.pack("<H", cipher)
    ctx = (
        struct.pack("<H", SMB2_ENCRYPTION_CAP)
        + struct.pack("<H", len(data))
        + b"\x00" * 4
        + data
    )
    ctx += b"\x00" * ((8 - (len(ctx) % 8)) % 8)
    return ctx


def _build_unknown_context(ctx_type: int, payload: bytes) -> bytes:
    ctx = (
        struct.pack("<H", ctx_type)
        + struct.pack("<H", len(payload))
        + b"\x00" * 4
        + payload
    )
    ctx += b"\x00" * ((8 - (len(ctx) % 8)) % 8)
    return ctx


# ---------------------------------------------------------------------------
# Independent oracles (expected dicts, computed without ethscan helpers)
# ---------------------------------------------------------------------------


def _expected_smb1(
    message: bytes, dialect_index: int, security_mode: int, data: bytes
) -> dict[str, Any]:
    if dialect_index == 0xFFFF:
        dialect: str | None = "(no common dialect)"
    elif dialect_index < len(DEFAULT_DIALECTS):
        dialect = DEFAULT_DIALECTS[dialect_index]
    else:
        dialect = f"unknown (index {dialect_index})"
    flags: list[str] = []
    expected: dict[str, Any] = {
        "protocol": "SMB1",
        "command": SMB_COM_NEGOTIATE,
        "status": 0,
        "dialect": dialect,
        "dialect_index": dialect_index,
        "security_mode": security_mode,
        "security_flags": flags,
        "user_security": False,
        "challenge_response": False,
        "signing_enabled": False,
        "signing_required": False,
        "challenge": data[:8].hex() if len(data) >= 8 else None,
        "raw_preview": message[:48].hex(),
        "error": None,
    }
    for bit, attr, flag in _SMB1_SECURITY_BITS:
        if security_mode & bit:
            expected[attr] = True
            flags.append(flag)
    return expected


def _expected_preauth(ctx_data: bytes) -> dict[str, Any]:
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


def _expected_encryption(ctx_data: bytes) -> dict[str, Any]:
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


def _expected_contexts(data: bytes, ctx_offset: int) -> list[dict[str, Any]]:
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
            entry["detail"] = _expected_preauth(ctx_data)
        elif ctx_type == SMB2_ENCRYPTION_CAP:
            entry["detail"] = _expected_encryption(ctx_data)
        contexts.append(entry)
        pos += 8 + data_len
        pos += (8 - (data_len % 8)) % 8
    return contexts


def _expected_smb2(
    message: bytes,
    *,
    command: int,
    status: int,
    structure_size: int,
    security_mode: int,
    dialect_revision: int,
    server_guid: bytes,
    capabilities: int,
    max_transact: int,
    max_read: int,
    max_write: int,
    negotiate_context_count: int,
    negotiate_context_offset: int,
) -> dict[str, Any]:
    flags = [name for bit, name in _SMB2_CAPABILITY_FLAGS if capabilities & bit]
    contexts: list[dict[str, Any]] = []
    if (
        negotiate_context_offset
        and negotiate_context_count
        and negotiate_context_offset + 8 <= len(message)
    ):
        contexts = _expected_contexts(message, negotiate_context_offset)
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
        "max_transact_size": max_transact,
        "max_read_size": max_read,
        "max_write_size": max_write,
        "negotiate_context_count": negotiate_context_count,
        "negotiate_contexts": contexts,
        "raw_preview": message[:48].hex(),
        "error": None,
    }


def _assemble_smb2(
    *,
    command: int = 0,
    status: int = 0,
    structure_size: int = 65,
    security_mode: int = 0,
    dialect_revision: int = SMB2_DIALECT_311,
    server_guid: bytes = b"\x11" * 16,
    capabilities: int = 0,
    max_transact: int = 1048576,
    max_read: int = 1048576,
    max_write: int = 1048576,
    contexts: list[bytes] | None = None,
) -> bytes:
    contexts = contexts or []
    ctx_offset = 0
    if contexts:
        ctx_offset = 64 + 64  # immediately after the fixed header + body
    body = _build_smb2_body(
        structure_size=structure_size,
        security_mode=security_mode,
        dialect_revision=dialect_revision,
        negotiate_context_count=len(contexts),
        server_guid=server_guid,
        capabilities=capabilities,
        max_transact=max_transact,
        max_read=max_read,
        max_write=max_write,
        negotiate_context_offset=ctx_offset,
    )
    message = _build_smb2_header(command=command, status=status) + body
    for ctx in contexts:
        message += ctx
    return message


# ---------------------------------------------------------------------------
# SMB1 round-trip
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dialect_index", [0, 1, 2, 3, 9, 0xFFFF])
def test_smb1_dialect_index_round_trip(dialect_index: int) -> None:
    message = _build_smb1_response(dialect_index, 0x01, b"\x00" * 8)
    parsed = _parse_smb_response(message)
    assert parsed == _expected_smb1(message, dialect_index, 0x01, b"\x00" * 8)


@pytest.mark.parametrize("security_mode", list(range(16)))
def test_smb1_security_mode_round_trip(security_mode: int) -> None:
    data = b"\xaa" * 8
    message = _build_smb1_response(0, security_mode, data)
    parsed = _parse_smb_response(message)
    assert parsed == _expected_smb1(message, 0, security_mode, data)


@pytest.mark.parametrize("data", [b"", b"\x01\x02\x03", b"\xaa" * 7, b"\xbb" * 8, b"\xcc" * 40])
def test_smb1_challenge_presence_round_trip(data: bytes) -> None:
    message = _build_smb1_response(0, 0x02, data)
    parsed = _parse_smb_response(message)
    assert parsed == _expected_smb1(message, 0, 0x02, data)


def test_smb1_known_vector() -> None:
    message = _build_smb1_response(0, 0x0F, b"\x11" * 8)
    parsed = _parse_smb_response(message)
    assert parsed["protocol"] == "SMB1"
    assert parsed["command"] == SMB_COM_NEGOTIATE
    assert parsed["dialect"] == "NT LM 0.12"
    assert parsed["security_flags"] == [
        "user_security",
        "challenge_response",
        "signing_enabled",
        "signing_required",
    ]
    assert parsed["challenge"] == (b"\x11" * 8).hex()


# ---------------------------------------------------------------------------
# SMB2 round-trip
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "dialect_revision",
    [SMB2_DIALECT_002, SMB2_DIALECT_21, SMB2_DIALECT_30, SMB2_DIALECT_302, SMB2_DIALECT_311, 0x02FF, 0x0999],
)
def test_smb2_dialect_revision_round_trip(dialect_revision: int) -> None:
    message = _assemble_smb2(dialect_revision=dialect_revision)
    parsed = _parse_smb2_response(message)
    assert parsed == _expected_smb2(
        message,
        command=0,
        status=0,
        structure_size=65,
        security_mode=0,
        dialect_revision=dialect_revision,
        server_guid=b"\x11" * 16,
        capabilities=0,
        max_transact=1048576,
        max_read=1048576,
        max_write=1048576,
        negotiate_context_count=0,
        negotiate_context_offset=0,
    )


@pytest.mark.parametrize("security_mode", [0x0000, 0x0001, 0x0002, 0x0003, 0x0007])
def test_smb2_security_mode_round_trip(security_mode: int) -> None:
    message = _assemble_smb2(security_mode=security_mode)
    parsed = _parse_smb2_response(message)
    assert parsed["security_mode"] == security_mode
    assert parsed["signing_enabled"] == bool(security_mode & 0x0001)
    assert parsed["signing_required"] == bool(security_mode & 0x0002)


@pytest.mark.parametrize(
    "capabilities",
    [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x7F, 0x55, 0x2A],
)
def test_smb2_capability_flags_round_trip(capabilities: int) -> None:
    message = _assemble_smb2(capabilities=capabilities)
    parsed = _parse_smb2_response(message)
    expected_flags = [name for bit, name in _SMB2_CAPABILITY_FLAGS if capabilities & bit]
    assert parsed["capabilities"] == capabilities
    assert parsed["capability_flags"] == expected_flags


def test_smb2_max_sizes_and_guid_round_trip() -> None:
    guid = bytes(range(16))
    message = _assemble_smb2(
        server_guid=guid, max_transact=0x1000, max_read=0x2000, max_write=0x3000
    )
    parsed = _parse_smb2_response(message)
    assert parsed["server_guid"] == guid.hex()
    assert parsed["max_transact_size"] == 0x1000
    assert parsed["max_read_size"] == 0x2000
    assert parsed["max_write_size"] == 0x3000


def test_smb2_command_and_status_round_trip() -> None:
    message = _assemble_smb2(command=0, status=0xC0000022)
    parsed = _parse_smb2_response(message)
    assert parsed["command"] == 0
    assert parsed["status"] == 0xC0000022


def test_smb2_negotiate_contexts_round_trip() -> None:
    contexts = [
        _build_preauth_context([SMB2_HASH_SHA512], b"\xab" * 32),
        _build_encryption_context([SMB2_CIPHER_AES128_CCM, SMB2_CIPHER_AES128_GCM]),
    ]
    message = _assemble_smb2(dialect_revision=SMB2_DIALECT_311, contexts=contexts)
    parsed = _parse_smb2_response(message)
    expected_contexts = _expected_contexts(message, 128)
    assert parsed["negotiate_context_count"] == 2
    assert parsed["negotiate_contexts"] == expected_contexts
    # Spot-check the decoded detail is meaningful, not just present.
    assert parsed["negotiate_contexts"][0]["type_name"] == "preauth_integrity"
    assert parsed["negotiate_contexts"][0]["detail"]["hash_algorithms"] == ["SHA-512"]
    assert parsed["negotiate_contexts"][0]["detail"]["salt_length"] == 32
    assert parsed["negotiate_contexts"][1]["type_name"] == "encryption"
    assert parsed["negotiate_contexts"][1]["detail"]["ciphers"] == [
        "AES-128-CCM",
        "AES-128-GCM",
    ]


def test_smb2_unknown_context_type_preserved() -> None:
    contexts = [_build_unknown_context(0x0009, b"\xde\xad\xbe\xef")]
    message = _assemble_smb2(dialect_revision=SMB2_DIALECT_311, contexts=contexts)
    parsed = _parse_smb2_response(message)
    assert parsed["negotiate_contexts"] == _expected_contexts(message, 128)
    assert parsed["negotiate_contexts"][0]["type"] == 0x0009
    assert parsed["negotiate_contexts"][0]["type_name"] is None
    assert parsed["negotiate_contexts"][0]["detail"] is None


def test_smb2_known_vector() -> None:
    message = _assemble_smb2(
        security_mode=0x0001, dialect_revision=SMB2_DIALECT_21, capabilities=0x00000041
    )
    parsed = _parse_smb2_response(message)
    assert parsed["protocol"] == "SMB2"
    assert parsed["dialect"] == "SMB 2.1"
    assert parsed["signing_enabled"] is True
    assert parsed["signing_required"] is False
    assert parsed["capability_flags"] == ["dfs", "encryption"]


# ---------------------------------------------------------------------------
# Context sub-parser round-trips
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "hash_algorithms,salt",
    [
        ([SMB2_HASH_SHA512], b"\x00" * 16),
        ([SMB2_HASH_SHA256], b"\x01" * 32),
        ([SMB2_HASH_SHA512, SMB2_HASH_SHA256], b"\xff" * 8),
        ([], b""),
    ],
)
def test_preauth_integrity_context_round_trip(
    hash_algorithms: list[int], salt: bytes
) -> None:
    ctx = _build_preauth_context(hash_algorithms, salt)
    # The sub-parser receives the context data after the 8-byte context header.
    data_len = struct.unpack("<H", ctx[2:4])[0]
    ctx_data = ctx[8:8 + data_len]
    assert _parse_preauth_integrity_context(ctx_data) == _expected_preauth(ctx_data)


@pytest.mark.parametrize(
    "ciphers",
    [
        [SMB2_CIPHER_AES128_CCM],
        [SMB2_CIPHER_AES128_GCM],
        [SMB2_CIPHER_AES128_CCM, SMB2_CIPHER_AES128_GCM],
        [],
    ],
)
def test_encryption_capabilities_round_trip(ciphers: list[int]) -> None:
    ctx = _build_encryption_context(ciphers)
    data_len = struct.unpack("<H", ctx[2:4])[0]
    ctx_data = ctx[8:8 + data_len]
    assert _parse_encryption_capabilities(ctx_data) == _expected_encryption(ctx_data)


# ---------------------------------------------------------------------------
# Hostile bytes: parsers must return, never raise
# ---------------------------------------------------------------------------

_SMB1_KEYS = {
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

_SMB2_KEYS = {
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


def test_smb1_hostile_bytes_never_raise() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        length = rng.randint(0, 96)
        blob = bytes(rng.randint(0, 255) for _ in range(length))
        parsed = _parse_smb_response(blob)
        assert set(parsed) == _SMB1_KEYS
        assert isinstance(parsed["security_flags"], list)
        assert parsed["error"] is None or isinstance(parsed["error"], str)


def test_smb2_hostile_bytes_never_raise() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        length = rng.randint(0, 256)
        blob = bytes(rng.randint(0, 255) for _ in range(length))
        parsed = _parse_smb2_response(blob)
        assert set(parsed) == _SMB2_KEYS
        assert isinstance(parsed["capability_flags"], list)
        assert isinstance(parsed["negotiate_contexts"], list)
        assert parsed["error"] is None or isinstance(parsed["error"], str)


def test_smb2_context_hostile_bytes_never_raise() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(4000):
        length = rng.randint(0, 128)
        blob = bytes(rng.randint(0, 255) for _ in range(length))
        offset = rng.randint(0, max(0, length))
        contexts = _parse_smb2_negotiate_contexts(blob, offset)
        assert isinstance(contexts, list)
        for entry in contexts:
            assert set(entry) == {"type", "type_name", "detail"}
        # Sub-parsers must also tolerate arbitrary context data.
        assert isinstance(_parse_preauth_integrity_context(blob), dict)
        assert isinstance(_parse_encryption_capabilities(blob), dict)


def test_smb1_truncation_never_raises() -> None:
    message = _build_smb1_response(0, 0x0F, b"\xaa" * 16)
    for end in range(len(message) + 1):
        parsed = _parse_smb_response(message[:end])
        assert set(parsed) == _SMB1_KEYS


def test_smb2_truncation_never_raises() -> None:
    contexts = [
        _build_preauth_context([SMB2_HASH_SHA512, SMB2_HASH_SHA256], b"\xab" * 16),
        _build_encryption_context([SMB2_CIPHER_AES128_CCM]),
    ]
    message = _assemble_smb2(dialect_revision=SMB2_DIALECT_311, contexts=contexts)
    for end in range(len(message) + 1):
        parsed = _parse_smb2_response(message[:end])
        assert set(parsed) == _SMB2_KEYS