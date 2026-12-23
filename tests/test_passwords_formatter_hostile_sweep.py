"""Permanent sweep test: hostile password audit inputs never raise in formatters.

Covers ``format_audit_report_json``, ``format_audit_report_markdown`` and
``format_audit_report_csv``. These formatters take multiple parameters
(``passwords`` and ``results`` plus optional sort/salt/pepper options), so the
repo-wide single-argument formatter sweep skips them; this module closes that
gap.

``passwords`` is coerced to a list of strings and ``results`` to safe
``(password, eval_data)`` pairs (malformed entries skipped, non-dict eval_data
to ``{}``) before rendering, so every hostile shape yields a ``str`` and never
raises. The JSON variant stays parseable and the CSV variant stays rectangular
with its canonical header.
"""
from __future__ import annotations

import csv
import io
import json
from typing import Any, Callable, cast

import pytest

from ethscan.passwords import (
    format_audit_report_csv,
    format_audit_report_json,
    format_audit_report_markdown,
)

AUDIT_FORMATTERS: list[Callable[..., str]] = [
    format_audit_report_json,
    format_audit_report_markdown,
    format_audit_report_csv,
]


def _formatter_id(value: object) -> str:
    return getattr(value, "__name__", str(value))


# Hostile ``passwords``: non-list/str, lists with non-string elements, dicts.
HOSTILE_PASSWORDS: list[Any] = [
    None,
    1,
    0,
    True,
    "password",
    ["password", "correct-Horse-battery-staple-9x!"],
    [None],
    [1],
    ["ok", None, 1, 2.5, {"nested": True}],
    {"password": "dict"},
    b"bytes",
]

# Hostile ``results``: non-list, malformed tuples (wrong length / non-tuple),
# and pairs whose eval_data is not a dict or carries hostile field values.
HOSTILE_RESULTS: list[Any] = [
    None,
    1,
    "results",
    {"password": {}},
    3.14,
    [],
    [None],
    [1],
    [("password", None)],
    [("password", 1)],
    [("password", "notadict")],
    [("password", ["not", "a", "dict"])],
    [("password", {"length": None})],
    [("password", {"entropy": float("nan"), "score": float("inf")})],
    [("password", {"verdict": ["nested"]})],
    [("password", {"common": "yes", "too_short": "maybe"})],
    [("a", {"length": 1}), ("b", {"entropy": 0.5, "verdict": "ok"})],
    [("a", {}), ("b", {"score": 1.5}), ("c", {"verdict": ""})],
    [(None, {"length": 1})],
    [(1, None)],
    [("password", {1: "non-string-key"})],
]

WELL_FORMED_RESULTS: list[tuple[str, dict[str, Any]]] = [
    ("password", {
        "length": 8,
        "entropy": 0.5,
        "common": False,
        "patterns": False,
        "too_short": False,
        "score": 1.5,
        "verdict": "moderately strong",
        "salt": False,
        "pepper": False,
    }),
    ("correct-Horse-battery-staple-9x!", {
        "length": 28,
        "entropy": 4.0,
        "common": False,
        "patterns": False,
        "too_short": False,
        "score": 4.0,
        "verdict": "strong",
        "salt": False,
        "pepper": False,
    }),
]


# ---------------------------------------------------------------------------
# Hostile ``passwords`` / ``results`` combinations across every formatter.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("formatter", AUDIT_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("passwords", HOSTILE_PASSWORDS)
@pytest.mark.parametrize("results", HOSTILE_RESULTS)
def test_format_audit_report_formatters_tolerate_hostile_input(
    formatter: Callable[..., str], passwords: Any, results: Any
) -> None:
    output = formatter(cast(Any, passwords), cast(Any, results))
    assert isinstance(output, str)


def test_format_audit_report_json_hostile_input_is_parseable() -> None:
    """The JSON variant must stay parseable for every hostile combination."""
    for passwords in HOSTILE_PASSWORDS:
        for results in HOSTILE_RESULTS:
            output = format_audit_report_json(cast(Any, passwords), cast(Any, results))
            parsed = json.loads(output)
            assert isinstance(parsed, dict)
            assert "passwords_audited" in parsed
            assert isinstance(parsed["results"], list)


def test_format_audit_report_markdown_hostile_input_is_safe() -> None:
    """The Markdown variant always carries the report header."""
    for passwords in HOSTILE_PASSWORDS:
        for results in HOSTILE_RESULTS:
            output = format_audit_report_markdown(cast(Any, passwords), cast(Any, results))
            assert isinstance(output, str)
            assert "# Password Audit Report" in output


def test_format_audit_report_csv_hostile_input_is_rectangular() -> None:
    """The CSV variant stays rectangular with the canonical header."""
    header = [
        "password",
        "length",
        "entropy",
        "common",
        "patterns",
        "too_short",
        "score",
        "verdict",
        "salt",
        "pepper",
    ]
    for passwords in HOSTILE_PASSWORDS:
        for results in HOSTILE_RESULTS:
            output = format_audit_report_csv(cast(Any, passwords), cast(Any, results))
            rows = list(csv.reader(io.StringIO(output)))
            assert rows, "expected at least the header row"
            assert rows[0] == header
            width = len(rows[0])
            assert all(len(row) == width for row in rows), "CSV must be rectangular"


# ---------------------------------------------------------------------------
# Well-formed input is preserved (no over-eager dropping/altering).
# ---------------------------------------------------------------------------


def test_format_audit_report_json_well_formed_preserved() -> None:
    passwords = ["password", "correct-Horse-battery-staple-9x!"]
    data = json.loads(
        format_audit_report_json(passwords, cast(Any, WELL_FORMED_RESULTS))
    )
    assert data["passwords_audited"] == 2
    assert len(data["results"]) == 2
    assert data["results"][0]["password"] == "password"
    assert data["results"][0]["length"] == 8
    assert data["results"][1]["verdict"] == "strong"


def test_format_audit_report_markdown_well_formed_preserved() -> None:
    output = format_audit_report_markdown(
        ["password"], cast(Any, WELL_FORMED_RESULTS[:1])
    )
    assert "password" in output
    assert "moderately strong" in output


def test_format_audit_report_csv_well_formed_preserved() -> None:
    output = format_audit_report_csv(
        ["password"], cast(Any, WELL_FORMED_RESULTS[:1])
    )
    rows = list(csv.reader(io.StringIO(output)))
    assert len(rows) == 2, f"expected header + 1 data row, got {len(rows)}"
    assert rows[1][0] == "password"
    assert rows[1][1] == "8"


def test_format_audit_report_markdown_shows_salt_and_pepper_flags() -> None:
    output = format_audit_report_markdown(
        ["password"],
        cast(Any, WELL_FORMED_RESULTS[:1]),
        salt="s3cr3t",
        pepper="p3pp3r",
    )
    assert "**Salt:** applied" in output
    assert "**Pepper:** applied" in output


def test_format_audit_report_json_shows_salt_and_pepper_flags() -> None:
    data = json.loads(
        format_audit_report_json(
            ["password"], cast(Any, WELL_FORMED_RESULTS[:1]), salt="s3cr3t", pepper="p3pp3r"
        )
    )
    assert data["salt"] is True
    assert data["pepper"] is True
