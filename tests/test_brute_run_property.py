"""Property tests locking ``ethscan.brute.run_brute``'s ``max_workers`` clamping.

``run_brute`` clamps ``max_workers`` to ``[1, MAX_WORKERS]`` before handing it
to ``ThreadPoolExecutor``. The previous code ran ``max(1, min(MAX_WORKERS,
max_workers))`` on the raw caller value, so a non-int ``max_workers`` (``None``,
a str, an object) raised ``TypeError`` *before any network call* -- a crash in
a pure library function. The fix coerces to ``int`` (falling back to
``DEFAULT_WORKERS`` on failure) then clamps.

These tests use an independent local oracle for the clamped value and never
touch the network (``_attempt_ftp`` is monkeypatched; ``ThreadPoolExecutor`` is
replaced by a recorder that captures the ``max_workers`` actually passed).
"""

from __future__ import annotations

from concurrent.futures import Future
from typing import Any, Literal, cast
from unittest import mock

import pytest

from ethscan.brute import DEFAULT_WORKERS, MAX_WORKERS, run_brute

_PROPERTY_SEED = 20261209


def _oracle_clamp(max_workers: object) -> int:
    """Re-derive the documented clamp contract (never reads ethscan state)."""
    try:
        mw = int(cast(Any, max_workers))
    except (TypeError, ValueError, OverflowError):
        mw = DEFAULT_WORKERS
    return max(1, min(MAX_WORKERS, mw))


class _RecorderExecutor:
    """ThreadPoolExecutor stand-in recording the max_workers it receives."""

    last_max_workers: object = None

    def __init__(self, max_workers: object, **kwargs: object) -> None:
        type(self).last_max_workers = max_workers

    def submit(self, fn: Any, *args: Any, **kwargs: Any) -> Future[Any]:
        fut: Future[Any] = Future()
        fut.set_result(fn(*args, **kwargs))
        return fut

    def __enter__(self) -> _RecorderExecutor:
        return self

    def __exit__(self, *exc_info: object) -> Literal[False]:
        return False

    def shutdown(self, wait: bool = True) -> None:
        pass


def _mock_attempt(
    host: str,
    port: int,
    username: str,
    password: str,
    timeout: float,
) -> dict[str, object]:
    return {
        "username": username,
        "password": password,
        "success": False,
        "error": None,
    }


def _run(max_workers: object) -> dict[str, object]:
    # Patch the globals that `run_brute` actually reads (run_brute.__globals__),
    # not `ethscan.brute` module attributes. test_brute.py's
    # test_paramiko_import_* reload ethscan.brute, creating a new module object,
    # so patching `ethscan.brute.ThreadPoolExecutor` / `ethscan.brute._attempt_ftp`
    # would not intercept the calls inside run_brute (bound to the original
    # module object at collection). Patching run_brute.__globals__ is immune to
    # that reload.
    with mock.patch.dict(
        run_brute.__globals__,
        ThreadPoolExecutor=_RecorderExecutor,
        _attempt_ftp=_mock_attempt,
    ):
        return run_brute(
            "ftp.example.com",
            protocol="ftp",
            usernames=["admin"],
            passwords=["password"],
            timeout=0.1,
            max_workers=cast(Any, max_workers),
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


@pytest.mark.parametrize("max_workers", _HOSTILE)
def test_hostile_max_workers_never_crashes(max_workers: object) -> None:
    """Every hostile ``max_workers`` returns a result dict (regression guard)."""
    result = _run(max_workers)
    assert isinstance(result, dict)
    assert result["attempts"] == 1  # 1 user x 1 password
    assert result["port"] == 21


@pytest.mark.parametrize(
    "max_workers, expected",
    [
        (None, DEFAULT_WORKERS),
        ("abc", DEFAULT_WORKERS),
        (object(), DEFAULT_WORKERS),
        ("", DEFAULT_WORKERS),
        (0, 1),
        (-5, 1),
        (0.5, 1),  # int(0.5) == 0 -> clamped to 1
        (False, 1),  # int(False) == 0 -> clamped to 1
        (True, 1),  # int(True) == 1
        (3.7, 3),  # int(3.7) == 3
        (1, 1),
        (7, 7),
        (512, MAX_WORKERS),
        (1000, MAX_WORKERS),  # clamped up to MAX_WORKERS
    ],
)
def test_clamp_matches_oracle(max_workers: object, expected: int) -> None:
    """The executor receives exactly the oracle-clamped max_workers."""
    _run(max_workers)
    assert _RecorderExecutor.last_max_workers == expected


def test_valid_int_passes_through_unchanged() -> None:
    """A valid in-range int is forwarded verbatim to the executor."""
    _run(3)
    assert _RecorderExecutor.last_max_workers == 3


def test_result_structure_independent_of_max_workers() -> None:
    """Concurrency does not change the attempt set (structure is stable)."""
    for mw in (1, 7, DEFAULT_WORKERS, MAX_WORKERS, None, "abc"):
        result = _run(mw)
        assert result["usernames_tested"] == 1
        assert result["passwords_tested"] == 1
        assert result["successful_count"] == 0
        assert result["protocol"] == "ftp"
        assert result["host"] == "ftp.example.com"


def test_seeded_fuzz_matches_oracle() -> None:
    """4000 seeded hostile inputs: no crash, executor always in [1, MAX_WORKERS]."""
    import random

    rng = random.Random(_PROPERTY_SEED)
    corpus = list(_HOSTILE) + [rng.random(), rng.randint(-1000, 2000), rng.choice("sshftp ")]
    for _ in range(4000):
        mw = rng.choice(corpus)
        result = _run(mw)
        assert isinstance(result, dict)
        observed = cast(int, _RecorderExecutor.last_max_workers)
        assert observed == _oracle_clamp(mw)
