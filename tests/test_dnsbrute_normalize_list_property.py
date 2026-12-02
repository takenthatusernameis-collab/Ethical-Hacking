"""Property tests locking the ``dnsbrute._normalize_list`` hostile-input coercer.

``_normalize_list`` coerces a hostile value into a list: non-list/tuple input
becomes ``[]`` while list/tuple input is preserved element-by-element. It backs
the markdown/CSV formatters (``format_dnsbrute_report_markdown`` /
``format_dnsbrute_report_csv``), which iterate the result and ``str()`` each
element; a hostile ``nameservers``/``axfr``/``resolved``/``records`` field that
is a scalar, dict, or ``None`` must never make a formatter raise.

The existing ``test_dnsbrute*`` tests only exercise the parsers/AXFR runners,
and the formatter hostile sweeps only drive the formatters end-to-end, so a
regression that let a hostile shape through (raising ``TypeError`` on ``join``)
would still pass them. These tests use an *independent* from-scratch oracle
(never calling ``_normalize_list``) plus a seeded hostile-shape fuzz and a
never-raise sweep over arbitrary objects.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.dnsbrute import _normalize_list

_PROPERTY_SEED = 20261202


def _oracle_normalize_list(value: Any) -> list[Any]:
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


# ---------------------------------------------------------------------------
# Spec vectors
# ---------------------------------------------------------------------------

_NORMALIZE_LIST_SPEC_VECTORS: list[tuple[Any, list[Any]]] = [
    (None, []),
    ("example.com", []),
    ("ssh.example.com:22", []),
    (b"nameservers", []),
    (123, []),
    (-1, []),
    (3.5, []),
    (float("nan"), []),
    (float("inf"), []),
    (True, []),
    (False, []),
    ({"a": 1}, []),
    ({"a", "b"}, []),
    (object(), []),
    (range(3), []),
    ([], []),
    ((), []),
    (["ns1.example.com", "ns2.example.com"], ["ns1.example.com", "ns2.example.com"]),
    (("ns1.example.com", 53, None), ["ns1.example.com", 53, None]),
    ([1, 2, 3], [1, 2, 3]),
    ([None, True, 3.5, b"x"], [None, True, 3.5, b"x"]),
    (["a", ["nested"], {"k": "v"}], ["a", ["nested"], {"k": "v"}]),
]


@pytest.mark.parametrize(("value", "expected"), _NORMALIZE_LIST_SPEC_VECTORS)
def test_normalize_list_spec(value: Any, expected: list[Any]) -> None:
    assert _normalize_list(value) == expected
    assert _normalize_list(value) == _oracle_normalize_list(value)


def test_normalize_list_returns_plain_list() -> None:
    for value in (
        None,
        "x",
        1,
        1.0,
        b"x",
        {"a": 1},
        ["a", 1],
        ("b", 2),
    ):
        result = _normalize_list(value)
        assert type(result) is list
        assert result == _oracle_normalize_list(value)


def test_normalize_list_preserves_elements_as_is() -> None:
    value = ["ns1", 53, None, True, 3.5, b"x", ["nested"], {"k": "v"}]
    result = _normalize_list(value)
    assert result is not value
    assert result == list(value)
    assert all(item is value[i] for i, item in enumerate(result))


def test_normalize_list_accepts_list_subclass() -> None:
    class MyList(list):  # type: ignore[type-arg]
        pass

    value = MyList(["a", "b"])
    assert _normalize_list(value) == ["a", "b"]
    assert type(_normalize_list(value)) is list


def test_normalize_list_idempotent() -> None:
    for value in (
        None,
        "x",
        ["a", 1, None],
        ("b", 2),
        3.5,
        {"a": 1},
    ):
        once = _normalize_list(value)
        assert _normalize_list(once) == once
        assert type(_normalize_list(once)) is list


def test_normalize_list_input_not_mutated() -> None:
    value = ["ns1", "ns2", 53]
    before = list(value)
    _normalize_list(value)
    assert value == before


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
    "ns1.example.com",
    "ssh.example.com:22",
    b"\x00\x01",
    b"nameservers",
    (),
    (1, "a"),
    [],
    ["a", 1, None],
    {},
    {"a": 1},
    set(),
    {"x"},
    frozenset(),
    object(),
]


def test_normalize_list_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    pool = _HOSTILE_SHAPES + [
        [rng.randint(-5, 5) for _ in range(rng.randint(0, 4))],
        tuple(rng.randint(0, 255) for _ in range(rng.randint(0, 4))),
        rng.randint(-(2**40), 2**40),
    ]
    for _ in range(4000):
        value = rng.choice(pool)
        assert _normalize_list(value) == _oracle_normalize_list(value)


def test_normalize_list_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        value = rng.choice(_HOSTILE_SHAPES)
        result = _normalize_list(value)
        assert type(result) is list
        # The exact operations the formatters perform must not raise.
        ", ".join(str(x) for x in result)
        len(result)
        str(result)
        list(result)
