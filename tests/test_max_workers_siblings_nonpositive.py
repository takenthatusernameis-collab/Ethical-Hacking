"""Non-positive ``max_workers`` must not crash the remaining scan entry points.

``concurrent.futures.ThreadPoolExecutor`` rejects ``max_workers <= 0`` with
``ValueError: max_workers must be greater than 0``. The CLI already guards
``--workers`` through a click range, but the public library functions must be
robust for direct callers too (mirroring ``ethscan.fuzz.run_fuzz``, which runs
serially for ``workers <= 1``, and ``ethscan.osdetect.run_osdetect``, which
degrades instead of raising). A non-positive value is clamped to a single
worker so enumeration still completes.

This mirrors ``tests/test_max_workers_nonpositive.py`` (the scan/service path)
for the remaining sibling functions: ``run_brute``, ``run_stale``,
``run_dnsbrute``, ``run_s3``, ``run_subdomains``, ``run_subtake`` and
``enumerate_tls``. Each test monkeypatches the per-item worker (and, for
``run_dnsbrute``, passes an empty ``nameservers`` list so no AXFR network I/O
happens before the executor) so the tests are offline and deterministic.
"""

from __future__ import annotations

from typing import Any

import pytest

from ethscan import brute as brute_mod
from ethscan import dnsbrute as dnsbrute_mod
from ethscan import s3 as s3_mod
from ethscan import stale as stale_mod
from ethscan import subdomains as subdomains_mod
from ethscan import subtake as subtake_mod
from ethscan import tls as tls_mod
from ethscan.brute import run_brute
from ethscan.dnsbrute import run_dnsbrute
from ethscan.s3 import run_s3
from ethscan.stale import run_stale
from ethscan.subdomains import run_subdomains
from ethscan.subtake import run_subtake
from ethscan.tls import enumerate_tls

NON_POSITIVE = [0, -1, -100]


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_brute_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        brute_mod,
        "_attempt_ftp",
        lambda host, port, user, pwd, timeout: {
            "username": user,
            "password": pwd,
            "success": False,
            "error": None,
        },
    )

    result = run_brute(
        "ftp.example.com",
        protocol="ftp",
        usernames=["user"],
        passwords=["pass"],
        max_workers=workers,
    )

    assert result["attempts"] == 1
    assert result["successful_count"] == 0


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_stale_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        stale_mod,
        "resolve_domain_all",
        lambda domain, timeout: {
            "domain": domain,
            "A": ["192.0.2.1"],
            "AAAA": [],
            "CNAME": None,
            "stale": False,
            "stale_reasons": [],
        },
    )

    result = run_stale(["example.com"], max_workers=workers)

    assert result["total_checked"] == 1
    assert result["fresh_count"] == 1


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_dnsbrute_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        dnsbrute_mod,
        "_resolve_label",
        lambda label, domain, timeout, resolver=None: {
            "subdomain": label,
            "a": [],
            "aaaa": [],
        },
    )

    result = run_dnsbrute(
        "example.com",
        nameservers=[],
        subdomains=["www"],
        max_workers=workers,
    )

    assert result["subdomains_tested"] == 1


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_s3_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        s3_mod,
        "check_bucket_public",
        lambda bucket_name, region=None, timeout=None: {
            "bucket": bucket_name,
            "region": region,
            "exists": False,
            "public": False,
        },
    )

    result: dict[str, Any] = run_s3("example.com", wordlist=["bucket"], max_workers=workers)

    assert result["candidates_tested"] >= 1
    assert result["candidates_tested"] == len(result["results"])


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_subdomains_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        subdomains_mod,
        "resolve_subdomain",
        lambda label, base_domain, timeout, resolver=None: (label, None),
    )

    result = run_subdomains("example.com", subdomains=["www"], max_workers=workers)

    assert result["subdomains_tested"] == 1
    assert result["resolved_count"] == 0


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_subtake_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        subtake_mod,
        "resolve_cname",
        lambda hostname, timeout=2.0, resolver=None: None,
    )
    monkeypatch.setattr(
        subtake_mod,
        "resolve_a_records",
        lambda hostname, timeout=2.0, resolver=None: [],
    )
    monkeypatch.setattr(
        subtake_mod,
        "resolve_aaaa_records",
        lambda hostname, timeout=2.0, resolver=None: [],
    )

    result = run_subtake("example.com", subdomains=["www"], max_workers=workers)

    assert result["subdomains_tested"] == 1
    assert result["vulnerable_count"] == 0


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_enumerate_tls_non_positive_workers_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(
        tls_mod,
        "probe_version",
        lambda host, port, version, timeout: {"version": version, "supported": False},
    )
    monkeypatch.setattr(
        tls_mod,
        "probe_cipher",
        lambda host, port, cipher, timeout: {"cipher": cipher, "supported": False},
    )

    result = enumerate_tls(
        "example.com",
        versions=["TLSv1.2"],
        ciphers=["AES128-SHA"],
        max_workers=workers,
    )

    assert result["versions_tested"] == 1
    assert result["ciphers_tested"] == 1
    assert result["supported_version_count"] == 0