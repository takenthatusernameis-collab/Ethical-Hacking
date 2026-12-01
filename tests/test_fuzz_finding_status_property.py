"""Property tests locking the pure ``fuzz._is_finding_status`` helper.

``ethscan.fuzz._is_finding_status`` decides whether an HTTP probe status code
marks a *discovered or protected* path. Its documented contract
(``ethscan/fuzz.py``) is small but has sharp edges:

* a status that is not an integer (``None``, ``str``, ``list``, ``float`` ...)
  is *not* a finding;
* ``404`` (absent), ``429`` (rate limiting) and any ``5xx`` (server failure)
  are *not* findings;
* every other integer *is* a finding -- including ``0``, negatives, ``600``,
  and arbitrarily large values.

The helper is only ever exercised indirectly through ``run_fuzz`` and the
report formatters: no ``test_*`` module names it, and ``fuzz`` has no
``*_property.py`` / ``oracle_verify_*`` counterpart, so a regression in the
excluded set or the integer-type guard would slip past the existing suite.

These tests use an *independent* from-scratch oracle that re-derives the
expected answer directly from the documented contract and never calls
``_is_finding_status``. Thousands of generated inputs are asserted to agree
exactly, and targeted cases pin the boundaries, the non-integer guard, and the
subtle ``bool``-is-an-``int`` quirk (``True`` and ``False`` are both findings).
"""

from __future__ import annotations

import random
from enum import IntEnum

import pytest

from ethscan.fuzz import _is_finding_status

_PROPERTY_SEED = 20261201

# Independent statement of the excluded set, kept local so the oracle never
# reads ethscan's module state. Re-derived from the documented contract:
# 404 = absent, 429 = rate limiting, 500..599 = server failure.
_EXCLUDED_EXACT = frozenset({404, 429})


def _oracle(status_code: object) -> bool:
    """Re-derive ``_is_finding_status`` from the spec (never calls it)."""
    if not isinstance(status_code, int):
        return False
    if status_code in _EXCLUDED_EXACT:
        return False
    if 500 <= status_code <= 599:
        return False
    return True


class _Color(IntEnum):
    RED = 404
    BLUE = 200
    TEAPOT = 418


class _MyInt(int):
    """A plain ``int`` subclass (behaves like ``int`` for comparisons)."""


# Curated spec vectors: (input, expected) straight from the documented contract.
_SPEC_VECTORS: list[tuple[object, bool]] = [
    (200, True),
    (201, True),
    (204, True),
    (301, True),
    (302, True),
    (403, True),
    (404, False),
    (418, True),
    (429, False),
    (499, True),
    (500, False),
    (503, False),
    (599, False),
    (600, True),
    (100, True),
    (0, True),
    (-1, True),
    (-404, True),
    (10**9, True),
    (None, False),
    ("200", False),
    ("404", False),
    ("", False),
    (200.0, False),
    (404.0, False),
    (429.0, False),
    ([], False),
    ([200], False),
    ({}, False),
    ({200: "x"}, False),
    (b"200", False),
    (bytearray(b"200"), False),
    (object(), False),
]


@pytest.mark.parametrize(("status_code", "expected"), _SPEC_VECTORS)
def test_spec_vectors(status_code: object, expected: bool) -> None:
    assert _is_finding_status(status_code) is expected


def test_exhaustive_int_sweep_matches_oracle() -> None:
    for code in range(-100, 1201):
        assert _is_finding_status(code) is _oracle(code)


def test_int_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        # Mix small boundary-ish values with very large / negative magnitudes.
        if rng.random() < 0.5:
            code = rng.randint(-1000, 2000)
        else:
            code = rng.randint(-(10**12), 10**12)
        assert _is_finding_status(code) is _oracle(code)


@pytest.mark.parametrize(
    "value",
    [
        None,
        "200",
        "404",
        " 200 ",
        "",
        200.0,
        404.0,
        429.0,
        500.0,
        float("nan"),
        float("inf"),
        [],
        [200],
        (200,),
        {},
        {200: "x"},
        set(),
        {200},
        b"200",
        bytearray(b"200"),
        object(),
        complex(200, 0),
    ],
)
def test_non_int_values_are_not_findings(value: object) -> None:
    assert _is_finding_status(value) is False
    assert _oracle(value) is False


def test_bool_is_int_subclass_quirk() -> None:
    # ``bool`` subclasses ``int`` in Python, so ``True``/``False`` are integers
    # and therefore findings (they are not 404/429/5xx). This pins the quirk.
    assert isinstance(True, int)
    assert _is_finding_status(True) is True
    assert _is_finding_status(False) is True
    assert _oracle(True) is True
    assert _oracle(False) is True


def test_int_subclasses_match_oracle() -> None:
    for code in (_Color.RED, _Color.BLUE, _Color.TEAPOT, _MyInt(404), _MyInt(200)):
        assert _is_finding_status(code) is _oracle(code)
    assert _is_finding_status(_Color.RED) is False
    assert _is_finding_status(_Color.BLUE) is True


def test_returns_actual_bool_type() -> None:
    for value in _SPEC_VECTORS:
        result = _is_finding_status(value[0])
        assert type(result) is bool


def test_never_raises_hostile_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    pool: list[object] = [
        None,
        True,
        False,
        0,
        404,
        429,
        500,
        200,
        -1,
        10**9,
        "404",
        "",
        200.0,
        float("nan"),
        [],
        [1, 2],
        {},
        {"a": 1},
        b"x",
        bytearray(b"y"),
        object(),
        _Color.RED,
        _MyInt(7),
    ]
    for _ in range(3000):
        value = rng.choice(pool) if rng.random() < 0.7 else rng.randint(-(10**9), 10**9)
        result = _is_finding_status(value)
        assert type(result) is bool
        assert result is _oracle(value)


def test_findings_count_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    codes: list[object] = [rng.randint(-50, 1000) for _ in range(500)]
    codes += [None, "200", 200.0, True, False]
    got = sum(1 for c in codes if _is_finding_status(c))
    expected = sum(1 for c in codes if _oracle(c))
    assert got == expected