"""Property tests locking the pure ``config._normalize_format_key`` helper.

``ethscan.config._normalize_format_key`` remaps the *documented* ``format``
config key onto the working ``fmt`` Click dest before a config dict is turned
into a ``default_map``. Its contract is small but easy to regress:

* a non-``dict`` argument is returned unchanged (identity passthrough);
* a ``dict`` without a ``"format"`` key is returned unchanged (identity
  passthrough, the *same* object);
* a ``dict`` *with* ``"format"`` yields a **new** dict (the input is never
  mutated) in which ``"format"`` is removed and ``"fmt"`` is set to the format
  value **unless** an explicit ``"fmt"`` is already present (it is not
  clobbered); all other keys are preserved.

The helper is only ever exercised indirectly through ``build_default_map``
(there is no ``test_*`` module that names it and no ``*_property.py`` /
``oracle_verify_*`` counterpart), so a regression in the remap, the
no-clobber rule, or the copy/passthrough guarantees would slip past the
existing suite.

These tests use an *independent* from-scratch oracle that re-derives the
expected result directly from the documented contract and never calls
``_normalize_format_key``. Thousands of generated inputs are asserted to agree
exactly, and targeted cases pin the copy / no-clobber / passthrough guarantees.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.config import _normalize_format_key

_PROPERTY_SEED = 20261201

# Independent copy of the working format dest (kept local so the oracle never
# reads ethscan's module-level state).
_FMT = "fmt"

_NON_DICT: tuple[Any, ...] = (
    None,
    True,
    False,
    0,
    1,
    -7,
    3.5,
    0.0,
    float("nan"),
    float("inf"),
    "",
    "format",
    b"format",
    b"",
    (),
    ("format",),
    ["format"],
    set(),
    {"format"},
    frozenset(),
    object(),
    complex(1, 2),
)


def _oracle(options: Any) -> Any:
    """Re-derive the remap from the contract (never calls the real helper)."""
    if not isinstance(options, dict):
        return options
    if "format" not in options:
        return options
    out = dict(options)
    value = out["format"]
    del out["format"]
    if _FMT not in out:
        out[_FMT] = value
    return out


def _assert_matches_oracle(options: Any) -> Any:
    expected = _oracle(options)
    got = _normalize_format_key(options)
    assert got == expected
    return got


def test_non_dict_is_identity_passthrough() -> None:
    for value in _NON_DICT:
        got = _normalize_format_key(value)  # type: ignore[arg-type]
        assert got is value


def test_dict_without_format_is_identity_passthrough() -> None:
    for options in (
        {},
        {"fmt": "json"},
        {"other": 1},
        {"fmt": "json", "other": 1, "timeout": 5},
    ):
        got = _normalize_format_key(options)
        assert got is options
        assert got == options


def test_format_is_remapped_to_fmt() -> None:
    options = {"format": "markdown"}
    got = _normalize_format_key(options)
    assert got == {"fmt": "markdown"}
    assert "format" not in got
    assert got is not options


def test_existing_fmt_is_not_clobbered() -> None:
    options = {"format": "markdown", "fmt": "json"}
    got = _normalize_format_key(options)
    assert got == {"fmt": "json"}
    assert "format" not in got


def test_other_keys_are_preserved() -> None:
    options = {"format": "markdown", "timeout": 3, "workers": 9, "fmt": "csv"}
    got = _normalize_format_key(options)
    assert got == {"timeout": 3, "workers": 9, "fmt": "csv"}


def test_input_is_never_mutated() -> None:
    options = {"format": "markdown", "timeout": 3}
    snapshot = dict(options)
    _normalize_format_key(options)
    assert options == snapshot


@pytest.mark.parametrize(
    "value",
    ["markdown", "json", "csv", "", 0, 1, None, True, 3.5, ["x"], {"y": 1}, b"z"],
)
def test_format_value_is_copied_verbatim(value: Any) -> None:
    got = _normalize_format_key({"format": value})
    assert got == {"fmt": value}


def test_result_is_new_dict_only_when_format_present() -> None:
    with_format = {"format": "json"}
    assert _normalize_format_key(with_format) is not with_format
    without_format = {"fmt": "json"}
    assert _normalize_format_key(without_format) is without_format


def test_idempotent_after_first_remap() -> None:
    for options in (
        {"format": "markdown"},
        {"format": "markdown", "fmt": "json"},
        {"format": "markdown", "other": 1},
        {},
        {"fmt": "json"},
    ):
        once = _normalize_format_key(options)
        twice = _normalize_format_key(once)
        assert twice == once
        # A second pass has no "format" key left, so it is an identity return.
        assert twice is once


def test_matches_oracle_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED)
    keys = ["format", "fmt", "other", "timeout", "workers", "", "FORMAT"]
    values: list[Any] = [
        "markdown",
        "json",
        "csv",
        "",
        0,
        1,
        -3,
        None,
        True,
        False,
        2.5,
        ["a"],
        {"b": 1},
        b"c",
    ]
    for _ in range(4000):
        options: dict[str, Any] = {}
        for _ in range(rng.randint(0, 6)):
            options[rng.choice(keys)] = rng.choice(values)
        _assert_matches_oracle(options)


def test_exhaustive_small_key_alphabet() -> None:
    # Every subset of {format, fmt, other} x a small value matrix.
    key_sets: list[tuple[str, ...]] = [
        (),
        ("format",),
        ("fmt",),
        ("other",),
        ("format", "fmt"),
        ("format", "other"),
        ("fmt", "other"),
        ("format", "fmt", "other"),
    ]
    format_values: list[Any] = ["markdown", "", 0, None]
    fmt_values: list[Any] = ["json", "csv", 0, None]
    for keys in key_sets:
        for fval in format_values:
            for fmval in fmt_values:
                options: dict[str, Any] = {}
                if "format" in keys:
                    options["format"] = fval
                if "fmt" in keys:
                    options["fmt"] = fmval
                if "other" in keys:
                    options["other"] = 1
                snapshot = dict(options)
                got = _assert_matches_oracle(options)
                assert options == snapshot
                if "format" in keys:
                    assert got is not options
                else:
                    assert got is options


def test_never_raises_for_hostile_input() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    pool: list[Any] = list(_NON_DICT) + [
        {"format": object()},
        {"format": {"nested": [1, 2]}},
        {"fmt": object(), "format": 1},
        {1: "format", "format": "x"},
    ]
    for _ in range(3000):
        value = rng.choice(pool)
        if isinstance(value, dict) and rng.random() < 0.5:
            value = dict(value)
            value[rng.choice(["format", "fmt", "z"])] = rng.choice([1, "s", None])
        _normalize_format_key(value)  # type: ignore[arg-type]