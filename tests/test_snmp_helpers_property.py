"""Property tests locking ``snmp._normalize_communities`` and ``snmp._escape_markdown``.

``_normalize_communities(communities)`` is a pure coercion helper backing the SNMP
report formatters: non-list/tuple input (including ``None``, scalars, dicts, strings)
becomes an empty list. List/tuple elements that are not dicts are dropped.

``_escape_markdown(value)`` escapes pipe characters for Markdown tables/lists by
replacing ``|`` with ``\\|``.

Both helpers are only exercised indirectly through the formatters.
"""

from __future__ import annotations

import random

from ethscan.snmp import _normalize_communities, _escape_markdown

_PROPERTY_SEED = 20261203


# ---------------------------------------------------------------------------
# _normalize_communities
# ---------------------------------------------------------------------------

def _oracle_normalize(communities: object) -> list[dict[str, object]]:
    if not isinstance(communities, (list, tuple)):
        return []
    return [item for item in communities if isinstance(item, dict)]


_NORMALIZE_VECTORS: tuple[tuple[object, list[dict[str, object]]], ...] = (
    (None, []),
    (123, []),
    (True, []),
    ("public", []),
    ({"a": 1}, []),
    (3.14, []),
    ([], []),
    ((), []),
    ([{"community": "public"}], [{"community": "public"}]),
    ([{"community": "public"}, "not-a-dict", 123, None], [{"community": "public"}]),
    (({"community": "x"}, {"valid": True}), [{"community": "x"}, {"valid": True}]),
    ([{"community": "a"}, {"valid": False, "version": "2c"}], [{"community": "a"}, {"valid": False, "version": "2c"}]),
)


def test_normalize_communities_spec_vectors() -> None:
    for communities, expected in _NORMALIZE_VECTORS:
        assert _normalize_communities(communities) == expected


def test_normalize_communities_returns_list_not_tuple() -> None:
    for communities, _ in _NORMALIZE_VECTORS:
        assert isinstance(_normalize_communities(communities), list)


def test_normalize_communities_agrees_with_oracle_on_spec() -> None:
    for communities, _ in _NORMALIZE_VECTORS:
        assert _normalize_communities(communities) == _oracle_normalize(communities)


def test_normalize_communities_deterministic() -> None:
    for communities, _ in _NORMALIZE_VECTORS:
        assert _normalize_communities(communities) == _normalize_communities(communities)


def test_normalize_communities_input_non_mutation() -> None:
    src = [{"community": "a"}, "not-dict", 123]
    _normalize_communities(src)
    assert src == [{"community": "a"}, "not-dict", 123]


def test_normalize_communities_never_raises_hostile_sweep() -> None:
    rng = random.Random(_PROPERTY_SEED)
    hostile = [
        None, 0, 1, True, False, "", "abc", 3.14, [], (), {}, [1, 2], (3, 4),
        object(), [None, "x", 5], [{"community": "public"}, 123, True]
    ]
    for _ in range(2000):
        v = rng.choice(hostile)
        result = _normalize_communities(v)
        assert result == _oracle_normalize(v)


def test_normalize_communities_fuzz_vs_oracle() -> None:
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
            v = [rng.choice([None, 0, "x", {"community": "u"}, 3.14, b"bytes"]) for _ in range(rng.randrange(4))]
        elif kind == 4:
            v = tuple(rng.choice([None, 0, "x", {"community": "u"}, 3.14, b"bytes"]) for _ in range(rng.randrange(4)))
        else:
            v = rng.choice([{}, 3.14, True])
        assert _normalize_communities(v) == _oracle_normalize(v)


# ---------------------------------------------------------------------------
# _escape_markdown
# ---------------------------------------------------------------------------

def _oracle_escape(value: object) -> str:
    return str(value).replace("|", "\\|")


_ESCAPE_VECTORS: tuple[tuple[object, str], ...] = (
    (None, "None"),
    (123, "123"),
    (True, "True"),
    ("abc", "abc"),
    ({"a": 1}, "{'a': 1}"),
    (3.14, "3.14"),
    ("", ""),
    ("no-pipes", "no-pipes"),
    ("a|b|c", "a\\|b\\|c"),
    ("|leading", "\\|leading"),
    ("trailing|", "trailing\\|"),
    ("||", "\\|\\|"),
    ("a|b|c|d|e", "a\\|b\\|c\\|d\\|e"),
    ("|||", "\\|\\|\\|"),
)


def test_escape_markdown_spec_vectors() -> None:
    for value, expected in _ESCAPE_VECTORS:
        assert _escape_markdown(value) == expected


def test_escape_markdown_agrees_with_oracle_on_spec() -> None:
    for value, _ in _ESCAPE_VECTORS:
        assert _escape_markdown(value) == _oracle_escape(value)


def test_escape_markdown_deterministic() -> None:
    for value, _ in _ESCAPE_VECTORS:
        assert _escape_markdown(value) == _escape_markdown(value)


def test_escape_markdown_never_raises_hostile_sweep() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    hostile = [None, 0, 1, True, False, "", "abc", 3.14, [], (), {}, [1, 2], (3, 4), object()]
    for _ in range(2000):
        v = rng.choice(hostile)
        result = _escape_markdown(v)
        assert result == _oracle_escape(v)


def test_escape_markdown_fuzz_vs_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    alphabet = "abc|\\|123"
    for _ in range(2000):
        length = rng.randint(0, 20)
        v = "".join(rng.choice(alphabet) for _ in range(length))
        assert _escape_markdown(v) == _oracle_escape(v)