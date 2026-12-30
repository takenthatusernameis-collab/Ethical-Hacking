"""Property tests locking ``smtp._normalize_users``.

``_normalize_users(users)`` is a pure coercion helper backing the SMTP
report formatters: non-list/tuple values normalize to an empty list so the
formatters can always iterate without raising ``TypeError``; list/tuple
elements that are not dicts are dropped so the formatters never call ``.get``
on a non-dict (which would raise ``AttributeError``).
"""

from __future__ import annotations

import random

from ethscan.smtp import _normalize_users

_PROPERTY_SEED = 20261203


def _oracle(users: object) -> list[dict[str, object]]:
    if not isinstance(users, (list, tuple)):
        return []
    return [u for u in users if isinstance(u, dict)]


_SPEC_VECTORS: tuple[tuple[object, list[dict[str, object]]], ...] = (
    (None, []),
    (123, []),
    (True, []),
    ("abc", []),
    ({"a": 1}, []),
    (3.14, []),
    ([], []),
    ((), []),
    ([{"user": "a"}], [{"user": "a"}]),
    ([{"user": "a"}, "not-a-dict", 123, None], [{"user": "a"}]),
    (({"user": "x"}, {"found": True}), [{"user": "x"}, {"found": True}]),
    ([{"user": "a"}, {"found": False, "code": 550}], [{"user": "a"}, {"found": False, "code": 550}]),
)


def test_normalize_users_spec_vectors() -> None:
    for users, expected in _SPEC_VECTORS:
        assert _normalize_users(users) == expected


def test_normalize_users_returns_list_not_tuple() -> None:
    for users, _ in _SPEC_VECTORS:
        assert isinstance(_normalize_users(users), list)


def test_normalize_users_agrees_with_oracle_on_spec() -> None:
    for users, _ in _SPEC_VECTORS:
        assert _normalize_users(users) == _oracle(users)


def test_normalize_users_deterministic() -> None:
    for users, _ in _SPEC_VECTORS:
        assert _normalize_users(users) == _normalize_users(users)


def test_normalize_users_input_non_mutation() -> None:
    src = [{"user": "a"}, "not-dict", 123]
    _normalize_users(src)
    assert src == [{"user": "a"}, "not-dict", 123]


def test_normalize_users_never_raises_hostile_sweep() -> None:
    rng = random.Random(_PROPERTY_SEED)
    hostile = [
        None, 0, 1, True, False, "", "abc", 3.14, [], (), {}, [1, 2], (3, 4),
        object(), [None, "x", 5], [{"a": 1}, "b", 3.14]
    ]
    for _ in range(2000):
        v = rng.choice(hostile)
        result = _normalize_users(v)
        assert result == _oracle(v)


def test_normalize_users_fuzz_vs_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        kind = rng.randrange(6)
        v: object
        if kind == 0:
            v = None
        elif kind == 1:
            v = rng.randint(-5, 5)
        elif kind == 2:
            v = rng.choice(["", "x", "hello"])
        elif kind == 3:
            v = [rng.choice([None, 0, "x", {"user": "u"}, 3.14]) for _ in range(rng.randrange(4))]
        elif kind == 4:
            v = tuple(rng.choice([None, 0, "x", {"user": "u"}, 3.14]) for _ in range(rng.randrange(4)))
        else:
            v = rng.choice([{}, 3.14, True])
        assert _normalize_users(v) == _oracle(v)