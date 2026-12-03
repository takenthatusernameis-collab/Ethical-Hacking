"""Property tests locking the ``dnsbrute`` CSV row builders.

``_dnsbrute_csv_header``, ``_dnsbrute_subdomain_row`` and
``_dnsbrute_axfr_row`` build the rows emitted by
``format_dnsbrute_report_csv`` (one header row, then one row per subdomain
brute-force result, per AXFR record, and per recursive AXFR record). The
existing ``test_dnsbrute*`` tests only exercise ``_normalize_list`` and a few
fixed formatter examples, so a regression in the column order, the
``resolved`` truthiness rendering, the space-joined A/AAAA rendering, or the
``depth``/``zone`` defaulting in the AXFR row would still pass them.

These tests use an *independent* from-scratch oracle (no ``ethscan`` helper is
called) that re-derives every column from the documented spec, plus known
vectors, type/shape guarantees, a seeded hostile-shape fuzz against the
oracle, and a never-raise sweep proving the builders are total.
"""

from __future__ import annotations

import random

import pytest

from ethscan.dnsbrute import (
    _dnsbrute_axfr_row,
    _dnsbrute_csv_header,
    _dnsbrute_subdomain_row,
)

_PROPERTY_SEED = 20261203

# The documented column order (mirrors the CSV header contract).
_EXPECTED_HEADER = [
    "target",
    "domain",
    "record_type",
    "subdomain",
    "hostname",
    "a_records",
    "aaaa_records",
    "resolved",
    "nameserver",
    "zone",
    "depth",
    "success",
    "error",
    "record",
]


# ---------------------------------------------------------------------------
# Independent from-scratch oracles (never call the production helpers)
# ---------------------------------------------------------------------------


def _oracle_normalize_list(value: object) -> list[object]:
    """Re-derive ``_normalize_list`` from the spec.

    A ``list``/``tuple`` yields a fresh list of its items; every other shape
    (scalars, dicts, ``None``) yields ``[]`` so callers never raise on
    iteration.
    """
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value]


def _oracle_header() -> list[str]:
    """Re-derive the header row from the documented column list."""
    return list(_EXPECTED_HEADER)


def _oracle_subdomain_row(
    target: str, domain: str, entry: dict[str, object]
) -> list[str]:
    """Re-derive a subdomain brute-force row column-by-column from the spec."""
    a_records = _oracle_normalize_list(entry.get("a"))
    aaaa_records = _oracle_normalize_list(entry.get("aaaa"))
    return [
        target,
        domain,
        "subdomain",
        str(entry.get("subdomain", "")),
        str(entry.get("hostname", "")),
        " ".join(str(ip) for ip in a_records),
        " ".join(str(ip) for ip in aaaa_records),
        "true" if (a_records or aaaa_records) else "false",
        "",
        "",
        "",
        "",
        "",
        "",
    ]


def _oracle_axfr_row(
    target: str,
    domain: str,
    entry: dict[str, object],
    record: str,
    record_type: str,
) -> list[str]:
    """Re-derive an AXFR record row column-by-column from the spec."""
    return [
        target,
        domain,
        record_type,
        "",
        "",
        "",
        "",
        "",
        str(entry.get("nameserver", "")),
        str(entry.get("zone", domain)),
        str(entry.get("depth", 1)),
        "true" if entry.get("success") else "false",
        str(entry.get("error", "") or ""),
        record,
    ]


# ---------------------------------------------------------------------------
# Header row
# ---------------------------------------------------------------------------


def test_header_matches_documented_columns() -> None:
    assert _dnsbrute_csv_header() == _EXPECTED_HEADER


def test_header_equals_oracle() -> None:
    assert _dnsbrute_csv_header() == _oracle_header()


def test_header_is_a_fresh_list_of_str() -> None:
    header = _dnsbrute_csv_header()
    assert isinstance(header, list)
    assert all(isinstance(col, str) for col in header)
    # A fresh list each call: mutating one result must not affect the next.
    header.append("mutated")
    assert "mutated" not in _dnsbrute_csv_header()


def test_header_length_matches_row_width() -> None:
    # Every subdomain/AXFR row must have exactly the header's column count.
    width = len(_dnsbrute_csv_header())
    assert width == 14
    assert len(_dnsbrute_subdomain_row("t", "d", {})) == width
    assert len(_dnsbrute_axfr_row("t", "d", {}, "", "axfr")) == width


# ---------------------------------------------------------------------------
# Subdomain row (_dnsbrute_subdomain_row)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [
        {},
        {"subdomain": "www", "hostname": "www.example.com"},
        {"a": ["1.2.3.4"], "aaaa": ["::1"]},
        {"a": ["1.2.3.4", "5.6.7.8"], "aaaa": []},
        {"a": [], "aaaa": ["::1", "::2"]},
        {"a": None, "aaaa": None},
        {"a": "not-a-list", "aaaa": {"x": 1}},
        {"subdomain": None, "hostname": None, "a": [1, 2]},
    ],
)
def test_subdomain_row_spec_vectors(entry: dict[str, object]) -> None:
    assert _dnsbrute_subdomain_row("1.2.3.4", "example.com", entry) == (
        _oracle_subdomain_row("1.2.3.4", "example.com", entry)
    )


def test_subdomain_row_resolved_rendering() -> None:
    assert _dnsbrute_subdomain_row("t", "d", {"a": ["1.2.3.4"]})[7] == "true"
    assert _dnsbrute_subdomain_row("t", "d", {"aaaa": ["::1"]})[7] == "true"
    assert _dnsbrute_subdomain_row("t", "d", {})[7] == "false"
    assert _dnsbrute_subdomain_row("t", "d", {"a": []})[7] == "false"
    # A non-list/tuple ``a`` normalises to ``[]`` -> not resolved.
    assert _dnsbrute_subdomain_row("t", "d", {"a": "1.2.3.4"})[7] == "false"


def test_subdomain_row_a_aaaa_space_joined() -> None:
    row = _dnsbrute_subdomain_row("t", "d", {"a": ["1.1.1.1", "2.2.2.2"], "aaaa": ["::1"]})
    assert row[5] == "1.1.1.1 2.2.2.2"
    assert row[6] == "::1"
    empty = _dnsbrute_subdomain_row("t", "d", {})
    assert empty[5] == ""
    assert empty[6] == ""


def test_subdomain_row_is_list_of_str_and_width() -> None:
    row = _dnsbrute_subdomain_row("t", "d", {"subdomain": "n", "a": [1]})
    assert isinstance(row, list)
    assert all(isinstance(col, str) for col in row)
    assert len(row) == len(_dnsbrute_csv_header())


def test_subdomain_row_input_not_mutated_and_deterministic() -> None:
    entry: dict[str, object] = {"subdomain": "n", "a": ["1.1.1.1"], "aaaa": ["::1"]}
    snapshot = {"subdomain": "n", "a": ["1.1.1.1"], "aaaa": ["::1"]}
    first = _dnsbrute_subdomain_row("t", "d", entry)
    second = _dnsbrute_subdomain_row("t", "d", entry)
    assert first == second
    assert entry == snapshot


# ---------------------------------------------------------------------------
# AXFR row (_dnsbrute_axfr_row)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry,record,record_type",
    [
        ({}, "", "axfr"),
        ({"nameserver": "ns1", "zone": "example.com", "depth": 2}, "MX 10 mail", "axfr"),
        ({"success": True, "records_count": 3}, "A 1.2.3.4", "axfr"),
        ({"success": False, "error": "refused"}, "", "axfr"),
        ({"error": None}, "", "recursive_axfr"),
        ({"depth": 0, "zone": None}, "TXT x", "recursive_axfr"),
        ({"nameserver": None, "error": 0}, "", "axfr"),
    ],
)
def test_axfr_row_spec_vectors(
    entry: dict[str, object], record: str, record_type: str
) -> None:
    assert _dnsbrute_axfr_row("1.2.3.4", "example.com", entry, record, record_type) == (
        _oracle_axfr_row("1.2.3.4", "example.com", entry, record, record_type)
    )


def test_axfr_row_success_rendering() -> None:
    assert _dnsbrute_axfr_row("t", "d", {"success": True}, "", "axfr")[11] == "true"
    assert _dnsbrute_axfr_row("t", "d", {"success": False}, "", "axfr")[11] == "false"
    assert _dnsbrute_axfr_row("t", "d", {}, "", "axfr")[11] == "false"
    assert _dnsbrute_axfr_row("t", "d", {"success": 1}, "", "axfr")[11] == "true"


def test_axfr_row_error_rendering() -> None:
    assert _dnsbrute_axfr_row("t", "d", {"error": "boom"}, "", "axfr")[12] == "boom"
    assert _dnsbrute_axfr_row("t", "d", {"error": None}, "", "axfr")[12] == ""
    assert _dnsbrute_axfr_row("t", "d", {"error": 0}, "", "axfr")[12] == ""
    assert _dnsbrute_axfr_row("t", "d", {}, "", "axfr")[12] == ""


def test_axfr_row_depth_and_zone_defaults() -> None:
    # Missing depth -> "1"; missing zone -> the ``domain`` argument.
    row = _dnsbrute_axfr_row("t", "example.com", {}, "", "axfr")
    assert row[9] == "example.com"
    assert row[10] == "1"
    # Present values win, including falsy-but-present ``depth=0``/``zone=None``.
    row2 = _dnsbrute_axfr_row("t", "example.com", {"depth": 0, "zone": None}, "", "axfr")
    assert row2[9] == "None"
    assert row2[10] == "0"


def test_axfr_row_is_list_of_str_and_width() -> None:
    row = _dnsbrute_axfr_row("t", "d", {"nameserver": "ns"}, "rec", "axfr")
    assert isinstance(row, list)
    assert all(isinstance(col, str) for col in row)
    assert len(row) == len(_dnsbrute_csv_header())


def test_axfr_row_input_not_mutated_and_deterministic() -> None:
    entry: dict[str, object] = {"nameserver": "ns", "success": True, "error": "e"}
    snapshot = {"nameserver": "ns", "success": True, "error": "e"}
    first = _dnsbrute_axfr_row("t", "d", entry, "rec", "axfr")
    second = _dnsbrute_axfr_row("t", "d", entry, "rec", "axfr")
    assert first == second
    assert entry == snapshot


# ---------------------------------------------------------------------------
# Seeded fuzz vs oracle + never-raise sweep
# ---------------------------------------------------------------------------


def _random_scalar(rng: random.Random) -> object:
    return rng.choice(
        [
            "",
            "text",
            "1.2.3.4",
            "::1",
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


def test_subdomain_row_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        target = rng.choice(["", "1.2.3.4", "host"])
        domain = rng.choice(["", "example.com"])
        entry: dict[str, object] = {}
        if rng.random() < 0.8:
            entry["subdomain"] = _random_scalar(rng)
        if rng.random() < 0.8:
            entry["hostname"] = _random_scalar(rng)
        if rng.random() < 0.8:
            entry["a"] = _random_scalar(rng)
        if rng.random() < 0.8:
            entry["aaaa"] = _random_scalar(rng)
        assert _dnsbrute_subdomain_row(target, domain, entry) == (
            _oracle_subdomain_row(target, domain, entry)
        )


def test_axfr_row_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        target = rng.choice(["", "1.2.3.4", "host"])
        domain = rng.choice(["", "example.com"])
        entry: dict[str, object] = {}
        if rng.random() < 0.7:
            entry["nameserver"] = _random_scalar(rng)
        if rng.random() < 0.7:
            entry["zone"] = _random_scalar(rng)
        if rng.random() < 0.7:
            entry["depth"] = _random_scalar(rng)
        if rng.random() < 0.7:
            entry["success"] = _random_scalar(rng)
        if rng.random() < 0.7:
            entry["error"] = _random_scalar(rng)
        record = rng.choice(["", "A 1.2.3.4", "MX 10 mail"])
        record_type = rng.choice(["axfr", "recursive_axfr"])
        assert _dnsbrute_axfr_row(target, domain, entry, record, record_type) == (
            _oracle_axfr_row(target, domain, entry, record, record_type)
        )


def test_rows_never_raise_on_hostile_shapes() -> None:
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
        {"a": 1},
        object(),
    ]
    width = len(_dnsbrute_csv_header())
    for _ in range(3000):
        entry: dict[str, object] = {}
        if rng.random() < 0.7:
            entry[rng.choice(["subdomain", "hostname", "a", "aaaa"])] = rng.choice(hostile)
        if rng.random() < 0.7:
            entry[rng.choice(["nameserver", "zone", "depth", "success", "error"])] = (
                rng.choice(hostile)
            )
        sub = _dnsbrute_subdomain_row(
            rng.choice(["", "t"]), rng.choice(["", "d"]), entry
        )
        assert isinstance(sub, list)
        assert len(sub) == width
        axfr = _dnsbrute_axfr_row(
            rng.choice(["", "t"]),
            rng.choice(["", "d"]),
            entry,
            rng.choice(["", "rec"]),
            rng.choice(["axfr", "recursive_axfr"]),
        )
        assert isinstance(axfr, list)
        assert len(axfr) == width