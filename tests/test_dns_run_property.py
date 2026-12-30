"""Property tests locking ``ethscan.dns.run_dns``'s ``workers`` clamping.

``run_dns`` clamps ``workers`` to ``[1, MAX_WORKERS]`` before handing it
to ``ThreadPoolExecutor``. The previous code ran ``max(1, min(MAX_WORKERS,
workers))`` on the raw caller value, so a non-int ``workers`` (``None``,
a str, an object) raised ``TypeError`` *before any network call* -- a crash in
a pure library function. The fix coerces to ``int`` (falling back to
``1`` on failure) then clamps.

These tests use an independent local oracle for the clamped value and never
touch the network (``resolve_a_records``/``resolve_aaaa_records`` are
monkeypatched; ``ThreadPoolExecutor`` is replaced by a recorder that captures
the ``max_workers`` actually passed).
"""

from __future__ import annotations

from concurrent.futures import Future
from typing import Any, Literal, cast
from unittest import mock

import pytest

from ethscan.dns import MAX_WORKERS, run_dns

_PROPERTY_SEED = 20261214


def _oracle_clamp(workers: object) -> int:
    """Re-derive the documented clamp contract (never reads ethscan state)."""
    try:
        w = int(cast(Any, workers))
    except (TypeError, ValueError, OverflowError):
        w = 1
    return max(1, min(MAX_WORKERS, w))


class _RecorderExecutor:
    """ThreadPoolExecutor stand-in recording the max_workers it receives."""

    last_max_workers: object = None

    def __init__(self, max_workers: object, **kwargs: object) -> None:
        type(self).last_max_workers = max_workers

    def submit(self, fn: Any, *args: Any, **kwargs: Any) -> Future[Any]:
        fut: Future[Any] = Future()
        fut.set_result(fn(*args, **kwargs))
        return fut

    def __enter__(self) -> "_RecorderExecutor":
        return self

    def __exit__(self, *exc_info: Any) -> Literal[False]:
        return False

    def shutdown(self, wait: bool = True) -> None:
        pass


def _fake_resolve_a(domain: str, timeout: float = 2.0) -> list[str]:
    return ["192.0.2.1"]


def _fake_resolve_aaaa(domain: str, timeout: float = 2.0) -> list[str]:
    return []


def _run(workers: object) -> Any:
    # Patch the globals that `run_dns` actually reads (run_dns.__globals__),
    # not `ethscan.dns` module attributes. test_dns.py's
    # test_* reload ethscan.dns, creating a new module object,
    # so patching `ethscan.dns.ThreadPoolExecutor` / `ethscan.dns.resolve_a_records`
    # would not intercept the calls inside run_dns (bound to the original
    # module object at collection). Patching run_dns.__globals__ is immune to
    # that reload.
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        run_dns.__globals__,
        ThreadPoolExecutor=_RecorderExecutor,
        resolve_a_records=_fake_resolve_a,
        resolve_aaaa_records=_fake_resolve_aaaa,
    ):
        return run_dns(
            "example.com",
            record_types=["A", "AAAA"],
            timeout=0.1,
            workers=cast(Any, workers),
        )


_HOSTILE: list[object] = [
    None,
    "abc",
    "",
    b"22",
    object(),
    True,
    False,
    0,
    -5,
    0.5,
    3.7,
    float("nan"),
    float("inf"),
    ["admin"],
    {"admin": 1},
]


@pytest.mark.parametrize("workers", _HOSTILE)
def test_hostile_workers_never_crashes(workers: object) -> None:
    """Every hostile ``workers`` returns a result dict (regression guard)."""
    result = _run(workers)
    assert isinstance(result, dict)
    assert result["domain"] == "example.com"


@pytest.mark.parametrize(
    "workers, expected",
    [
        (3.7, 3),  # int(3.7) == 3
        (7, 7),
        (512, MAX_WORKERS),
        (1000, MAX_WORKERS),  # clamped up to MAX_WORKERS
    ],
)
def test_clamp_matches_oracle(workers: object, expected: int) -> None:
    """The executor receives exactly the oracle-clamped workers (when > 1)."""
    _run(workers)
    assert _RecorderExecutor.last_max_workers == expected


def test_valid_int_passes_through_unchanged() -> None:
    """A valid in-range int is forwarded verbatim to the executor."""
    _run(3)
    assert _RecorderExecutor.last_max_workers == 3


def test_result_structure_independent_of_workers() -> None:
    """Concurrency does not change the record set (structure is stable)."""
    for w in (1, 7, MAX_WORKERS, None, "abc"):
        result = _run(w)
        assert result["domain"] == "example.com"
        assert result["target"] == "example.com"
        assert result["records"] == {"A": ["192.0.2.1"], "AAAA": []}


def test_seeded_fuzz_matches_oracle() -> None:
    """4000 seeded hostile inputs: no crash, executor always in [1, MAX_WORKERS] when created."""
    import random

    rng = random.Random(_PROPERTY_SEED)
    corpus = list(_HOSTILE) + [rng.random(), rng.randint(-1000, 2000), rng.choice("abc")]
    for _ in range(4000):
        w = rng.choice(corpus)
        result = _run(w)
        assert isinstance(result, dict)
        clamped = _oracle_clamp(w)
        if clamped > 1:
            observed = cast(int, _RecorderExecutor.last_max_workers)
            assert observed == clamped
        else:
            # Sequential branch taken, no executor created
            assert _RecorderExecutor.last_max_workers is None