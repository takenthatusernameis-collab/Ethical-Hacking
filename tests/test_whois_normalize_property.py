"""Property tests locking the ``whois._normalize_parsed`` / ``_normalize_str_list`` / ``_normalize_hops`` hostile-input coercers.

These three helpers coerce hostile formatter inputs into well-typed shapes so the
markdown/CSV formatters (``format_whois_report_markdown`` /
``format_whois_report_csv``) never raise on ``join``, ``.get``, or iteration.

- ``_normalize_parsed``: non-dict -> ``{}``; dict -> itself (identity).
- ``_normalize_str_list``: non-list/tuple -> ``[]``; list/tuple -> ``[str(x) ...]``.
- ``_normalize_hops``: non-list/tuple -> ``[]``; list/tuple -> ``[item for item in hops if isinstance(item, dict)]``.

The existing ``test_whois*`` tests exercise the parsers and the formatter hostile
sweeps drive the formatters end-to-end, but a regression that let a hostile
shape through (raising ``TypeError`` on ``join`` or iteration) would still pass
them. These tests use an *independent* from-scratch oracle (never calling the
production helpers) plus a seeded hostile-shape fuzz and a never-raise sweep
over arbitrary objects.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.whois import (
    _normalize_hops,
    _normalize_parsed,
    _normalize_str_list,
)

_PROPERTY_SEED = 20261203


# ---------------------------------------------------------------------------
# Independent oracles (never call production helpers)
# ---------------------------------------------------------------------------

def _oracle_normalize_parsed(value: Any) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return value


def _oracle_normalize_str_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value]


def _oracle_normalize_hops(value: Any) -> list[dict[str, object]]:
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, dict)]


# ---------------------------------------------------------------------------
# Spec vectors
# ---------------------------------------------------------------------------

_NORMALIZE_PARSED_SPEC: list[tuple[Any, dict[str, object]]] = [
    (None, {}),
    ("string", {}),
    (123, {}),
    (3.5, {}),
    (float("nan"), {}),
    (float("inf"), {}),
    (True, {}),
    (False, {}),
    ([], {}),
    ((), {}),
    ({"a": 1}, {"a": 1}),
    ({"registrar": "Example", "nameservers": ["ns1"]}, {"registrar": "Example", "nameservers": ["ns1"]}),
    (object(), {}),
    (set(), {}),
    (frozenset(), {}),
]


_NORMALIZE_STR_LIST_SPEC: list[tuple[Any, list[str]]] = [
    (None, []),
    ("example.com", []),
    (123, []),
    (3.5, []),
    (float("nan"), []),
    (float("inf"), []),
    (True, []),
    (False, []),
    ({"a": 1}, []),
    ({"x", "y"}, []),
    (object(), []),
    (range(3), []),
    ([], []),
    ((), []),
    (["ns1.example.com", "ns2.example.com"], ["ns1.example.com", "ns2.example.com"]),
    (("ns1", 53, None), ["ns1", "53", "None"]),
    ([1, 2, 3], ["1", "2", "3"]),
    ([None, True, 3.5, b"x"], ["None", "True", "3.5", "b'x'"]),
    (["a", ["nested"], {"k": "v"}], ["a", "['nested']", "{'k': 'v'}"]),
]


_NORMALIZE_HOPS_SPEC: list[tuple[Any, list[dict[str, object]]]] = [
    (None, []),
    ("string", []),
    (123, []),
    (3.5, []),
    (float("nan"), []),
    (float("inf"), []),
    (True, []),
    (False, []),
    ({"a": 1}, []),
    ({"x", "y"}, []),
    (object(), []),
    (range(3), []),
    ([], []),
    ((), []),
    ([{"depth": 1, "server": "whois.example.com"}], [{"depth": 1, "server": "whois.example.com"}]),
    ([{"depth": 1}, "not a dict", {"depth": 2}], [{"depth": 1}, {"depth": 2}]),
    (["not", "dicts", 123, None], []),
    ([{"a": 1}, ("not", "dict"), {"b": 2}], [{"a": 1}, {"b": 2}]),
]


# ---------------------------------------------------------------------------
# Spec vector tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("value", "expected"), _NORMALIZE_PARSED_SPEC)
def test_normalize_parsed_spec(value: Any, expected: dict[str, object]) -> None:
    assert _normalize_parsed(value) == expected
    assert _normalize_parsed(value) == _oracle_normalize_parsed(value)


@pytest.mark.parametrize(("value", "expected"), _NORMALIZE_STR_LIST_SPEC)
def test_normalize_str_list_spec(value: Any, expected: list[str]) -> None:
    assert _normalize_str_list(value) == expected
    assert _normalize_str_list(value) == _oracle_normalize_str_list(value)


@pytest.mark.parametrize(("value", "expected"), _NORMALIZE_HOPS_SPEC)
def test_normalize_hops_spec(value: Any, expected: list[dict[str, object]]) -> None:
    assert _normalize_hops(value) == expected
    assert _normalize_hops(value) == _oracle_normalize_hops(value)


# ---------------------------------------------------------------------------
# Type guarantees
# ---------------------------------------------------------------------------

def test_normalize_parsed_returns_plain_dict() -> None:
    test_values: tuple[object, ...] = (
        None,
        "x",
        1,
        1.0,
        b"x",
        {"a": 1},
        [],
        (),
    )
    for value in test_values:
        result: dict[str, object] = _normalize_parsed(value)
        assert type(result) is dict
        assert result == _oracle_normalize_parsed(value)


def test_normalize_str_list_returns_plain_list() -> None:
    test_values: tuple[object, ...] = (
        None,
        "x",
        1,
        1.0,
        b"x",
        {"a": 1},
        ["a", 1],
        ("b", 2),
    )
    for value in test_values:
        result: list[str] = _normalize_str_list(value)
        assert type(result) is list
        assert result == _oracle_normalize_str_list(value)


def test_normalize_hops_returns_plain_list() -> None:
    test_values: tuple[object, ...] = (
        None,
        "x",
        1,
        1.0,
        b"x",
        {"a": 1},
        [{"a": 1}],
        ({"b": 2},),
    )
    for value in test_values:
        result: list[dict[str, object]] = _normalize_hops(value)
        assert type(result) is list
        assert result == _oracle_normalize_hops(value)


# ---------------------------------------------------------------------------
# Identity / element preservation
# ---------------------------------------------------------------------------

def test_normalize_parsed_identity() -> None:
    value = {"registrar": "Example", "nameservers": ["ns1", "ns2"]}
    result = _normalize_parsed(value)
    assert result is value
    assert result == _oracle_normalize_parsed(value)


def test_normalize_str_list_preserves_elements_as_is() -> None:
    value = ["ns1", 53, None, True, 3.5, b"x", ["nested"], {"k": "v"}]
    result = _normalize_str_list(value)
    assert result is not value
    assert result == [str(item) for item in value]
    assert all(item is value[i] for i, item in enumerate(value))


def test_normalize_hops_preserves_dict_elements() -> None:
    value = [{"depth": 1}, "not", {"depth": 2}, 123, None, {"depth": 3}]
    result = _normalize_hops(value)
    assert result == [value[0], value[2], value[5]]
    assert result is not value
    assert all(isinstance(item, dict) for item in result)


# ---------------------------------------------------------------------------
# List/tuple subclass acceptance
# ---------------------------------------------------------------------------

def test_normalize_str_list_accepts_list_subclass() -> None:
    class MyList(list):  # type: ignore[type-arg]
        pass

    value = MyList(["a", "b"])
    assert _normalize_str_list(value) == ["a", "b"]
    assert type(_normalize_str_list(value)) is list


def test_normalize_str_list_accepts_tuple_subclass() -> None:
    class MyTuple(tuple):  # type: ignore[type-arg]
        pass

    value = MyTuple(("a", "b"))
    assert _normalize_str_list(value) == ["a", "b"]
    assert type(_normalize_str_list(value)) is list


def test_normalize_hops_accepts_list_subclass() -> None:
    class MyList(list):  # type: ignore[type-arg]
        pass

    value = MyList([{"a": 1}])
    assert _normalize_hops(value) == [{"a": 1}]
    assert type(_normalize_hops(value)) is list


def test_normalize_hops_accepts_tuple_subclass() -> None:
    class MyTuple(tuple):  # type: ignore[type-arg]
        pass

    value = MyTuple(({"a": 1},))
    assert _normalize_hops(value) == [{"a": 1}]
    assert type(_normalize_hops(value)) is list


# ---------------------------------------------------------------------------
# Idempotence
# ---------------------------------------------------------------------------

def test_normalize_parsed_idempotent() -> None:
    test_values: tuple[object, ...] = (
        None,
        "x",
        {"a": 1},
        {"registrar": "Example"},
        [],
        (),
        3.5,
        {"a": 1},
    )
    for value in test_values:
        result: dict[str, object] = _normalize_parsed(value)
        assert _normalize_parsed(result) == result
        assert type(_normalize_parsed(result)) is dict


def test_normalize_str_list_idempotent() -> None:
    test_values: tuple[object, ...] = (
        None,
        "x",
        ["a", 1, None],
        ("b", 2),
        3.5,
        {"a": 1},
    )
    for value in test_values:
        result: list[str] = _normalize_str_list(value)
        assert _normalize_str_list(result) == result
        assert type(_normalize_str_list(result)) is list


def test_normalize_hops_idempotent() -> None:
    test_values: tuple[object, ...] = (
        None,
        "x",
        [{"a": 1}],
        ({"b": 2},),
        ["not", "dicts"],
        3.5,
        {"a": 1},
    )
    for value in test_values:
        result: list[dict[str, object]] = _normalize_hops(value)
        assert _normalize_hops(result) == result
        assert type(_normalize_hops(result)) is list


# ---------------------------------------------------------------------------
# Input non-mutation
# ---------------------------------------------------------------------------

def test_normalize_parsed_input_not_mutated() -> None:
    value = {"a": 1}
    before = dict(value)
    _normalize_parsed(value)
    assert value == before


def test_normalize_str_list_input_not_mutated() -> None:
    value = ["ns1", "ns2", 53]
    before = list(value)
    _normalize_str_list(value)
    assert value == before


def test_normalize_hops_input_not_mutated() -> None:
    value = [{"depth": 1}, "not", {"depth": 2}]
    before = list(value)
    _normalize_hops(value)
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


def test_normalize_parsed_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    pool = _HOSTILE_SHAPES + [
        {str(rng.randint(0, 10)): rng.randint(0, 10) for _ in range(rng.randint(0, 3))},
        [rng.randint(-5, 5) for _ in range(rng.randint(0, 4))],
        tuple(rng.randint(0, 255) for _ in range(rng.randint(0, 4))),
        rng.randint(-(2**40), 2**40),
    ]
    for _ in range(4000):
        value = rng.choice(pool)
        assert _normalize_parsed(value) == _oracle_normalize_parsed(value)


def test_normalize_str_list_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    pool = _HOSTILE_SHAPES + [
        [rng.randint(-5, 5) for _ in range(rng.randint(0, 4))],
        tuple(rng.randint(0, 255) for _ in range(rng.randint(0, 4))),
        rng.randint(-(2**40), 2**40),
    ]
    for _ in range(4000):
        value = rng.choice(pool)
        assert _normalize_str_list(value) == _oracle_normalize_str_list(value)


def test_normalize_hops_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    pool = _HOSTILE_SHAPES + [
        [rng.randint(-5, 5) for _ in range(rng.randint(0, 4))],
        tuple(rng.randint(0, 255) for _ in range(rng.randint(0, 4))),
        [{"depth": i} for i in range(rng.randint(0, 3))],
        [{"depth": 1}, "noise", {"server": "x"}] * rng.randint(0, 2),
        rng.randint(-(2**40), 2**40),
    ]
    for _ in range(4000):
        value = rng.choice(pool)
        assert _normalize_hops(value) == _oracle_normalize_hops(value)


# ---------------------------------------------------------------------------
# Never-raise sweeps: formatter ops must not raise on arbitrary objects
# ---------------------------------------------------------------------------

def test_normalize_parsed_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 10)
    for _ in range(3000):
        value = rng.choice(_HOSTILE_SHAPES)
        result = _normalize_parsed(value)
        assert type(result) is dict
        # Exact ops the formatters perform:
        result.get("registrar")
        result.get("nameservers")
        result.get("status_codes")
        str(result)


def test_normalize_str_list_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 11)
    for _ in range(3000):
        value = rng.choice(_HOSTILE_SHAPES)
        result = _normalize_str_list(value)
        assert type(result) is list
        # Exact ops the formatters perform:
        ", ".join(result)
        len(result)
        str(result)
        list(result)


def test_normalize_hops_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 12)
    for _ in range(3000):
        value = rng.choice(_HOSTILE_SHAPES)
        result = _normalize_hops(value)
        assert type(result) is list
        # Exact ops the formatters perform:
        for hop in result:
            hop.get("depth")
            hop.get("server")
            hop.get("parsed")
            hop.get("referral_server")
            hop.get("error")
        len(result)
        str(result)
        list(result)