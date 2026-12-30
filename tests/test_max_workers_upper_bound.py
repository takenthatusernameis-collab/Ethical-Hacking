"""Absurdly large ``max_workers`` values must be clamped, not crash.

Every public library entry point that builds a
:class:`~concurrent.futures.ThreadPoolExecutor` clamps ``max_workers`` to
``[1, MAX_WORKERS]`` (``MAX_WORKERS == 512``). An absurd value such as
``10**6`` must therefore neither balloon the executor's thread count nor
raise; enumeration must still complete with correct results. The
``scan``/``report`` CLI options additionally reject ``--workers`` above
``MAX_WORKERS`` as a usage error (exit 2); the other commands accept larger
values and rely on this library clamp.
"""

from __future__ import annotations

from concurrent.futures import Future
from typing import Any, Callable, Literal, cast
from unittest import mock

import pytest
from click.testing import CliRunner

from ethscan import brute as brute_mod
from ethscan import dnsbrute as dnsbrute_mod
from ethscan import s3 as s3_mod
from ethscan import scanner as scanner_mod
from ethscan import stale as stale_mod
from ethscan import subdomains as subdomains_mod
from ethscan import subtake as subtake_mod
from ethscan import tls as tls_mod
import ethscan.cli as cli_mod
from ethscan.brute import run_brute
from ethscan.cli import cli
from ethscan.dns import run_dns
from ethscan.dnsbrute import run_dnsbrute
from ethscan.fuzz import run_fuzz
from ethscan.osdetect import run_osdetect
from ethscan.s3 import run_s3
from ethscan.scanner import scan_ports, scan_ports_with_service, scan_udp_ports
from ethscan.stale import run_stale
from ethscan.subdomains import run_subdomains
from ethscan.subtake import run_subtake
from ethscan.tls import enumerate_tls

LARGE_WORKERS = 10 ** 6


def test_scan_ports_large_workers_clamped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_port", lambda host, port, timeout: (port, False)
    )
    result = scan_ports("127.0.0.1", [1, 2, 3], timeout=0.01, max_workers=LARGE_WORKERS)
    assert result == [(1, False), (2, False), (3, False)]


def test_scan_udp_ports_large_workers_clamped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_udp_port", lambda host, port, timeout: (port, False)
    )
    result = scan_udp_ports(
        "127.0.0.1", [1, 2, 3], timeout=0.01, max_workers=LARGE_WORKERS
    )
    assert result == [(1, False), (2, False), (3, False)]


def test_scan_ports_with_service_large_workers_clamped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_port", lambda host, port, timeout: (port, True)
    )
    result = scan_ports_with_service(
        "127.0.0.1", [80], timeout=0.01, max_workers=LARGE_WORKERS
    )
    assert result == [(80, True, None)]


SIBLING_CALLS = [
    (run_brute, dict(target="ftp.example.com", protocol="ftp", usernames=["user"], passwords=["pass"]), "attempts", 1, {"_attempt_ftp": lambda host, port, user, pwd, timeout: {"username": user, "password": pwd, "success": False, "error": None}}),
    (run_stale, dict(targets=["example.com"]), "total_checked", 1, {"resolve_domain_all": lambda domain, timeout: {"domain": domain, "A": ["192.0.2.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}}),
    (run_dnsbrute, dict(target="example.com", nameservers=[], subdomains=["www"]), "subdomains_tested", 1, {"_resolve_label": lambda label, domain, timeout, resolver=None: {"subdomain": label, "a": [], "aaaa": []}}),
    (run_s3, dict(target="example.com", wordlist=["bucket"]), "candidates_tested", None, {"check_bucket_public": lambda bucket_name, region=None, timeout=None: {"bucket": bucket_name, "region": region, "exists": False, "public": False}}),
    (run_subdomains, dict(target="example.com", subdomains=["www"]), "subdomains_tested", 1, {"resolve_subdomain": lambda label, base_domain, timeout, resolver=None: (label, None)}),
    (run_subtake, dict(target="example.com", subdomains=["www"]), "subdomains_tested", 1, {"resolve_cname": lambda hostname, timeout=2.0, resolver=None: None, "resolve_a_records": lambda hostname, timeout=2.0, resolver=None: [], "resolve_aaaa_records": lambda hostname, timeout=2.0, resolver=None: []}),
    (enumerate_tls, dict(host="example.com", versions=["TLSv1.2"], ciphers=["AES128-SHA"]), "versions_tested", 1, {"probe_version": lambda host, port, version, timeout: {"version": version, "supported": False}, "probe_cipher": lambda host, port, cipher, timeout: {"cipher": cipher, "supported": False}}),
]


@pytest.mark.parametrize("fn,kwargs,count_key,count_value,patches", SIBLING_CALLS)
def test_sibling_large_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch,
    fn: Callable[..., dict[str, object]],
    kwargs: dict[str, object],
    count_key: str | None,
    count_value: int | None,
    patches: dict[str, Callable[..., object]],
) -> None:
    for name, fake in patches.items():
        monkeypatch.setattr(
            {
                run_brute: brute_mod,
                run_stale: stale_mod,
                run_dnsbrute: dnsbrute_mod,
                run_s3: s3_mod,
                run_subdomains: subdomains_mod,
                run_subtake: subtake_mod,
                enumerate_tls: tls_mod,
            }[fn],
            name,
            fake,
        )
    result = fn(max_workers=LARGE_WORKERS, **kwargs)
    assert isinstance(result, dict)
    if count_value is not None:
        assert result[cast(str, count_key)] == count_value
    elif count_key is not None:
        assert cast(int, result[count_key]) >= 1


class _RecorderExecutor:
    """ThreadPoolExecutor stand-in recording the max_workers it receives."""

    last_max_workers: object = None

    def __init__(
        self, max_workers: int | None = None, **kwargs: object
    ) -> None:
        type(self).last_max_workers = max_workers

    def submit(
        self, fn: Callable[..., object], *args: object, **kwargs: object
    ) -> Future[object]:
        fut: Future[Any] = Future()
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


def _fake_probe_syn(
    host: str, port: int, timeout: float = 5.0
) -> dict[str, object]:
    return {
        "port": port,
        "probe_type": "SYN",
        "connected": False,
        "response": "NO-RESPONSE",
        "error": "fake probe",
        "flags_observed": None,
    }


_CLAMP_CASES = [(7, 7), (512, 512), (513, 512), (LARGE_WORKERS, 512)]


@pytest.mark.parametrize("workers,expected", _CLAMP_CASES)
def test_run_fuzz_workers_clamped_before_executor(
    workers: int, expected: int
) -> None:
    """run_fuzz (wordlist-sized task count) clamps before building its pool."""
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        run_fuzz.__globals__,
        fuzz_path=_fake_fuzz_path,
        ThreadPoolExecutor=_RecorderExecutor,
    ):
        result = run_fuzz(
            "https://example.com", wordlist=["/a", "/b"], workers=workers
        )
    assert _RecorderExecutor.last_max_workers == expected
    assert result["paths_tested"] == 2


@pytest.mark.parametrize("workers,expected", _CLAMP_CASES)
def test_run_dns_workers_clamped_before_executor(
    workers: int, expected: int
) -> None:
    """run_dns clamps before building its pool."""
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        run_dns.__globals__,
        resolve_a_records=lambda domain, timeout=2.0: ["192.0.2.1"],
        resolve_aaaa_records=lambda domain, timeout=2.0: [],
        ThreadPoolExecutor=_RecorderExecutor,
    ):
        result = run_dns(
            "example.com", record_types=["A", "AAAA"], workers=workers
        )
    assert _RecorderExecutor.last_max_workers == expected
    assert result["records"] == {"A": ["192.0.2.1"], "AAAA": []}


@pytest.mark.parametrize("workers,expected", _CLAMP_CASES)
def test_run_osdetect_workers_clamped_before_executor(
    workers: int, expected: int
) -> None:
    """run_osdetect (port-list-sized task count) clamps before its pool."""
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        run_osdetect.__globals__,
        probe_syn=_fake_probe_syn,
        ThreadPoolExecutor=_RecorderExecutor,
    ):
        result = run_osdetect(
            "example.com", ports=[22, 80], max_workers=workers
        )
    assert _RecorderExecutor.last_max_workers == expected
    assert result["ports_probed"] == 2


def test_fuzz_cli_large_workers_clamped_before_executor() -> None:
    """``fuzz --workers 10**6`` reaches the pool as 512, not 10**6."""
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        cli_mod.run_fuzz.__globals__,
        fuzz_path=_fake_fuzz_path,
        ThreadPoolExecutor=_RecorderExecutor,
    ):
        result = CliRunner().invoke(
            cli,
            ["fuzz", "--target", "https://example.com", "--workers", str(LARGE_WORKERS)],
        )
    assert result.exit_code == 0, result.output
    assert _RecorderExecutor.last_max_workers == 512


def test_dns_cli_large_workers_clamped_before_executor() -> None:
    """``dns --workers 10**6`` reaches the pool as 512, not 10**6."""
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        cli_mod.run_dns.__globals__,
        resolve_a_records=lambda domain, timeout=2.0: ["192.0.2.1"],
        resolve_aaaa_records=lambda domain, timeout=2.0: [],
        ThreadPoolExecutor=_RecorderExecutor,
    ):
        result = CliRunner().invoke(
            cli,
            [
                "dns",
                "--target",
                "example.com",
                "--types",
                "A,AAAA",
                "--workers",
                str(LARGE_WORKERS),
            ],
        )
    assert result.exit_code == 0, result.output
    assert _RecorderExecutor.last_max_workers == 512


def test_osdetect_cli_large_workers_clamped_before_executor() -> None:
    """``osdetect --workers 10**6`` reaches the pool as 512, not 10**6."""
    _RecorderExecutor.last_max_workers = None
    with mock.patch.dict(
        cli_mod.run_osdetect.__globals__,
        probe_syn=_fake_probe_syn,
        ThreadPoolExecutor=_RecorderExecutor,
    ):
        result = CliRunner().invoke(
            cli,
            [
                "osdetect",
                "--target",
                "example.com",
                "--ports",
                "22,80",
                "--workers",
                str(LARGE_WORKERS),
            ],
        )
    assert result.exit_code == 0, result.output
    assert _RecorderExecutor.last_max_workers == 512
