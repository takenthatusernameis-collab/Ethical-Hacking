"""Property tests locking ``smtp._normalize_findings``.

``_normalize_findings(findings)`` is a pure coercion helper backing the SMTP
report formatters: non-list/tuple values (including ``None``, scalars, dicts,
and strings) normalize to an empty list, so both formatters omit the findings
block without raising. Lists and tuples are returned as-is so well-formed
findings still render.
"""

from __future__ import annotations

import random

from ethscan.smtp import _normalize_findings

_PROPERTY_SEED = 20261203


def _oracle(findings: object) -> list[object]:
    if not isinstance(findings, (list, tuple)):
        return []
    return list(findings)


_SPEC_VECTORS: tuple[tuple[object, list[object]], ...] = (
    (None, []),
    (123, []),
    (True, []),
    ("abc", []),
    ({"a": 1}, []),
    (3.14, []),
    ([], []),
    ((), []),
    ([1, 2, 3], [1, 2, 3]),
    (("a", "b"), ["a", "b"]),
    ([None, "x", 5], [None, "x", 5]),
    (["finding1", "finding2"], ["finding1", "finding2"]),
)


def test_normalize_findings_spec_vectors() -> None:
    for findings, expected in _SPEC_VECTORS:
        assert _normalize_findings(findings) == expected


def test_normalize_findings_returns_list_not_tuple() -> None:
    for findings, _ in _SPEC_VECTORS:
        assert isinstance(_normalize_findings(findings), list)


def test_normalize_findings_agrees_with_oracle_on_spec() -> None:
    for findings, _ in _SPEC_VECTORS:
        assert _normalize_findings(findings) == _oracle(findings)


def test_normalize_findings_deterministic() -> None:
    for findings, _ in _SPEC_VECTORS:
        assert _normalize_findings(findings) == _normalize_findings(findings)


def test_normalize_findings_input_non_mutation() -> None:
    src = [1, 2, 3]
    _normalize_findings(src)
    assert src == [1, 2, 3]


def test_normalize_findings_never_raises_hostile_sweep() -> None:
    rng = random.Random(_PROPERTY_SEED)
    hostile = [None, 0, 1, True, False, "", "abc", 3.14, [], (), {}, [1, 2], (3, 4), object()]
    for _ in range(2000):
        v = rng.choice(hostile)
        result = _normalize_findings(v)
        assert result == _oracle(v)


def test_normalize_findings_fuzz_vs_oracle() -> None:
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
            v = [rng.randint(0, 9) for _ in range(rng.randrange(4))]
        elif kind == 4:
            v = tuple(rng.randint(0, 9) for _ in range(rng.randrange(4)))
        else:
            v = rng.choice([{}, 3.14, True])
        assert _normalize_findings(v) == _oracle(v)