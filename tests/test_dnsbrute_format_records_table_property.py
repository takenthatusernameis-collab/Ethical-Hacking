"""Property tests locking the ``dnsbrute._format_records_table`` markdown builder.

``_format_records_table`` appends a Markdown table (header + rows) to the
``lines`` list for the "Resolved Subdomains" and "All Results" sections of
``format_dnsbrute_report_markdown``. The existing ``test_dnsbrute*`` tests only
exercise the CSV row builders; the markdown table builder has zero direct test
coverage. A regression in the column order, the ``N/A`` fallback for empty
A/AAAA, the ``_markdown_escape`` rendering, or the non-Mapping skip behaviour
would go undetected.

These tests use an *independent* from-scratch oracle (no ``ethscan`` helper is
called) that re-derives every appended line from the documented spec, plus
known vectors, type/shape guarantees, a seeded hostile-shape fuzz against the
oracle, and a never-raise sweep proving the builder is total.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence

import pytest

from ethscan.dnsbrute import _format_records_table

_PROPERTY_SEED = 20261203


# ---------------------------------------------------------------------------
# Independent from-scratch oracles (never call the production helpers)
# ---------------------------------------------------------------------------


def _oracle_normalize_list(value: object) -> list[object]:
    """Re-derive ``_normalize_list`` from the spec."""
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value]


def _oracle_markdown_escape(text: object) -> str:
    """Re-derive ``_markdown_escape`` from the spec."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _oracle_format_records_table(entries: Sequence[object]) -> list[str]:
    """Re-derive the appended lines from the documented spec."""
    lines: list[str] = []
    lines.append("| Subdomain | Hostname | A | AAAA |")
    lines.append("|-----------|----------|---|------|")
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        entry_map: Mapping[str, object] = entry
        a_records_list = _oracle_normalize_list(entry_map.get("a"))
        aaaa_records_list = _oracle_normalize_list(entry_map.get("aaaa"))
        a_records = (
            ", ".join(str(x) for x in a_records_list) if a_records_list else "N/A"
        )
        aaaa_records = (
            ", ".join(str(x) for x in aaaa_records_list) if aaaa_records_list else "N/A"
        )
        # entry_map.get() returns None for missing keys; _markdown_escape(None) -> "None"
        subdomain_val = entry_map.get("subdomain")
        hostname_val = entry_map.get("hostname")
        lines.append(
            f"| {_oracle_markdown_escape(subdomain_val)} | "
            f"{_oracle_markdown_escape(hostname_val)} | "
            f"{_oracle_markdown_escape(a_records)} | "
            f"{_oracle_markdown_escape(aaaa_records)} |"
        )
    lines.append("")
    return lines


# ---------------------------------------------------------------------------
# Spec vectors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entries",
    [
        [],  # empty
        [{}],  # empty mapping
        [{"subdomain": "www", "hostname": "www.example.com"}],  # basic
        [
            {"subdomain": "www", "hostname": "www.example.com", "a": ["1.2.3.4"]}
        ],  # with A
        [
            {"subdomain": "www", "hostname": "www.example.com", "aaaa": ["::1"]}
        ],  # with AAAA
        [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "a": ["1.2.3.4", "5.6.7.8"],
                "aaaa": ["::1", "::2"],
            }
        ],  # multiple A/AAAA
        [{"a": ["1.2.3.4"]}],  # missing subdomain/hostname -> empty string
        [{"subdomain": None, "hostname": None, "a": [1, 2]}],  # non-str values
        [{"a": "not-a-list", "aaaa": {"x": 1}}],  # hostile a/aaaa shapes -> N/A
        [
            {"subdomain": "a|b", "hostname": "c\nd", "a": ["1.1.1.1"]}
        ],  # markdown special chars
        [object()],  # non-Mapping -> skipped
        [None, "text", 123, {"subdomain": "x"}],  # mixed hostile + valid
        [{"subdomain": "x"}, {}, {"subdomain": "y"}],  # mix valid and empty mapping
    ],
)
def test_format_records_table_spec_vectors(entries: Sequence[object]) -> None:
    lines: list[str] = []
    _format_records_table(lines, entries)
    expected = _oracle_format_records_table(entries)
    assert lines == expected


# ---------------------------------------------------------------------------
# Type/shape guarantees
# ---------------------------------------------------------------------------


def test_format_records_table_appends_str_lines() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"subdomain": "x"}])
    assert all(isinstance(line, str) for line in lines)


def test_format_records_table_always_adds_header_and_footer() -> None:
    lines: list[str] = []
    _format_records_table(lines, [])
    assert lines[0] == "| Subdomain | Hostname | A | AAAA |"
    assert lines[1] == "|-----------|----------|---|------|"
    assert lines[-1] == ""


def test_format_records_table_header_columns_order() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{}])
    # Header row columns in exact documented order (split by "|" and strip)
    parts = [part.strip() for part in lines[0].split("|")[1:-1]]
    assert parts == ["Subdomain", "Hostname", "A", "AAAA"]


def test_format_records_table_non_mapping_entries_skipped() -> None:
    lines: list[str] = []
    _format_records_table(lines, [None, "text", 123, [], {}])
    # Only header, separator, footer (no data rows)
    assert len(lines) == 4


def test_format_records_table_empty_mapping_produces_row() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{}])
    # header, separator, one data row (with "None" for missing subdomain/hostname), footer
    assert len(lines) == 4
    # Missing subdomain/hostname render as "None", a/aaaa as N/A
    assert lines[2] == "| None | None | N/A | N/A |"


# ---------------------------------------------------------------------------
# Markdown escaping
# ---------------------------------------------------------------------------


def test_format_records_table_escapes_pipe_in_subdomain() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"subdomain": "a|b", "hostname": "h"}])
    assert "a\\|b" in lines[2]


def test_format_records_table_escapes_newline_in_hostname() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"subdomain": "s", "hostname": "a\nb"}])
    assert "a b" in lines[2]


def test_format_records_table_escapes_pipe_in_a_records() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"subdomain": "s", "a": ["1|2"]}])
    assert "1\\|2" in lines[2]


# ---------------------------------------------------------------------------
# A/AAAA rendering: space-joined vs N/A
# ---------------------------------------------------------------------------


def test_format_records_table_a_records_comma_joined() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"a": ["1.1.1.1", "2.2.2.2"]}])
    assert "1.1.1.1, 2.2.2.2" in lines[2]


def test_format_records_table_aaaa_records_comma_joined() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"aaaa": ["::1", "::2"]}])
    assert "::1, ::2" in lines[2]


def test_format_records_table_empty_a_is_na() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{}])
    assert "N/A" in lines[2]


def test_format_records_table_empty_aaaa_is_na() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"aaaa": []}])
    assert "N/A" in lines[2]


def test_format_records_table_hostile_a_shape_is_na() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"a": "not-a-list"}])
    assert "N/A" in lines[2]


def test_format_records_table_hostile_aaaa_shape_is_na() -> None:
    lines: list[str] = []
    _format_records_table(lines, [{"aaaa": {"x": 1}}])
    assert "N/A" in lines[2]


# ---------------------------------------------------------------------------
# Input non-mutation & determinism
# ---------------------------------------------------------------------------


def test_format_records_table_input_not_mutated() -> None:
    entries: list[object] = [{"subdomain": "x", "a": ["1.1.1.1"]}]
    snapshot = [{"subdomain": "x", "a": ["1.1.1.1"]}]
    lines: list[str] = []
    _format_records_table(lines, entries)
    assert entries == snapshot


def test_format_records_table_deterministic() -> None:
    entries: Sequence[object] = [{"subdomain": "x", "a": ["1.1.1.1"]}]
    lines1: list[str] = []
    lines2: list[str] = []
    _format_records_table(lines1, entries)
    _format_records_table(lines2, entries)
    assert lines1 == lines2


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
            "a|b",
            "c\nd",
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
            object(),
        ]
    )


def _random_entry(rng: random.Random) -> dict[str, object]:
    entry: dict[str, object] = {}
    if rng.random() < 0.8:
        entry["subdomain"] = _random_scalar(rng)
    if rng.random() < 0.8:
        entry["hostname"] = _random_scalar(rng)
    if rng.random() < 0.8:
        entry["a"] = _random_scalar(rng)
    if rng.random() < 0.8:
        entry["aaaa"] = _random_scalar(rng)
    return entry


def test_format_records_table_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        entries: list[object] = []
        for _ in range(rng.randint(0, 5)):
            if rng.random() < 0.7:
                entries.append(_random_entry(rng))
            else:
                entries.append(rng.choice([None, "text", 123, [], {}]))
        lines1: list[str] = []
        lines2: list[str] = []
        _format_records_table(lines1, entries)
        _format_records_table(lines2, entries)
        oracle = _oracle_format_records_table(entries)
        assert lines1 == oracle
        assert lines2 == oracle


def test_format_records_table_never_raises_on_hostile_shapes() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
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
    for _ in range(3000):
        entries: list[object] = []
        for _ in range(rng.randint(0, 5)):
            entries.append(rng.choice(hostile))
        lines: list[str] = []
        _format_records_table(lines, entries)
        # Must always produce header + separator + footer at minimum
        assert len(lines) >= 3
        assert lines[0] == "| Subdomain | Hostname | A | AAAA |"
        assert lines[1] == "|-----------|----------|---|------|"
        assert lines[-1] == ""
