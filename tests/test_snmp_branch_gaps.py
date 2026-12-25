"""Focused branch-coverage tests for ethscan/snmp.py edge cases."""
from __future__ import annotations



import pytest

from ethscan.target import TargetSpecError

from ethscan.snmp import (
    STANDARD_OIDS,
    TAG_GET_RESPONSE,
    TAG_OCTET_STRING,
    TAG_OID,
    TAG_SEQUENCE,
    TAG_TIMETICKS,
    _encode_integer,
    _encode_octet_string,
    _encode_oid,
    _encode_oid_value,
    _encode_tlv,
    _normalize_target,
    _parse_oid,
    run_snmp,
)

SYSDESC = STANDARD_OIDS["sysDescr"]
SYSOBJECTID = STANDARD_OIDS["sysObjectID"]
SYSUPTIME = STANDARD_OIDS["sysUpTime"]
SYSNAME = STANDARD_OIDS["sysName"]


def _build_get_response(
    version: int = 1,
    community: str = "public",
    varbinds: list[tuple[str, int, bytes]] | None = None,
    error_status: int = 0,
    request_id: int = 1,
) -> bytes:
    if varbinds is None:
        varbinds = []
    vb_data = b"".join(
        _encode_tlv(TAG_SEQUENCE, _encode_oid(oid) + _encode_tlv(tag, value))
        for oid, tag, value in varbinds
    )
    pdu = _encode_tlv(
        TAG_GET_RESPONSE,
        _encode_integer(request_id)
        + _encode_integer(error_status)
        + _encode_integer(0)
        + _encode_tlv(TAG_SEQUENCE, vb_data),
    )
    return _encode_tlv(
        TAG_SEQUENCE,
        _encode_integer(version) + _encode_octet_string(community) + pdu,
    )


def _system_varbinds(
    sys_descr: bytes = b"Linux router 5.4.0",
    sys_object_id: bytes | None = None,
    sys_up_ticks: int = 12345678,
    sys_name: bytes = b"router-01",
) -> list[tuple[str, int, bytes]]:
    if sys_object_id is None:
        sys_object_id = _encode_oid_value("1.3.6.1.4.1.9.1.1")
    return [
        (SYSDESC, TAG_OCTET_STRING, sys_descr),
        (SYSOBJECTID, TAG_OID, sys_object_id),
        (SYSUPTIME, TAG_TIMETICKS, sys_up_ticks.to_bytes(4, "big")),
        (SYSNAME, TAG_OCTET_STRING, sys_name),
    ]


# --- _normalize_target branches ---


def test_normalize_target_bracketed_host_with_non_numeric_port_suffix() -> None:
    """[::1]:abc -> port_part is checked unconditionally."""
    with pytest.raises(TargetSpecError, match="Invalid port 'abc'"):
        _normalize_target("[::1]:abc")


def test_normalize_target_host_with_non_numeric_port_suffix() -> None:
    """snmp.example.com:abc -> suffix is checked unconditionally."""
    with pytest.raises(TargetSpecError, match="Invalid port 'abc'"):
        _normalize_target("snmp.example.com:abc")


# --- run_snmp loop branch 577->576 ---


def test_run_snmp_preserves_existing_sys_fields_on_second_valid_community() -> None:
    """First valid community sets snmp_version+sys fields; second valid re-enters
    the sys-field loop but skips assignments because results[key] is already set
    (577->576 false branch)."""
    calls: list[str] = []

    def connector(
        host: str, port: int, data: bytes, timeout: float
    ) -> tuple[bytes | None, str | None]:
        calls.append("call")
        return _build_get_response(version=1, community="x", varbinds=_system_varbinds()), None

    results = run_snmp(
        "snmp.example.com",
        communities=["public", "private"],
        connector=connector,
    )
    assert results["valid_communities"] == ["public", "private"]
    assert results["snmp_version"] == "v2c"
    assert results["sysName"] == "router-01"
    # v2c probe succeeds on first try for each community -> 2 calls total
    assert len(calls) == 2


# --- _split_first_subidentifier branches (lines 295, 298) ---


def test_parse_oid_arc0_branch() -> None:
    """OID starting with arc0=0 exercises first_subidentifier < 40 (line 295).
    0.1.1 -> first_subidentifier = 1 (< 40) -> [0, 1]."""
    assert _parse_oid(bytes([1, 1])) == "0.1.1"


def test_parse_oid_arc2_branch() -> None:
    """OID starting with arc0=2, arc1>=40 exercises first_subidentifier >= 80 (line 298).
    2.100.3 -> first_subidentifier = 180 (>= 80) -> [2, 100]."""
    assert _parse_oid(bytes([0x81, 0x34, 3])) == "2.100.3"


# --- _parse_oid while-loop condition branch (315->321) ---


def test_parse_oid_all_continuation_bytes_exits_via_loop_condition() -> None:
    """Every byte has the continuation bit set, so the loop consumes all of
    them and exits through the ``while index < len(value)`` condition
    (315->321) rather than the terminator break (319->320). A malformed
    all-continuation OID payload decodes to the degenerate ``0.0`` instead of
    crashing."""
    assert _parse_oid(b"\x80\x80\x80") == "0.0"


def test_normalize_target_none_is_target_spec_error() -> None:
    """None target raises TargetSpecError instead of AttributeError."""
    with pytest.raises(TargetSpecError):
        _normalize_target(None)  # type: ignore[arg-type]


def test_run_snmp_none_target_is_target_spec_error() -> None:
    """run_snmp(None) reports via TargetSpecError, never a raw traceback."""
    with pytest.raises(TargetSpecError):
        run_snmp(None)  # type: ignore[arg-type]
