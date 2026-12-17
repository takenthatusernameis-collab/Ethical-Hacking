"""Property tests locking ``mysql._parse_handshake``.

``_parse_handshake`` parses the MySQL initial handshake packet (Protocol::HandshakeV10)
from untrusted bytes read from a (possibly hostile or malformed) MySQL server. An
off-by-one in the fixed-window salt1 read, a misaligned capability/charset/status
field, or an early return that drops trailing fields could mis-parse a response,
silently truncate attacker-controlled data, or crash. The existing ``test_parse_handshake_*``
tests only exercise a handful of fixed examples, so a regression in boundary handling
would still pass them.

These tests use an *independent* handshake packet encoder built from scratch (it does
not call any ``ethscan`` helper): a random well-formed handshake is encoded, then the
parser must reproduce the key fields and report the correct structure. Further
invariants are checked: every strict prefix of a complete packet is either rejected
or returns a partial-but-valid dict (never crashes), and hostile random bytes never
raise anything other than returning a dict (the function never raises on valid bytes).
"""

from __future__ import annotations

import random
from typing import TypedDict

from ethscan.mysql import _parse_handshake

_PROPERTY_SEED = 20261130


class _HandshakeParams(TypedDict):
    protocol_version: int
    server_version: str
    thread_id: int
    salt1: bytes
    capabilities_lower: int
    charset: int
    status: int
    capabilities_upper: int
    auth_plugin_data_length: int
    salt2: bytes
    auth_plugin_name: str


def _encode_int_le(value: int, length: int) -> bytes:
    """Encode an unsigned integer as little-endian bytes of given length."""
    return value.to_bytes(length, byteorder="little", signed=False)


def _encode_null_terminated_string(s: str) -> bytes:
    """Encode a string as UTF-8 followed by a single null byte."""
    return s.encode("utf-8") + b"\x00"


def _oracle_encode_handshake(
    protocol_version: int = 10,
    server_version: str = "8.0.28",
    thread_id: int = 0x01020304,
    salt1: bytes = b"salt1234",
    capabilities_lower: int = 0x1234,
    charset: int = 0x21,
    status: int = 0x0002,
    capabilities_upper: int = 0x0000,
    auth_plugin_data_length: int = 0,
    salt2: bytes = b"",
    auth_plugin_name: str = "",
) -> bytes:
    """Encode a MySQL handshake packet from scratch (independent oracle).

    This mirrors the Protocol::HandshakeV10 structure as parsed by
    ``_parse_handshake``. The packet format is:

    - 4-byte packet header: 3 bytes length (little-endian), 1 byte sequence number
    - Payload:
      - protocol_version (1 byte)
      - server_version (null-terminated string)
      - thread_id (4 bytes, little-endian)
      - salt1 (8 bytes fixed) + 1 filler byte
      - capabilities_lower (2 bytes, little-endian)
      - charset (1 byte)
      - status (2 bytes, little-endian)
      - capabilities_upper (2 bytes, little-endian)
      - auth_plugin_data_length (1 byte)
      - reserved (10 bytes, zeros)
      - salt2 (MAX(13, auth_plugin_data_length - 8) bytes when the length is
      present, else 0; null-padded)
      - auth_plugin_name (null-terminated string, optional)
    """
    payload = bytearray()

    # Protocol version
    payload.append(protocol_version)

    # Server version (null-terminated)
    payload += _encode_null_terminated_string(server_version)

    # Thread ID (4 bytes little-endian)
    payload += _encode_int_le(thread_id, 4)

    # Salt1: fixed 8 bytes (clamped/padded to 8)
    salt1_padded = salt1[:8].ljust(8, b"\x00")
    payload += salt1_padded

    # Filler byte (always present after salt1 in the real protocol)
    payload.append(0x00)

    # Capabilities lower 2 bytes
    payload += _encode_int_le(capabilities_lower, 2)

    # Charset (1 byte)
    payload.append(charset)

    # Status (2 bytes little-endian)
    payload += _encode_int_le(status, 2)

    # Capabilities upper 2 bytes
    payload += _encode_int_le(capabilities_upper, 2)

    # Auth plugin data length (1 byte)
    payload.append(auth_plugin_data_length)

    # Reserved (10 bytes)
    payload += b"\x00" * 10

    # Salt2: MAX(13, auth_plugin_data_length - 8) bytes when the length
    # is present, else 0; null-padded (Protocol::HandshakeV10).
    if auth_plugin_data_length > 0:
        salt2_len = max(13, auth_plugin_data_length - 8)
        payload += salt2[:salt2_len].ljust(salt2_len, b"\x00")

    # Auth plugin name (null-terminated, optional)
    if auth_plugin_name:
        payload += _encode_null_terminated_string(auth_plugin_name)

    # Packet header: 3 bytes length + 1 byte sequence number (0)
    length = len(payload)
    header = bytes([length & 0xFF, (length >> 8) & 0xFF, (length >> 16) & 0xFF, 0x00])

    return header + bytes(payload)


def _rand_handshake_params(rng: random.Random) -> _HandshakeParams:
    """Generate random but valid handshake parameters."""
    return _HandshakeParams(
        protocol_version=rng.choice([9, 10]),
        server_version=".".join(str(rng.randint(0, 9)) for _ in range(3))
        + "-"
        + "".join(rng.choice("abc") for _ in range(rng.randint(0, 4))),
        thread_id=rng.randint(0, 0xFFFFFFFF),
        salt1=bytes(rng.randint(0, 255) for _ in range(8)),
        capabilities_lower=rng.randint(0, 0xFFFF),
        charset=rng.randint(0, 255),
        status=rng.randint(0, 0xFFFF),
        capabilities_upper=rng.randint(0, 0xFFFF),
        auth_plugin_data_length=rng.choice([0, 16, 20, 21]),
        # 12-char scramble + terminator; may contain internal NULs, which
        # must not truncate the fixed part-2 field.
        salt2=bytes(rng.randint(0, 255) for _ in range(12)) + b"\x00",
        auth_plugin_name="mysql_native_password" if rng.random() < 0.5 else "",
    )


def test_parse_handshake_roundtrip_matches_oracle() -> None:
    """A well-formed handshake encoded by the oracle must be parsed correctly."""
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        params = _rand_handshake_params(rng)
        data = _oracle_encode_handshake(**params)
        parsed = _parse_handshake(data)

        # Required fields that should always be present in a complete packet
        assert parsed["protocol_version"] == params["protocol_version"]
        assert parsed["server_version"] == params["server_version"]
        assert parsed["thread_id"] == params["thread_id"]
        assert parsed["salt1"] == params["salt1"][:8].decode("utf-8", errors="replace")

        # Capabilities: combined from lower and upper
        expected_caps = (params["capabilities_upper"] << 16) | params["capabilities_lower"]
        assert parsed["capabilities"] == expected_caps

        assert parsed["charset"] == params["charset"]
        assert parsed["status"] == params["status"]

        # Optional fields present only when packet is long enough
        if params["auth_plugin_data_length"] > 0:
            assert parsed.get("auth_plugin_data_length") == params["auth_plugin_data_length"]
            # part 2 is a fixed MAX(13, len - 8) byte field; a single
            # trailing NUL is the terminator, internal NULs stay in salt2.
            assert parsed.get("salt2") == params["salt2"][:-1].decode("utf-8", errors="replace")
            assert parsed.get("auth_plugin_name") == params["auth_plugin_name"]
        else:
            # Length 0 means no plugin-auth fields per the protocol; a
            # minimal packet may return early before the part-2 block.
            assert parsed.get("salt2", "") == ""
            assert parsed.get("auth_plugin_name", "") == ""


def test_parse_handshake_consumes_exact_prefix() -> None:
    """A complete handshake followed by trailing bytes must parse the first packet only."""
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(1000):
        params1 = _rand_handshake_params(rng)
        params2 = _rand_handshake_params(rng)
        packet1 = _oracle_encode_handshake(**params1)
        packet2 = _oracle_encode_handshake(**params2)
        data = packet1 + packet2

        # The parser reads the first packet based on the length in the header
        parsed = _parse_handshake(data)
        assert parsed["protocol_version"] == params1["protocol_version"]
        assert parsed["server_version"] == params1["server_version"]
        assert parsed["thread_id"] == params1["thread_id"]


def test_parse_handshake_truncated_returns_partial() -> None:
    """Every strict prefix of a complete handshake returns a partial dict (never crashes)."""
    rng = random.Random(_PROPERTY_SEED + 2)
    checked = 0
    for _ in range(1000):
        params = _rand_handshake_params(rng)
        data = _oracle_encode_handshake(**params)
        if len(data) < 2:
            continue
        # Test all strict prefixes
        for cut in range(1, len(data)):
            parsed = _parse_handshake(data[:cut])
            # Must always return a dict, never raise
            assert isinstance(parsed, dict)
            # If we have at least protocol_version, it should be correct
            if cut >= 5:  # header (4) + protocol_version (1)
                assert parsed.get("protocol_version") == params["protocol_version"]
        checked += 1
    assert checked > 0


def test_parse_handshake_known_vectors() -> None:
    """Test against known handshake packet vectors."""
    # Minimal packet: just protocol version
    data = b"\x01\x00\x00\x00\x0a"  # len=1, seq=0, protocol=10
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed.get("server_version") == ""

    # Protocol + empty server version
    data = b"\x02\x00\x00\x00\x0a\x00"  # len=2, protocol=10, version=""
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == ""

    # Complete minimal packet with all fixed fields up to auth_plugin_data_length
    params: _HandshakeParams = {
        "protocol_version": 10,
        "server_version": "8.0.28",
        "thread_id": 0x04030201,
        "salt1": b"salt1234",
        "capabilities_lower": 0x1234,
        "charset": 0x21,
        "status": 0x0002,
        "capabilities_upper": 0x0000,
        "auth_plugin_data_length": 0,
        "salt2": b"",
        "auth_plugin_name": "",
    }
    data = _oracle_encode_handshake(**params)
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == "8.0.28"
    assert parsed["thread_id"] == 0x04030201
    assert parsed["salt1"] == "salt1234"
    assert parsed["capabilities"] == 0x1234
    assert parsed["charset"] == 0x21
    assert parsed["status"] == 2
    assert parsed["auth_plugin_data_length"] == 0

    # Empty/None input returns empty dict
    assert _parse_handshake(None) == {}  # type: ignore[arg-type]
    assert _parse_handshake(b"") == {}
    assert _parse_handshake(b"abc") == {}  # too short for header + payload


def test_parse_handshake_salt1_fixed_window_not_null_terminated() -> None:
    """Salt1 is a fixed 8-byte window; embedded nulls must NOT truncate it.

    This is a critical security property: if the parser searched for a null
    terminator inside salt1, an attacker could inject a 0x00 byte to truncate
    the salt and misalign all subsequent fields (capabilities, charset, status).
    """
    # Salt1 with embedded null at position 2
    salt1 = b"ab\x00defgh"
    params: _HandshakeParams = {
        "protocol_version": 10,
        "server_version": "8.0.28",
        "thread_id": 0x01020304,
        "salt1": salt1,
        "capabilities_lower": 0x1234,
        "charset": 0x21,
        "status": 0x0002,
        "capabilities_upper": 0x0000,
        "auth_plugin_data_length": 0,
        "salt2": b"",
        "auth_plugin_name": "",
    }
    data = _oracle_encode_handshake(**params)
    parsed = _parse_handshake(data)

    # The full 8 bytes must be read, including the embedded null
    assert parsed["salt1"] == "ab\x00defgh"
    # Subsequent fields must be correctly aligned
    assert parsed["capabilities"] == 0x1234
    assert parsed["charset"] == 0x21
    assert parsed["status"] == 2


def test_parse_handshake_truncated_salt1_clamps_to_available() -> None:
    """If the packet ends inside the salt1 window, we read whatever bytes are available."""
    # Packet ends after only 3 bytes of salt1 (no filler, no capabilities)
    payload = b"\x0a" + b"5.7.0\x00"  # protocol + version
    payload += b"\x01\x02\x03\x04"  # thread id
    payload += b"abc"  # only 3 salt1 bytes
    length = len(payload)
    header = bytes([length & 0xFF, (length >> 8) & 0xFF, (length >> 16) & 0xFF, 0x00])
    data = header + payload

    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["thread_id"] == 0x04030201
    assert parsed["salt1"] == "abc"
    # No capabilities because we ran out of bytes
    assert "capabilities" not in parsed


def test_parse_handshake_hostile_bytes_never_raises() -> None:
    """Random hostile bytes must never raise; parser returns a dict (possibly empty)."""
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(20000):
        data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 64)))
        parsed = _parse_handshake(data)
        assert isinstance(parsed, dict)


def test_parse_handshake_capabilities_combined_correctly() -> None:
    """Capabilities must be correctly combined from lower and upper 16 bits."""
    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(500):
        lower = rng.randint(0, 0xFFFF)
        upper = rng.randint(0, 0xFFFF)
        params: _HandshakeParams = {
            "protocol_version": 10,
            "server_version": "8.0.0",
            "thread_id": 1,
            "salt1": b"salt1234",
            "capabilities_lower": lower,
            "charset": 33,
            "status": 2,
            "capabilities_upper": upper,
            "auth_plugin_data_length": 0,
            "salt2": b"",
            "auth_plugin_name": "",
        }
        data = _oracle_encode_handshake(**params)
        parsed = _parse_handshake(data)
        expected = (upper << 16) | lower
        assert parsed["capabilities"] == expected


def test_parse_handshake_thread_id_little_endian() -> None:
    """Thread ID is encoded little-endian; verify byte order."""
    params: _HandshakeParams = {
        "protocol_version": 10,
        "server_version": "5.7.0",
        "thread_id": 0x01020304,
        "salt1": b"salt1234",
        "capabilities_lower": 0,
        "charset": 33,
        "status": 0,
        "capabilities_upper": 0,
        "auth_plugin_data_length": 0,
        "salt2": b"",
        "auth_plugin_name": "",
    }
    data = _oracle_encode_handshake(**params)
    parsed = _parse_handshake(data)
    assert parsed["thread_id"] == 0x01020304


def test_parse_handshake_status_little_endian() -> None:
    """Status field is little-endian."""
    params: _HandshakeParams = {
        "protocol_version": 10,
        "server_version": "5.7.0",
        "thread_id": 1,
        "salt1": b"salt1234",
        "capabilities_lower": 0,
        "charset": 33,
        "status": 0x0200,  # Little-endian: 00 02
        "capabilities_upper": 0,
        "auth_plugin_data_length": 0,
        "salt2": b"",
        "auth_plugin_name": "",
    }
    data = _oracle_encode_handshake(**params)
    parsed = _parse_handshake(data)
    assert parsed["status"] == 512  # 0x0200


def test_parse_handshake_auth_plugin_data_length_present() -> None:
    """When auth_plugin_data_length byte is present, it's parsed."""
    params: _HandshakeParams = {
        "protocol_version": 10,
        "server_version": "8.0.28",
        "thread_id": 1,
        "salt1": b"salt1234",
        "capabilities_lower": 0x1234,
        "charset": 0x21,
        "status": 2,
        "capabilities_upper": 0x0000,
        "auth_plugin_data_length": 21,
        "salt2": b"salt2data",
        "auth_plugin_name": "mysql_native_password",
    }
    data = _oracle_encode_handshake(**params)
    parsed = _parse_handshake(data)
    assert parsed["auth_plugin_data_length"] == 21


def test_parse_handshake_salt2_and_plugin_name_parsed() -> None:
    """Salt2 and auth_plugin_name are parsed when auth_plugin_data_length > 8."""
    # auth_plugin_data_length = 21 means salt2 is 13 bytes (21-8=13, max 13)
    # salt2 must be exactly 13 bytes for the parser to find the plugin name after it
    # The oracle truncates salt2 to 13 bytes
    params: _HandshakeParams = {
        "protocol_version": 10,
        "server_version": "8.0.28",
        "thread_id": 1,
        "salt1": b"salt1234",
        "capabilities_lower": 0x1234,
        "charset": 0x21,
        "status": 2,
        "capabilities_upper": 0x0000,
        "auth_plugin_data_length": 21,
        "salt2": b"salt2data12345",  # 14 bytes, will be truncated to 13
        "auth_plugin_name": "mysql_native_password",
    }
    data = _oracle_encode_handshake(**params)
    parsed = _parse_handshake(data)
    # salt2 is read as exactly 13 bytes (truncated from 14), then plugin name follows
    assert parsed.get("salt2") == "salt2data1234"  # 13 bytes
    assert parsed.get("auth_plugin_name") == "mysql_native_password"
    assert parsed.get("salt") == "salt1234salt2data1234"


def test_parse_handshake_early_return_at_each_boundary() -> None:
    """Each early return boundary in the parser must be reachable and correct."""
    # Boundary 1: after protocol + version, before thread_id
    payload = b"\x0a" + b"5.7.0\x00"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["protocol_version"] == 10
    assert parsed["server_version"] == "5.7.0"
    assert "thread_id" not in parsed

    # Boundary 2: after thread_id, before salt1
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["thread_id"] == 0x04030201
    assert "salt1" not in parsed

    # Boundary 3: after salt1 + filler, before capabilities
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt1234" + b"\x00"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["salt1"] == "salt1234"
    assert "capabilities" not in parsed

    # Boundary 4: after capabilities, before charset
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt1234" + b"\x00" + b"\x12\x34"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["capabilities"] == 0x3412
    assert "charset" not in parsed

    # Boundary 5: after charset, before status
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt1234" + b"\x00" + b"\x12\x34" + b"\x21"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["charset"] == 0x21
    assert "status" not in parsed

    # Boundary 6: after status, before capabilities_upper
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt1234" + b"\x00" + b"\x12\x34" + b"\x21" + b"\x00\x02"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["status"] == 512
    assert "auth_plugin_data_length" not in parsed

    # Boundary 7: after capabilities_upper, before auth_plugin_data_length
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt1234" + b"\x00" + b"\x12\x34" + b"\x21" + b"\x00\x02" + b"\x00\x00"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["capabilities"] == 0x3412  # upper=0
    assert "auth_plugin_data_length" not in parsed

    # Boundary 8: after auth_plugin_data_length, before reserved (truncated)
    payload = b"\x0a" + b"5.7.0\x00" + b"\x01\x02\x03\x04" + b"salt1234" + b"\x00" + b"\x12\x34" + b"\x21" + b"\x00\x02" + b"\x00\x00" + b"\x15"
    header = bytes([len(payload) & 0xFF, 0, 0, 0])
    data = header + payload
    parsed = _parse_handshake(data)
    assert parsed["auth_plugin_data_length"] == 21
    assert "salt2" not in parsed