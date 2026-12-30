"""Property tests locking ``ethscan.fuzz.run_fuzz``'s ``workers`` clamping.

``run_fuzz`` clamps ``workers`` to ``[1, MAX_WORKERS]`` before handing it
to ``ThreadPoolExecutor``. The previous code ran ``max(1, min(MAX_WORKERS,
workers))`` on the raw caller value, so a non-int ``workers`` (``None``,
a str, an object) raised ``TypeError`` *before any network call* -- a crash in
a pure library function. The fix coerces to ``int`` (falling back to
``1`` on failure) then clamps.

These tests use an independent local oracle for the clamped value and never
touch the network (``fuzz_path`` is monkeypatched; ``ThreadPoolExecutor`` is
replaced by a recorder that captures the ``max_workers`` actually passed).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from concurrent.futures import Future
from typing import Any, Callable, Literal, cast
from unittest import mock

import pytest
import random

from ethscan.fuzz import MAX_WORKERS, run_fuzz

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

    def __init__(self, max_workers: int, **kwargs: object) -> None:
        type(self).last_max_workers = max_workers

    def submit(
        self, fn: Callable[..., object], *args: object, **kwargs: object
    ) -> Future[object]:
        fut: Future[object] = Future()
        fut.set_result(fn(*args, **kwargs))
        return fut

    def __enter__(self) -> _RecorderExecutor:
        return self

    def __exit__(self, *exc_info: object) -> Literal[False]:
        return False

    def shutdown(self, wait: bool = True) -> None:
        pass


def _fake_fuzz_path(
    base_url: str, path: str, timeout: float = 5.0
) -> dict[str, object]:
    return {"path": path, "status_code": 404, "error": None}


def _run(workers: object) -> dict[str, object]:
    # Patch the globals that `run_fuzz` actually reads (run_fuzz.__globals__),
    # not `ethscan.fuzz` module attributes. test_fuzz.py's
    # test_* reload ethscan.fuzz, creating a new module object,
    # so patching `ethscan.fuzz.ThreadPoolExecutor` / `ethscan.fuzz.fuzz_path`
    # would not intercept the calls inside run_fuzz (bound to the original
    # module object at collection). Patching run_fuzz.__globals__ is immune to
    # that reload.
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        run_fuzz.__globals__,
        ThreadPoolExecutor=_RecorderExecutor,
        fuzz_path=_fake_fuzz_path,
    ):
        return run_fuzz(
            "https://example.com",
            wordlist=["/a"],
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
    assert result["paths_tested"] == 1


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
    """Concurrency does not change the path set (structure is stable)."""
    for w in (1, 7, MAX_WORKERS, None, "abc"):
        result = _run(w)
        assert result["paths_tested"] == 1
        assert result["base_url"] == "https://example.com"
        assert result["target"] == "https://example.com"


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


# ---------------------------------------------------------------------------
# Property tests locking ethscan.fuzz.run_fuzz's input-order contract for
# duplicate wordlist entries.
#
# ``run_fuzz`` must return ``all_results`` and ``findings`` in the original
# path order (duplicates included) for every worker count. The previous code
# sorted results with a path -> last-occurrence index map, so a repeated path
# took the index of its final occurrence and unrelated entries shifted before
# it (e.g. ["/a", "/b", "/a", "/c"] came back as ["/b", "/a", "/a", "/c"]).
# Results are now collected by submission index, which preserves input order
# even when completions arrive out of order.
#
# These tests never touch the network: ``fuzz_path`` is monkeypatched, and a
# stand-in executor/completion hook forces results back out of submission
# order so the ordering contract is exercised deterministically.
# ---------------------------------------------------------------------------

_ORDERING_SEED = 20261219


class _ReverseCompletionExecutor:
    """ThreadPoolExecutor stand-in whose futures complete in reverse order."""

    _submitted: list[Future[object]] = []

    def __init__(self, max_workers: int, **kwargs: object) -> None:
        type(self)._submitted = []

    def submit(
        self, fn: Callable[..., object], *args: object, **kwargs: object
    ) -> Future[object]:
        fut: Future[object] = Future()
        fut.set_result(fn(*args, **kwargs))
        type(self)._submitted.append(fut)
        return fut

    def __enter__(self) -> _ReverseCompletionExecutor:
        return self

    def __exit__(self, *exc_info: object) -> Literal[False]:
        return False

    def shutdown(self, wait: bool = True) -> None:
        pass


def _reverse_as_completed(
    fs: Iterable[Future[object]], *, timeout: float | None = None
) -> Iterator[Future[object]]:
    """Yield futures in reverse submission order, not completion order."""
    return reversed(list(fs))


def _ordering_fake_fuzz_path(
    base_url: str, path: str, timeout: float = 5.0
) -> dict[str, object]:
    """Deterministic, network-free probe: even-length paths are findings."""
    status = 200 if len(path) % 2 == 0 else 404
    return {"path": path, "status_code": status, "error": None}


def _duplicate_wordlists() -> list[list[str]]:
    """Generated wordlists with duplicates and a unique path before the last duplicate."""
    corpus: list[list[str]] = [
        ["/a", "/b", "/a", "/c"],
        ["/alpha", "/beta", "/alpha", "/gamma", "/delta", "/beta"],
        ["/one", "/two", "/three", "/two", "/four", "/one", "/three"],
    ]
    rng = random.Random(_ORDERING_SEED)
    base = [f"/p{i:02d}" for i in range(20)]
    for _ in range(10):
        wordlist = list(base)
        rng.shuffle(wordlist)
        spliced = [rng.choice(wordlist) for _ in range(5)]
        mid = len(wordlist) // 2
        wordlist[mid:mid] = spliced
        # Guarantee a unique path before the last duplicated entry.
        tail = wordlist[-3:]
        if len(set(tail)) < len(tail):
            wordlist[-1] = f"/unique-{rng.randint(0, 10_000)}"
        corpus.append(wordlist)
    return corpus


@pytest.mark.parametrize("wordlist", _duplicate_wordlists())
@pytest.mark.parametrize("workers", [1, 2, 4, 8])
def test_run_fuzz_duplicate_wordlist_preserves_input_order(
    wordlist: list[str], workers: int
) -> None:
    """Duplicate entries keep input order in both ``all_results`` and ``findings``."""
    expected_findings = [
        path for path in wordlist if len(path) % 2 == 0  # _is_finding_status on 200/404
    ]

    with mock.patch.dict(
        run_fuzz.__globals__,
        ThreadPoolExecutor=_ReverseCompletionExecutor,
        as_completed=_reverse_as_completed,
        fuzz_path=_ordering_fake_fuzz_path,
    ):
        result = run_fuzz("https://example.test", wordlist=wordlist, workers=workers)

    paths = [cast("str", r["path"]) for r in cast("list[dict[str, object]]", result["all_results"])]
    assert paths == wordlist
    assert result["paths_tested"] == len(wordlist)
    findings = cast("list[dict[str, object]]", result["findings"])
    assert [cast("str", f["path"]) for f in findings] == expected_findings