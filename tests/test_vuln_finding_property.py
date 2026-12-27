"""Property tests locking ``vuln._finding``.

``_finding(entry, **extra)`` (vuln.py:618) builds a finding dictionary from a
database entry: it copies the five required keys (``id``, ``kind``, ``title``,
``severity``, ``description``) straight out of ``entry`` (raising ``KeyError``
when one is absent) and then merges ``extra`` on top, so ``extra`` can both add
keys and override the copied ones. ``run_vuln`` feeds every finding into the
report formatters, so a regression here (silent defaulting, entry mutation,
extra ignored) would corrupt every vulnerability report while still passing the
``run_vuln`` tests that only reach it indirectly with fixed entries.

The existing ``test_vuln*`` tests only cover ``_finding`` indirectly through
``run_vuln``, so it has zero direct test references. These tests use an
independent from-scratch oracle (none of them call the production helper) plus a
seeded fuzz versus the oracle and a never-raise sweep over valid entries.
"""

from __future__ import annotations

import copy
import random

import pytest

from ethscan.vuln import _finding

_PROPERTY_SEED = 20261203

_REQUIRED: tuple[str, ...] = ("id", "kind", "title", "severity", "description")


# ---------------------------------------------------------------------------
# Independent from-scratch oracle (never calls the production helper)
# ---------------------------------------------------------------------------


def _oracle_finding(entry: dict[str, object], **extra: object) -> dict[str, object]:
    finding: dict[str, object] = {key: entry[key] for key in _REQUIRED}
    finding.update(extra)
    return finding


def _valid_entry(**overrides: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "id": "CVE-2026-0001",
        "kind": "vuln",
        "title": "Example finding",
        "severity": "high",
        "description": "A thing.",
    }
    entry.update(overrides)
    return entry


# ---------------------------------------------------------------------------
# Spec vectors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry,extra,expected",
    [
        (
            _valid_entry(),
            {},
            {"id": "CVE-2026-0001", "kind": "vuln", "title": "Example finding",
             "severity": "high", "description": "A thing."},
        ),
        (
            _valid_entry(id=7, severity="critical"),
            {"port": 443, "product": "nginx"},
            {"id": 7, "kind": "vuln", "title": "Example finding",
             "severity": "critical", "description": "A thing.", "port": 443,
             "product": "nginx"},
        ),
        # extra overrides copied keys
        (
            _valid_entry(),
            {"id": "overridden", "severity": "low"},
            {"id": "overridden", "kind": "vuln", "title": "Example finding",
             "severity": "low", "description": "A thing."},
        ),
        # heterogeneous value types pass through verbatim
        (
            _valid_entry(id=None, severity=0, title=[1, 2], description={"a": 1},
                         kind=True),
            {"count": 3, "tags": None},
            {"id": None, "kind": True, "title": [1, 2], "severity": 0,
             "description": {"a": 1}, "count": 3, "tags": None},
        ),
    ],
)
def test_finding_spec_vectors(entry: dict[str, object], extra: dict[str, object], expected: dict[str, object]) -> None:
    assert _finding(entry, **extra) == expected


def test_finding_missing_required_key_raises() -> None:
    for key in _REQUIRED:
        entry = _valid_entry()
        del entry[key]
        with pytest.raises(KeyError, match=key):
            _finding(entry)


def test_finding_returns_dict() -> None:
    result = _finding(_valid_entry())
    assert isinstance(result, dict)


def test_finding_does_not_mutate_entry() -> None:
    entry = _valid_entry(extra_kept="nope")
    before = copy.deepcopy(entry)
    _finding(entry, port=443)
    assert entry == before


def test_finding_result_is_new_dict() -> None:
    entry = _valid_entry()
    result = _finding(entry)
    assert result is not entry
    result["id"] = "mutated"
    assert entry["id"] == "CVE-2026-0001"


def test_finding_deterministic() -> None:
    entry = _valid_entry()
    extra = {"port": 443, "banner": "x"}
    assert _finding(entry, **extra) == _finding(entry, **extra)


# ---------------------------------------------------------------------------
# Seeded fuzz versus the independent oracle
# ---------------------------------------------------------------------------


_VALUE_POOL: list[object] = [
    "", "a", "unicode \u00e9\u4e2d\u6587", 0, 1, -7, 2**63 - 1, 3.14, None,
    True, False, ["x", "y"], {"k": "v"}, ("tuple",), b"bytes",
]


def _random_value(rng: random.Random) -> object:
    return rng.choice(_VALUE_POOL)


def test_finding_fuzz_vs_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        entry: dict[str, object] = {key: _random_value(rng) for key in _REQUIRED}
        extra: dict[str, object] = {}
        for _ in range(rng.randint(0, 6)):
            extra[rng.choice(("id", "kind", "title", "severity", "description",
                              "port", "product", "version", "note"))] = _random_value(rng)
        assert _finding(entry, **extra) == _oracle_finding(entry, **extra)


# ---------------------------------------------------------------------------
# Never-raise hostile sweep over valid entries
# ---------------------------------------------------------------------------


def test_finding_never_raises_on_valid_entries() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(3000):
        entry = {key: _random_value(rng) for key in _REQUIRED}
        extra = {f"k{i}": _random_value(rng) for i in range(rng.randint(0, 4))}
        # A valid entry must never raise, whatever the values.
        result = _finding(entry, **extra)
        assert isinstance(result, dict)
        for key in _REQUIRED:
            expected = extra[key] if key in extra else entry[key]
            assert result[key] == expected
