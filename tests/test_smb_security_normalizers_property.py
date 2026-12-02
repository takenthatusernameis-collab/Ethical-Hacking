"""Property tests locking the ``smb`` hostile-input security normalizers.

``_normalize_security_flags`` coerces a hostile ``security_flags`` value into a
list of strings and ``_normalize_security_mode`` coerces a hostile
``security_mode`` value into an ``int``. Both back the markdown/CSV formatters
(``format_smb_report_markdown`` / ``format_smb_report_csv``), which format the
mode with ``0x..`` and ``join`` the flags; a hand-crafted result dict carrying a
non-list ``security_flags`` or a non-int ``security_mode`` must never make a
formatter raise.

The existing ``test_smb*`` tests only exercise the wire parsers, not these
coercers, so a regression that let a hostile shape through (raising
``TypeError`` on ``join``/``:02x``) would still pass them. These tests use an
*independent* from-scratch oracle (neither call the production helpers) plus a
seeded hostile-shape fuzz and a never-raise sweep over arbitrary objects.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from ethscan.smb import _normalize_security_flags, _normalize_security_mode

_PROPERTY_SEED = 20261202


def _oracle_flags(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return []


def _oracle_mode(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    return 0


# ---------------------------------------------------------------------------
# Spec vectors: security_flags
# ---------------------------------------------------------------------------

_FLAG_SPEC_VECTORS: list[tuple[Any, list[str]]] = [
    (None, []),
    ("SSH-2.0-OpenSSH", []),
    (b"flags", []),
    (123, []),
    (3.5, []),
    ({"a": 1}, []),
    ({"a", "b"}, []),
    ([], []),
    ((), []),
    (["signing-enabled"], ["signing-enabled"]),
    (("signing-enabled", "smb2"), ["signing-enabled", "smb2"]),
    ([1, 2, 3], ["1", "2", "3"]),
    ([None, True, 3.5], ["None", "True", "3.5"]),
    (["a", ["nested"], {"k": "v"}], ["a", "['nested']", "{'k': 'v'}"]),
]


@pytest.mark.parametrize(("value", "expected"), _FLAG_SPEC_VECTORS)
def test_normalize_security_flags_spec(value: Any, expected: list[str]) -> None:
    assert _normalize_security_flags(value) == expected
    assert _normalize_security_flags(value) == _oracle_flags(value)


def test_normalize_security_flags_returns_list_of_str() -> None:
    for value in (None, "x", 1, 1.0, b"x", {"a": 1}, ["a", 1], ("b", 2)):
        result = _normalize_security_flags(value)
        assert type(result) is list
        assert all(type(item) is str for item in result)


def test_normalize_security_flags_accepts_list_subclass() -> None:
    class MyList(list):  # type: ignore[type-arg]
        pass

    value = MyList(["a", "b"])
    assert _normalize_security_flags(value) == ["a", "b"]


def test_normalize_security_flags_idempotent() -> None:
    for value in (None, "x", ["a", 1, None], ("b", 2), 3.5):
        once = _normalize_security_flags(value)
        assert _normalize_security_flags(once) == once


# ---------------------------------------------------------------------------
# Spec vectors: security_mode
# ---------------------------------------------------------------------------

_MODE_SPEC_VECTORS: list[tuple[Any, int]] = [
    (None, 0),
    ("0x0f", 0),
    (b"\x0f", 0),
    (3.5, 0),
    (float("nan"), 0),
    ({"a": 1}, 0),
    ([1], 0),
    (True, 1),
    (False, 0),
    (0, 0),
    (1, 1),
    (255, 255),
    (-1, -1),
    (2**40, 2**40),
]


@pytest.mark.parametrize(("value", "expected"), _MODE_SPEC_VECTORS)
def test_normalize_security_mode_spec(value: Any, expected: int) -> None:
    assert _normalize_security_mode(value) == expected
    assert _normalize_security_mode(value) == _oracle_mode(value)


def test_normalize_security_mode_returns_plain_int() -> None:
    for value in (None, "x", 1.0, True, False, 0, 255, -1, b"x"):
        result = _normalize_security_mode(value)
        assert type(result) is int


def test_normalize_security_mode_bool_is_coerced_to_int() -> None:
    result = _normalize_security_mode(True)
    assert result == 1
    assert type(result) is int


def test_normalize_security_mode_idempotent() -> None:
    for value in (None, "x", 255, True, False, -1, 3.5):
        once = _normalize_security_mode(value)
        assert _normalize_security_mode(once) == once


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
    "0x0f",
    "signing",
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
]


def test_normalizers_fuzz_against_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    pool = _HOSTILE_SHAPES + [
        [rng.randint(-5, 5) for _ in range(rng.randint(0, 4))],
        tuple(rng.randint(0, 255) for _ in range(rng.randint(0, 4))),
        rng.randint(-(2**40), 2**40),
    ]
    for _ in range(4000):
        value = rng.choice(pool)
        assert _normalize_security_flags(value) == _oracle_flags(value)
        assert _normalize_security_mode(value) == _oracle_mode(value)


def test_normalizers_never_raise_on_arbitrary_objects() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        value = rng.choice(_HOSTILE_SHAPES)
        flags = _normalize_security_flags(value)
        mode = _normalize_security_mode(value)
        assert type(flags) is list
        assert all(type(item) is str for item in flags)
        assert type(mode) is int
        # The exact operations the formatters perform must not raise.
        "|".join(flags)
        f"0x{mode:02x}"
        f"0x{mode:04x}"