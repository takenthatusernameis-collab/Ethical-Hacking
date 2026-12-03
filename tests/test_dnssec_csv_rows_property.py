"""Property tests locking the ``dnssec`` CSV row builders.

``_dnssec_csv_header``, ``_dnssec_row`` and ``_dnssec_status_row`` build the
rows emitted by ``format_dnssec_report_csv`` (one header row, then one row per
DNSKEY record, per DS record, and per chain-of-trust delegation level, plus a
status row when a query returned no records). The existing ``test_dnssec*``
tests only exercise the response parsers and a few fixed formatter examples,
so a regression in the column order, the ``validated`` truthiness rendering,
or the ``count`` derivation in the status row would still pass them.

These tests use an *independent* from-scratch oracle (no ``ethscan`` helper is
called) that re-derives every column from the documented spec, plus known
vectors, type/shape guarantees, a seeded hostile-shape fuzz against the
oracle, and a never-raise sweep proving the builders are total.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.dnssec import (
    _dnssec_csv_header,
    _dnssec_row,
    _dnssec_status_row,
)

_PROPERTY_SEED = 20261203

# The documented column order (mirrors the CSV header contract).
_EXPECTED_HEADER = [
    "target",
    "domain",
    "validated",
    "record_type",
    "name",
    "flags",
    "protocol",
    "algorithm",
    "key_tag",
    "digest_type",
    "digest",
    "count",
    "success",
    "error",
]


# ---------------------------------------------------------------------------
# Independent from-scratch oracles (never call the production helpers)
# ---------------------------------------------------------------------------


def _oracle_header() -> list[str]:
    """Re-derive the header row from the documented column list."""
    return list(_EXPECTED_HEADER)


def _oracle_row(
    target: str,
    domain: str,
    validated: bool,
    record_type: str,
    name: str = "",
    flags: str = "",
    protocol: str = "",
    algorithm: str = "",
    key_tag: str = "",
    digest_type: str = "",
    digest: str = "",
    count: str = "",
    success: str = "",
    error: str = "",
) -> list[str]:
    """Re-derive a record row column-by-column from the spec."""
    return [
        target,
        domain,
        "true" if validated else "false",
        record_type,
        name,
        flags,
        protocol,
        algorithm,
        key_tag,
        digest_type,
        digest,
        count,
        success,
        error,
    ]


def _oracle_status_count(items: object) -> str:
    """Re-derive the ``count`` column for a status row.

    Spec: default ``"0"``; a ``list`` yields its length; an ``int``/``float``
    (including ``bool``, an ``int`` subclass) yields ``str(items)``; anything
    else (including ``None``, strings, and tuples) keeps ``"0"``.
    """
    if isinstance(items, list):
        return str(len(items))
    if isinstance(items, (int, float)):
        return str(items)
    return "0"


def _oracle_status_row(
    target: str,
    domain: str,
    validated: bool,
    record_type: str,
    name: str,
    result: dict[str, object],
    item_key: str,
) -> list[str]:
    """Re-derive a status row from the spec (never calls production)."""
    items = result.get(item_key) or []
    return _oracle_row(
        target,
        domain,
        validated,
        record_type,
        name=name,
        count=_oracle_status_count(items),
        success="true" if result.get("success") else "false",
        error=str(result.get("error") or ""),
    )


# ---------------------------------------------------------------------------
# Header row
# ---------------------------------------------------------------------------


def test_header_matches_documented_columns() -> None:
    assert _dnssec_csv_header() == _EXPECTED_HEADER


def test_header_equals_oracle() -> None:
    assert _dnssec_csv_header() == _oracle_header()


def test_header_is_a_fresh_list_of_str() -> None:
    header = _dnssec_csv_header()
    assert isinstance(header, list)
    assert all(isinstance(col, str) for col in header)
    # A fresh list each call: mutating one result must not affect the next.
    header.append("mutated")
    assert "mutated" not in _dnssec_csv_header()


def test_header_length_matches_row_width() -> None:
    # Every record/status row must have exactly the header's column count.
    width = len(_dnssec_csv_header())
    assert width == 14
    assert len(_dnssec_row("t", "d", True, "dnskey")) == width
    assert len(_dnssec_status_row("t", "d", True, "dnskey", "", {}, "keys")) == width


# ---------------------------------------------------------------------------
# Record row (_dnssec_row)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"name": "example.com", "flags": "256", "protocol": "3", "algorithm": "8"},
        {"key_tag": "41382", "digest_type": "2", "digest": "deadbeef"},
        {"count": "3", "success": "true", "error": ""},
        {"name": "", "flags": "", "protocol": "", "algorithm": ""},
    ],
)
def test_row_spec_vectors(kwargs: dict[str, str]) -> None:
    args: dict[str, Any] = {
        "target": "1.2.3.4",
        "domain": "example.com",
        "validated": True,
        "record_type": "dnskey",
    }
    args.update(kwargs)
    assert _dnssec_row(**args) == _oracle_row(**args)


def test_row_validated_rendering() -> None:
    assert _dnssec_row("t", "d", True, "rt")[2] == "true"
    assert _dnssec_row("t", "d", False, "rt")[2] == "false"


def test_row_is_list_of_str_and_width() -> None:
    row = _dnssec_row("t", "d", True, "dnskey", name="n")
    assert isinstance(row, list)
    assert all(isinstance(col, str) for col in row)
    assert len(row) == len(_dnssec_csv_header())


def test_row_input_not_mutated_and_deterministic() -> None:
    kwargs = {"name": "n", "flags": "1", "algorithm": "8"}
    first = _dnssec_row("t", "d", True, "dnskey", **kwargs)
    second = _dnssec_row("t", "d", True, "dnskey", **kwargs)
    assert first == second
    assert kwargs == {"name": "n", "flags": "1", "algorithm": "8"}


# ---------------------------------------------------------------------------
# Status row (_dnssec_status_row)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result,item_key,expected_count",
    [
        ({}, "keys", "0"),
        ({"keys": None}, "keys", "0"),
        ({"keys": []}, "keys", "0"),
        ({"keys": [1, 2, 3]}, "keys", "3"),
        ({"keys": (1, 2)}, "keys", "0"),
        ({"keys": 5}, "keys", "5"),
        ({"keys": 3.14}, "keys", "3.14"),
        ({"keys": True}, "keys", "True"),
        ({"keys": False}, "keys", "0"),
        ({"keys": 0}, "keys", "0"),
        ({"keys": ""}, "keys", "0"),
        ({"keys": "hello"}, "keys", "0"),
        ({"records": [1]}, "records", "1"),
        ({"other": [1, 2]}, "keys", "0"),
    ],
)
def test_status_count_derivation(
    result: dict[str, object], item_key: str, expected_count: str
) -> None:
    row = _dnssec_status_row("t", "d", True, "dnskey", "", result, item_key)
    assert row[11] == expected_count


def test_status_count_is_list_only_not_tuple() -> None:
    # The status-row count treats only a ``list`` as a sequence; a tuple is a
    # hostile shape here and keeps the ``"0"`` default (it is not a value the
    # DNSSEC formatter ever produces).
    assert _dnssec_status_row("t", "d", True, "k", "", {"keys": [1, 2]}, "keys")[11] == "2"
    assert _dnssec_status_row("t", "d", True, "k", "", {"keys": (1, 2)}, "keys")[11] == "0"


def test_status_count_falsy_items_short_circuit_to_zero() -> None:
    # ``items = result.get(item_key) or []`` collapses every falsy value
    # (``False``/``0``/``0.0``/``""``/``None``) to ``[]`` before the count is
    # derived, so a falsy scalar never reaches the int/float branch.
    for falsy in (False, 0, 0.0, "", None):
        row = _dnssec_status_row("t", "d", True, "k", "", {"keys": falsy}, "keys")
        assert row[11] == "0"


def test_status_success_and_error_rendering() -> None:
    row = _dnssec_status_row(
        "t", "d", True, "ds", "zone", {"success": True, "error": "boom"}, "records"
    )
    assert row[12] == "true"
    assert row[13] == "boom"
    row2 = _dnssec_status_row("t", "d", False, "ds", "", {}, "records")
    assert row2[12] == "false"
    assert row2[13] == ""


def test_status_error_none_and_empty_render_empty() -> None:
    assert _dnssec_status_row("t", "d", True, "k", "", {"error": None}, "keys")[13] == ""
    assert _dnssec_status_row("t", "d", True, "k", "", {"error": ""}, "keys")[13] == ""
    assert _dnssec_status_row("t", "d", True, "k", "", {}, "keys")[13] == ""


def test_status_equals_oracle_spec_vectors() -> None:
    cases: list[tuple[str, str, bool, str, str, dict[str, object], str]] = [
        ("t", "d", True, "dnskey", "", {}, "keys"),
        ("t", "d", False, "ds", "zone", {"records": [1, 2], "success": 1}, "records"),
        ("t", "d", True, "chain", "z", {"keys": 7, "error": "x"}, "keys"),
        ("t", "d", True, "chain", "z", {"keys": "str"}, "keys"),
    ]
    for target, domain, validated, rt, name, result, key in cases:
        assert _dnssec_status_row(target, domain, validated, rt, name, result, key) == (
            _oracle_status_row(target, domain, validated, rt, name, result, key)
        )


def test_status_is_list_of_str_and_width() -> None:
    row = _dnssec_status_row("t", "d", True, "dnskey", "", {"keys": [1]}, "keys")
    assert isinstance(row, list)
    assert all(isinstance(col, str) for col in row)
    assert len(row) == len(_dnssec_csv_header())


def test_status_input_not_mutated() -> None:
    result: dict[str, object] = {"keys": [1, 2], "success": True, "error": "e"}
    snapshot = {"keys": [1, 2], "success": True, "error": "e"}
    _dnssec_status_row("t", "d", True, "dnskey", "", result, "keys")
    assert result == snapshot


# ---------------------------------------------------------------------------
# Seeded fuzz vs oracle + never-raise sweep
# ---------------------------------------------------------------------------


def _random_scalar(rng: random.Random) -> object:
    return rng.choice(
        [
            "",
            "text",
            "true",
            "false",
            0,
            1,
            -1,
            3.14,
            True,
            False,
            None,
            [],
            [1, 2, 3],
            (4, 5),
            {"nested": 1},
        ]
    )


def test_row_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        target = rng.choice(["", "1.2.3.4", "::1", "host"])
        domain = rng.choice(["", "example.com", "."])
        validated = rng.choice([True, False])
        record_type = rng.choice(["dnskey", "ds", "chain", ""])
        kwargs = {
            "name": rng.choice(["", "n", "a.b.c"]),
            "flags": rng.choice(["", "256", "257"]),
            "protocol": rng.choice(["", "3"]),
            "algorithm": rng.choice(["", "8", "13"]),
            "key_tag": rng.choice(["", "41382"]),
            "digest_type": rng.choice(["", "2"]),
            "digest": rng.choice(["", "deadbeef"]),
            "count": rng.choice(["", "1"]),
            "success": rng.choice(["", "true", "false"]),
            "error": rng.choice(["", "boom"]),
        }
        assert _dnssec_row(target, domain, validated, record_type, **kwargs) == (
            _oracle_row(target, domain, validated, record_type, **kwargs)
        )


def test_status_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        target = rng.choice(["", "1.2.3.4", "host"])
        domain = rng.choice(["", "example.com"])
        validated = rng.choice([True, False])
        record_type = rng.choice(["dnskey", "ds", "chain"])
        name = rng.choice(["", "zone", "sub.zone"])
        item_key = rng.choice(["keys", "records", "missing"])
        result: dict[str, object] = {}
        if rng.random() < 0.8:
            result[item_key] = _random_scalar(rng)
        if rng.random() < 0.5:
            result["success"] = _random_scalar(rng)
        if rng.random() < 0.5:
            result["error"] = _random_scalar(rng)
        assert _dnssec_status_row(
            target, domain, validated, record_type, name, result, item_key
        ) == _oracle_status_row(
            target, domain, validated, record_type, name, result, item_key
        )


def test_status_never_raises_on_hostile_shapes() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    hostile = [
        None,
        "",
        "text",
        0,
        1,
        -1,
        3.14,
        True,
        False,
        [],
        [1, 2],
        (1,),
        {},
        {"keys": 1},
        object(),
    ]
    for _ in range(3000):
        result: dict[str, object] = {}
        if rng.random() < 0.7:
            result[rng.choice(["keys", "records"])] = rng.choice(hostile)
        if rng.random() < 0.5:
            result["success"] = rng.choice(hostile)
        if rng.random() < 0.5:
            result["error"] = rng.choice(hostile)
        row = _dnssec_status_row(
            rng.choice(["", "t"]),
            rng.choice(["", "d"]),
            rng.choice([True, False]),
            rng.choice(["dnskey", "ds", "chain"]),
            rng.choice(["", "zone"]),
            result,
            rng.choice(["keys", "records", "missing"]),
        )
        assert isinstance(row, list)
        assert len(row) == len(_dnssec_csv_header())