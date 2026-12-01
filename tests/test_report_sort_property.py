"""Property tests locking the pure ``report._sort_audit_results`` helper.

``ethscan.report._sort_audit_results`` orders password-audit result dicts for
the report. Its contract is small but easy to regress:

* ``sort_by`` outside ``VALID_SORT_KEYS`` (``None`` included) returns a *copy*
  of the input in its original order;
* ``"score"`` / ``"length"`` sort numerically, ``"verdict"`` sorts
  case-insensitively as a string;
* the sort is *stable* (equal keys keep their input order) and the input list
  is never mutated.

The helper is only ever exercised indirectly through ``run_report`` (there is
no ``test_*`` module that names it and no ``*_property.py`` / ``oracle_verify_*``
counterpart), so a regression in the key selection, the descending flag, or the
copy/stability guarantees would slip past the existing suite.

These tests use an *independent* from-scratch oracle: a hand-written stable
insertion sort (deliberately not Python's ``sorted``) that re-derives the
expected order directly from the documented contract and never calls
``_sort_audit_results``. Thousands of generated inputs are asserted to agree
exactly, and targeted cases pin the copy/stability/invalid-key guarantees.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.report import VALID_SORT_KEYS, _sort_audit_results

_PROPERTY_SEED = 20261201

# Independent copy of the documented key set (kept local so the oracle never
# reads ethscan's module-level state).
_VALID: tuple[str, ...] = ("score", "verdict", "length")

_VERDICTS: tuple[str, ...] = (
    "WEAK",
    "weak",
    "Strong",
    "STRONG",
    "Medium",
    "medium",
    "ok",
    "",
)


def _oracle_key(item: dict[str, Any], sort_by: str) -> Any:
    if sort_by == "verdict":
        return str(item["verdict"]).lower()
    return item[sort_by]


def _oracle_sort(
    results: list[dict[str, Any]],
    sort_by: str | None,
    sort_desc: bool,
) -> list[dict[str, Any]]:
    """Stable insertion sort re-derived from the contract (no ``sorted``)."""
    if sort_by not in _VALID:
        return list(results)
    out = list(results)
    for i in range(1, len(out)):
        cur = out[i]
        cur_key = _oracle_key(cur, sort_by)
        j = i - 1
        while j >= 0:
            prev_key = _oracle_key(out[j], sort_by)
            shift = prev_key < cur_key if sort_desc else prev_key > cur_key
            if not shift:
                break
            out[j + 1] = out[j]
            j -= 1
        out[j + 1] = cur
    return out


def _make_item(rng: random.Random) -> dict[str, Any]:
    return {
        "score": rng.randint(-20, 120),
        "verdict": rng.choice(_VERDICTS),
        "length": rng.randint(0, 60),
    }


def test_valid_keys_match_documented_set() -> None:
    assert tuple(VALID_SORT_KEYS) == _VALID


def test_matches_oracle_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED)
    choices: list[str | None] = [None, "score", "verdict", "length", "bogus", "", "SCORE", " length"]
    for _ in range(3000):
        n = rng.randint(0, 8)
        items = [_make_item(rng) for _ in range(n)]
        sort_by = rng.choice(choices)
        sort_desc = rng.choice((True, False))
        expected = _oracle_sort(items, sort_by, sort_desc)
        got = _sort_audit_results(items, sort_by, sort_desc)
        assert got == expected


def test_returns_new_list_and_does_not_mutate_input() -> None:
    items = [
        {"score": 3, "verdict": "Weak", "length": 2},
        {"score": 1, "verdict": "Strong", "length": 7},
        {"score": 1, "verdict": "weak", "length": 7},
    ]
    snapshot = [dict(item) for item in items]
    for sort_by in _VALID:
        for sort_desc in (True, False):
            result = _sort_audit_results(items, sort_by, sort_desc)
            assert result is not items
            assert items == snapshot


@pytest.mark.parametrize("sort_by", [None, "", "bogus", "SCORE", "Score", " length", "verdicts"])
def test_invalid_sort_by_preserves_order(sort_by: str | None) -> None:
    items = [
        {"score": 9, "verdict": "Weak", "length": 1},
        {"score": 1, "verdict": "Strong", "length": 9},
        {"score": 5, "verdict": "Medium", "length": 5},
    ]
    result = _sort_audit_results(items, sort_by, True)
    assert result == items
    assert result is not items


def test_stability_on_equal_keys() -> None:
    items = [
        {"score": 5, "verdict": "Weak", "length": 3},
        {"score": 5, "verdict": "Strong", "length": 3},
        {"score": 5, "verdict": "Medium", "length": 3},
    ]
    for sort_desc in (True, False):
        result = _sort_audit_results(items, "score", sort_desc)
        assert [item["verdict"] for item in result] == ["Weak", "Strong", "Medium"]


def test_verdict_sort_is_case_insensitive_and_stable() -> None:
    items = [
        {"score": 0, "verdict": "WEAK", "length": 0},
        {"score": 0, "verdict": "strong", "length": 0},
        {"score": 0, "verdict": "Weak", "length": 0},
    ]
    result = _sort_audit_results(items, "verdict", False)
    assert [item["verdict"] for item in result] == ["strong", "WEAK", "Weak"]


def test_descending_numeric_order() -> None:
    items = [
        {"score": 1, "verdict": "a", "length": 10},
        {"score": 7, "verdict": "b", "length": 2},
        {"score": 4, "verdict": "c", "length": 5},
    ]
    assert [item["score"] for item in _sort_audit_results(items, "score", True)] == [7, 4, 1]
    assert [item["length"] for item in _sort_audit_results(items, "length", True)] == [10, 5, 2]


def test_empty_and_single_element() -> None:
    empty: list[dict[str, Any]] = []
    for sort_by in (None, "score", "verdict", "length"):
        result = _sort_audit_results(empty, sort_by, True)
        assert result == []
        assert result is not empty
    single = [{"score": 1, "verdict": "Weak", "length": 1}]
    assert _sort_audit_results(single, "score", False) == single


def test_never_raises_for_well_typed_input() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    choices: list[str | None] = [None, "score", "verdict", "length", "bogus", ""]
    for _ in range(2000):
        items = [_make_item(rng) for _ in range(rng.randint(0, 10))]
        _sort_audit_results(items, rng.choice(choices), rng.choice((True, False)))