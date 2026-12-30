"""Hostile-type ``max_workers`` coercion for the remaining clamped siblings.

``run_brute``/``run_fuzz``/``run_dns`` already coerce a non-int workers value
with an ``int()``/default fallback before clamping to ``[1, MAX_WORKERS]``
(see ``test_brute_run_property.py``, ``test_fuzz_run_property.py`` and
``test_dns_run_property.py``). The remaining ``ThreadPoolExecutor`` entry
points ran ``max(1, min(MAX_WORKERS, max_workers))`` on the raw caller value,
so ``max_workers=None``/``"abc"``/a list raised ``TypeError`` in a pure
library function. Each entry point below now applies the same pattern,
falling back to its own documented default.

``run_osdetect`` is deliberately not covered here: it already degrades to
stub probes via its outer ``except`` instead of raising (see
``test_osdetect.py``), and ``urlcheck`` only forwards the value to the
now-coerced ``run_fuzz`` (its reported ``workers`` field is a separate,
cosmetic follow-up).

These tests use an independent local oracle for the clamped value and never
touch the network (per-item workers are faked; ``ThreadPoolExecutor`` is
replaced by a recorder that captures the ``max_workers`` actually passed).
Patching goes through ``fn.__globals__`` (the reload-immune pattern from
``test_brute_run_property.py``).
"""

from __future__ import annotations

from concurrent.futures import Future
from typing import Any, Literal, cast
from unittest import mock

import pytest

from ethscan.dnsbrute import run_dnsbrute
from ethscan.s3 import run_s3
from ethscan.scanner import scan_ports, scan_ports_with_service, scan_udp_ports
from ethscan.service import run_service
from ethscan.stale import run_stale
from ethscan.subdomains import run_subdomains
from ethscan.subtake import run_subtake
from ethscan.tls import enumerate_tls

_MAX = 512
_SEED = 20261214


def _oracle_clamp(workers: object, fallback: int) -> int:
    """Re-derive the documented clamp contract (never reads ethscan state)."""
    try:
        w = int(cast(Any, workers))
    except (TypeError, ValueError, OverflowError):
        w = fallback
    return max(1, min(_MAX, w))


class _RecorderExecutor:
    """ThreadPoolExecutor stand-in recording the max_workers it receives."""

    last_max_workers: object = None

    def __init__(self, max_workers: object = None, **kwargs: Any) -> None:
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


def _scan_port(host: str, port: int, timeout: float) -> tuple[int, bool]:
    return (port, False)


def _grab_banner(host: str, port: int, timeout: float) -> tuple[int, str, str]:
    return (port, "banner", "http")


def _resolve_domain_all(domain: str, timeout: float) -> dict[str, Any]:
    return {
        "domain": domain,
        "A": ["192.0.2.1"],
        "AAAA": [],
        "CNAME": None,
        "stale": False,
        "stale_reasons": [],
    }


def _check_bucket(
    bucket_name: str, region: str | None = None, timeout: float | None = None
) -> dict[str, Any]:
    return {"bucket": bucket_name, "region": region, "exists": False, "public": False}


def _resolve_label(
    label: str, domain: str, timeout: float, resolver: Any = None
) -> dict[str, Any]:
    return {"subdomain": label, "a": [], "aaaa": []}


def _resolve_subdomain(
    label: str, base_domain: str, timeout: float = 2.0, resolver: Any = None
) -> tuple[str, None]:
    return (label, None)


def _probe_version(
    host: str, port: int, version: Any, timeout: float
) -> dict[str, Any]:
    return {"version": version, "supported": False}


def _probe_cipher(host: str, port: int, cipher: Any, timeout: float) -> dict[str, Any]:
    return {"cipher": cipher, "supported": False}


# Each entry: (id, fn, fallback, patches, runner). The runner asserts the
# result structure that is independent of the workers value.
_ENTRIES: list[tuple[str, Any, int, dict[str, Any], Any]] = [
    (
        "scan_ports",
        scan_ports,
        100,
        {"scan_port": _scan_port, "scan_udp_port": _scan_port},
        lambda fn, w: _assert_eq(
            fn("127.0.0.1", [80], timeout=0.1, max_workers=w), [(80, False)]
        ),
    ),
    (
        "scan_udp_ports",
        scan_udp_ports,
        100,
        {"scan_port": _scan_port, "scan_udp_port": _scan_port},
        lambda fn, w: _assert_eq(
            fn("127.0.0.1", [80], timeout=0.1, max_workers=w), [(80, False)]
        ),
    ),
    (
        "scan_ports_with_service",
        scan_ports_with_service,
        100,
        {"scan_port": _scan_port, "scan_udp_port": _scan_port},
        lambda fn, w: _assert_eq(
            fn("127.0.0.1", [80], timeout=0.1, max_workers=w), [(80, False, None)]
        ),
    ),
    (
        "run_service",
        run_service,
        50,
        {"grab_banner": _grab_banner},
        lambda fn, w: _assert_key(
            fn("example.com", ports=[80], timeout=0.1, max_workers=w),
            "ports_scanned",
            1,
        ),
    ),
    (
        "run_stale",
        run_stale,
        50,
        {"resolve_domain_all": _resolve_domain_all},
        lambda fn, w: _assert_key(
            fn(["example.com"], timeout=0.1, max_workers=w), "total_checked", 1
        ),
    ),
    (
        "run_dnsbrute",
        run_dnsbrute,
        50,
        {"_resolve_label": _resolve_label},
        lambda fn, w: _assert_key(
            fn(
                "example.com",
                nameservers=[],
                subdomains=["www"],
                timeout=0.1,
                max_workers=w,
            ),
            "subdomains_tested",
            1,
        ),
    ),
    (
        "run_subdomains",
        run_subdomains,
        50,
        {"resolve_subdomain": _resolve_subdomain},
        lambda fn, w: _assert_key(
            fn("example.com", subdomains=["www"], timeout=0.1, max_workers=w),
            "subdomains_tested",
            1,
        ),
    ),
    (
        "run_subtake",
        run_subtake,
        50,
        {
            "resolve_cname": lambda hostname, timeout=2.0, resolver=None: None,
            "resolve_a_records": lambda hostname, timeout=2.0, resolver=None: [],
            "resolve_aaaa_records": lambda hostname, timeout=2.0, resolver=None: [],
        },
        lambda fn, w: _assert_key(
            fn("example.com", subdomains=["www"], timeout=0.1, max_workers=w),
            "subdomains_tested",
            1,
        ),
    ),
    (
        "enumerate_tls",
        enumerate_tls,
        10,
        {"probe_version": _probe_version, "probe_cipher": _probe_cipher},
        lambda fn, w: _assert_key(
            fn(
                "example.com",
                timeout=0.1,
                versions=["TLSv1.2"],
                ciphers=["AES128-SHA"],
                max_workers=w,
            ),
            "versions_tested",
            1,
        ),
    ),
]


def _assert_eq(result: Any, expected: Any) -> Any:
    assert result == expected
    return result


def _assert_key(result: Any, key: str, expected: Any) -> Any:
    assert result[key] == expected
    return result


def _run_s3(fn: Any, w: Any) -> dict[str, Any]:
    result = fn(
        "example.com", wordlist=["bucket"], timeout=0.1, max_workers=cast(Any, w)
    )
    assert result["candidates_tested"] >= 1
    return result


_ENTRIES.append(
    (
        "run_s3",
        run_s3,
        20,
        {"check_bucket_public": _check_bucket},
        _run_s3,
    )
)


def _run(
    entry: tuple[str, Any, int, dict[str, Any], Any], workers: Any
) -> Any:
    _name, fn, _fallback, patches, runner = entry
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        fn.__globals__, ThreadPoolExecutor=_RecorderExecutor, **patches
    ):
        return runner(fn, workers)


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
    ["x"],
    {"x": 1},
]


@pytest.mark.parametrize(
    "entry", _ENTRIES, ids=[e[0] for e in _ENTRIES]
)
@pytest.mark.parametrize("workers", _HOSTILE)
def test_hostile_workers_never_crashes(
    entry: tuple[str, Any, int, dict[str, Any], Any], workers: object
) -> None:
    """Every hostile workers value returns the usual result structure."""
    result = _run(entry, workers)
    assert result is not None
    observed = cast(int, _RecorderExecutor.last_max_workers)
    assert 1 <= observed <= _MAX


@pytest.mark.parametrize("entry", _ENTRIES, ids=[e[0] for e in _ENTRIES])
def test_clamp_matches_oracle(
    entry: tuple[str, Any, int, dict[str, Any], Any],
) -> None:
    """The executor receives exactly the oracle-clamped workers."""
    _name, _fn, fallback, _patches, _runner = entry
    cases: list[tuple[object, int]] = [
        (3.7, 3),
        (7, 7),
        (512, _MAX),
        (1000, _MAX),
        (0, 1),
        (-5, 1),
        (True, 1),
        (False, 1),
        ("22", 22),
        (None, fallback),
        ("abc", fallback),
        ("", fallback),
        (float("nan"), fallback),
        (float("inf"), fallback),
        (["x"], fallback),
        ({"x": 1}, fallback),
        (object(), fallback),
    ]
    for workers, expected in cases:
        result = _run(entry, workers)
        assert _RecorderExecutor.last_max_workers == expected, (
            f"{entry[0]} workers={workers!r}"
        )
        assert expected == _oracle_clamp(workers, fallback)
        if entry[0] == "run_s3":
            assert result["workers"] == expected


def test_seeded_fuzz_matches_oracle() -> None:
    """Seeded hostile inputs: no crash, executor always matches the oracle."""
    import random

    rng = random.Random(_SEED)
    corpus: list[object] = list(_HOSTILE) + [
        rng.random(),
        rng.randint(-1000, 2000),
        rng.choice("abc"),
    ]
    for entry in _ENTRIES:
        fallback = entry[2]
        for _ in range(250):
            w = rng.choice(corpus)
            _run(entry, w)
            assert _RecorderExecutor.last_max_workers == _oracle_clamp(w, fallback)
