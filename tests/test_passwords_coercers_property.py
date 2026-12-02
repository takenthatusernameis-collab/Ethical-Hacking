"""Property tests locking the ``passwords`` hostile-input report coercers.

``_as_passwords_list`` coerces a hostile ``passwords`` value into a list of
strings and ``_as_audit_rows`` coerces a hostile ``results`` value into safe
``(password, eval_data)`` pairs whose ``eval_data`` is always a dict. Both back
the JSON/Markdown/CSV audit formatters (``format_audit_report_json`` /
``format_audit_report_markdown`` / ``format_audit_report_csv``), which call
``len(passwords)``, ``pwd.replace("|", ...)`` and ``eval_data.get(...)``; a
hand-crafted ``passwords``/``results`` carrying a non-list, a non-string
password or a non-dict ``eval_data`` must never make a formatter raise.

The existing ``test_passwords*`` tests only exercise the formatters and the
strength estimators, not these two coercers directly, so a regression that let
a hostile shape through (raising ``TypeError``/``AttributeError`` in a
formatter) would still pass them. These tests use an *independent* from-scratch
oracle (neither call the production helpers) plus a seeded hostile-shape fuzz
and a never-raise sweep over arbitrary objects.
"""

from __future__ import annotations

import json
import random
from typing import Any

import pytest

from ethscan.passwords import _as_audit_rows, _as_passwords_list

_PROPERTY_SEED = 20261202


def _oracle_passwords_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    if isinstance(value, str):
        return [value]
    return []


def _oracle_as_dict(value: Any) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _oracle_audit_rows(value: Any) -> list[tuple[str, dict[str, object]]]:
    rows: list[tuple[str, dict[str, object]]] = []
    if not isinstance(value, (list, tuple)):
        return rows
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        pwd, eval_data = item
        if not isinstance(pwd, str):
            pwd = str(pwd)
        rows.append((pwd, _oracle_as_dict(eval_data)))
    return rows


# ---------------------------------------------------------------------------
# Spec vectors: _as_passwords_list
# ---------------------------------------------------------------------------

_PASSWORDS_SPEC_VECTORS: list[tuple[Any, list[str]]] = [
    (None, []),
    (123, []),
    (1.5, []),
    (True, []),
    (b"bytes", []),
    ({"a": 1}, []),
    ({"a", "b"}, []),
    (object(), []),
    ("", [""]),
    ("single", ["single"]),
    ([], []),
    ((), []),
    (["a", "b"], ["a", "b"]),
    (("a", "b"), ["a", "b"]),
    ([1, 2, 3], ["1", "2", "3"]),
    ([None, True, 1.5], ["None", "True", "1.5"]),
    (["a", ["nested"], {"k": "v"}], ["a", "['nested']", "{'k': 'v'}"]),
]


@pytest.mark.parametrize(("value", "expected"), _PASSWORDS_SPEC_VECTORS)
def test_as_passwords_list_spec(value: Any, expected: list[str]) -> None:
    assert _as_passwords_list(value) == expected
    assert _as_passwords_list(value) == _oracle_passwords_list(value)


def test_as_passwords_list_returns_list_of_str() -> None:
    for value in (None, "x", 1, 1.0, b"x", {"a": 1}, ["a", 1], ("b", 2), object()):
        result = _as_passwords_list(value)
        assert type(result) is list
        assert all(type(item) is str for item in result)


def test_as_passwords_list_accepts_list_subclass() -> None:
    class MyList(list):  # type: ignore[type-arg]
        pass

    value = MyList(["a", "b"])
    assert _as_passwords_list(value) == ["a", "b"]


def test_as_passwords_list_idempotent() -> None:
    for value in (None, "x", ["a", 1, None], ("b", 2), 3.5, 123):
        once = _as_passwords_list(value)
        assert _as_passwords_list(once) == once


def test_as_passwords_list_does_not_mutate_input() -> None:
    original = ["a", 1, None]
    snapshot = list(original)
    _as_passwords_list(original)
    assert original == snapshot


# ---------------------------------------------------------------------------
# Spec vectors: _as_audit_rows
# ---------------------------------------------------------------------------

_GOOD_EVAL: dict[str, object] = {
    "length": 3,
    "entropy": 1.0,
    "common": False,
    "patterns": False,
    "too_short": False,
    "score": 10.0,
    "verdict": "weak",
    "salt": False,
    "pepper": False,
}

_AUDIT_SPEC_VECTORS: list[tuple[Any, list[tuple[str, dict[str, object]]]]] = [
    (None, []),
    ("notalist", []),
    (123, []),
    ({"results": []}, []),
    ([], []),
    ((), []),
    (["notapair"], []),
    ([("only-one",)], []),
    ([("a", "b", "c")], []),
    ([("pwd", _GOOD_EVAL)], [("pwd", _GOOD_EVAL)]),
    ([["pwd", _GOOD_EVAL]], [("pwd", _GOOD_EVAL)]),
    ([("pwd", None)], [("pwd", {})]),
    ([("pwd", "notdict")], [("pwd", {})]),
    ([(1, _GOOD_EVAL)], [("1", _GOOD_EVAL)]),
    ([(None, _GOOD_EVAL)], [("None", _GOOD_EVAL)]),
    ([("pwd", _GOOD_EVAL), "skip", (1, 2, 3), ("ok", {})], [("pwd", _GOOD_EVAL), ("ok", {})]),
]


@pytest.mark.parametrize(("value", "expected"), _AUDIT_SPEC_VECTORS)
def test_as_audit_rows_spec(
    value: Any, expected: list[tuple[str, dict[str, object]]]
) -> None:
    assert _as_audit_rows(value) == expected
    assert _as_audit_rows(value) == _oracle_audit_rows(value)


def test_as_audit_rows_pair_shape_and_types() -> None:
    for value in (
        None,
        "x",
        [("pwd", _GOOD_EVAL)],
        [("pwd", None), "skip", (1, 2, 3)],
        [(1, "notdict")],
    ):
        rows = _as_audit_rows(value)
        assert type(rows) is list
        for row in rows:
            assert type(row) is tuple
            assert len(row) == 2
            pwd, eval_data = row
            assert type(pwd) is str
            assert type(eval_data) is dict


def test_as_audit_rows_accepts_tuple_subclass() -> None:
    class MyTuple(tuple):  # type: ignore[type-arg]
        pass

    value = MyTuple([("pwd", _GOOD_EVAL)])
    assert _as_audit_rows(value) == [("pwd", _GOOD_EVAL)]


def test_as_audit_rows_idempotent() -> None:
    for value in (
        None,
        "x",
        [("pwd", _GOOD_EVAL)],
        [("pwd", None), "skip", (1, 2, 3)],
        [(1, "notdict")],
    ):
        once = _as_audit_rows(value)
        assert _as_audit_rows(once) == once


def test_as_audit_rows_does_not_mutate_input() -> None:
    original = [("pwd", _GOOD_EVAL), "skip", (1, 2, 3)]
    snapshot = list(original)
    _as_audit_rows(original)
    assert original == snapshot


# ---------------------------------------------------------------------------
# Seeded fuzz: production must agree with the independent oracle
# ---------------------------------------------------------------------------

_HOSTILE_SHAPES: list[Any] = [
    None,
    True,
    False,
    0,
    1,
    -1,
    255,
    2**32,
    3.5,
    float("nan"),
    float("inf"),
    "",
    "single",
    "ab",
    b"\x00\x01",
    (),
    (1, "a"),
    [],
    ["a", 1, None],
    {},
    {"a": 1},
    set(),
    {"x"},
    object(),
    [("pwd", _GOOD_EVAL)],
    [("pwd", None), "skip", (1, 2, 3)],
    [(1, "notdict")],
    [["pwd", _GOOD_EVAL]],
    [("only",)],
    [("a", "b", "c")],
]


def test_coercers_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    pool = _HOSTILE_SHAPES + [
        [rng.randint(-5, 5) for _ in range(rng.randint(0, 4))],
        tuple(rng.randint(0, 255) for _ in range(rng.randint(0, 4))),
        rng.randint(-(2**40), 2**40),
        [(str(rng.randint(0, 9)), None) for _ in range(rng.randint(0, 3))],
    ]
    for _ in range(4000):
        value = rng.choice(pool)
        assert _as_passwords_list(value) == _oracle_passwords_list(value)
        assert _as_audit_rows(value) == _oracle_audit_rows(value)


def test_coercers_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        value = rng.choice(_HOSTILE_SHAPES)
        passwords = _as_passwords_list(value)
        rows = _as_audit_rows(value)
        assert type(passwords) is list
        assert all(type(item) is str for item in passwords)
        assert type(rows) is list
        # The exact operations the formatters perform must not raise.
        len(passwords)
        for pwd, eval_data in rows:
            assert type(pwd) is str
            assert type(eval_data) is dict
            pwd.replace("|", "\\|")
            eval_data.get("length", 0)
            eval_data.get("entropy", 0.0)
            eval_data.get("verdict", "")
        json.dumps({"passwords": passwords, "rows": rows}, default=str)