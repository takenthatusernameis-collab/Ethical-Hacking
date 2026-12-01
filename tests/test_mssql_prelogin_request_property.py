"""Property tests locking the ``mssql`` PRELOGIN request builder.

``_build_prelogin_request`` is a pure, exported helper (no network) that builds
an outbound TDS PRELOGIN message: a TDS header (type 0x12, flags 0x01, length,
channel 0, packet 1, window 0) followed by VERSION / ENCRYPTION / INSTINST /
THREADID options. It accepts ``version`` / ``encryption`` / ``instinst`` /
``threadid`` parameters but hardcodes every option value, so the output must be
identical for *any* combination of inputs.

The existing ``test_mssql*`` tests only exercise fixed examples and there is no
independent-oracle property test for the builder. These tests use an
independent from-scratch wire encoder and a spec-based oracle (never calling any
``ethscan`` helper) to assert: output is input-independent, matches the
documented byte layout, never raises, and round-trips through
``_parse_prelogin_response``.
"""

from __future__ import annotations

import random
import struct
from typing import Any

import pytest

from ethscan.mssql import _build_prelogin_request, _parse_prelogin_response

_PROPERTY_SEED = 20261201

# Independent copy of the TDS wire contract (deliberately not imported from
# ethscan.mssql so a change to the module constants is caught here).
_TDS_PRELOGIN = 0x12
_OPT_VERSION = 0x00
_OPT_ENCRYPTION = 0x01
_OPT_INSTINST = 0x02
_OPT_THREADID = 0x03

_HEADER_LEN = 9
_EXPECTED_TOTAL = 22  # 9-byte header + 13 option bytes

# Inputs spanning None / empty / short / long / non-ASCII to prove the builder
# ignores its parameters and stays constant.
_INPUTS = [
    None,
    "",
    " ",
    "72.0.0.0",
    "16.0.1400.1",
    "ON",
    "\x00",
    "A" * 1000,
    "MSSQLSERVER",
    "\xff\xfe\xfd",
]


def _encode_option(opt_type: int, value: bytes) -> bytes:
    """Encode a single PRELOGIN option: type (1) length (1) value (length)."""
    return struct.pack("!BB", opt_type, len(value)) + value


def _expected_prelogin_bytes() -> bytes:
    """Spec-based oracle: expected PRELOGIN request bytes (no ethscan helper)."""
    options = (
        _encode_option(_OPT_VERSION, struct.pack("!I", 0x00000000))
        + _encode_option(_OPT_ENCRYPTION, b"\x00")
        + _encode_option(_OPT_INSTINST, b"")
        + _encode_option(_OPT_THREADID, b"")
    )
    msg_len = _HEADER_LEN + len(options)
    header = struct.pack(
        "!BBHHBH",
        _TDS_PRELOGIN,
        0x01,
        msg_len,
        0x0000,
        0x01,
        0x0000,
    )
    return header + options


def _decode_options(payload: bytes) -> list[tuple[int, bytes]]:
    options: list[tuple[int, bytes]] = []
    pos = 0
    while pos + 2 <= len(payload):
        opt_type = payload[pos]
        opt_len = payload[pos + 1]
        pos += 2
        if pos + opt_len > len(payload):
            break
        options.append((opt_type, payload[pos : pos + opt_len]))
        pos += opt_len
    return options


_EXPECTED = _expected_prelogin_bytes()


@pytest.mark.parametrize("version", _INPUTS)
@pytest.mark.parametrize("encryption", _INPUTS)
@pytest.mark.parametrize("instinst", _INPUTS)
@pytest.mark.parametrize("threadid", _INPUTS)
def test_build_prelogin_request_constant_for_all_inputs(
    version: Any, encryption: Any, instinst: Any, threadid: Any
) -> None:
    assert _build_prelogin_request(version, encryption, instinst, threadid) == _EXPECTED


def test_build_prelogin_request_fuzz_inputs_constant() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        version = rng.choice(_INPUTS)
        encryption = rng.choice(_INPUTS)
        instinst = rng.choice(_INPUTS)
        threadid = rng.choice(_INPUTS)
        assert _build_prelogin_request(version, encryption, instinst, threadid) == _EXPECTED


def test_build_prelogin_request_never_raises() -> None:
    for version in _INPUTS:
        for encryption in _INPUTS:
            for instinst in _INPUTS:
                for threadid in _INPUTS:
                    out = _build_prelogin_request(version, encryption, instinst, threadid)
                    assert isinstance(out, bytes)


def test_build_prelogin_request_wire_layout() -> None:
    out = _build_prelogin_request()
    assert len(out) == _EXPECTED_TOTAL
    assert out[0] == _TDS_PRELOGIN
    assert out[1] == 0x01
    assert struct.unpack("!H", out[2:4])[0] == _EXPECTED_TOTAL
    assert struct.unpack("!H", out[4:6])[0] == 0x0000
    assert out[6] == 0x01
    assert struct.unpack("!H", out[7:9])[0] == 0x0000


def test_build_prelogin_request_options_match_oracle() -> None:
    out = _build_prelogin_request()
    payload = out[_HEADER_LEN:]
    options = _decode_options(payload)
    assert options == [
        (_OPT_VERSION, struct.pack("!I", 0x00000000)),
        (_OPT_ENCRYPTION, b"\x00"),
        (_OPT_INSTINST, b""),
        (_OPT_THREADID, b""),
    ]


def test_build_prelogin_request_round_trip_through_parser() -> None:
    out = _build_prelogin_request()
    parsed = _parse_prelogin_response(out)
    assert parsed == {
        "version": "0.0.0",
        "encryption": "OFF",
        "instance_name": "",
        "thread_id": None,
        "error": None,
    }
