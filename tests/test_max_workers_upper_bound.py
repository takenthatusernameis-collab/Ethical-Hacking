"""Absurdly large ``max_workers`` values must be clamped, not crash.

Every public library entry point that builds a
:class:`~concurrent.futures.ThreadPoolExecutor` clamps ``max_workers`` to
``[1, MAX_WORKERS]`` (``MAX_WORKERS == 512``). An absurd value such as
``10**6`` must therefore neither balloon the executor's thread count nor
raise; enumeration must still complete with correct results. The CLI rejects
``--workers`` above ``MAX_WORKERS`` as a usage error (exit 2).
"""

from __future__ import annotations

import pytest

from ethscan import brute as brute_mod
from ethscan import dnsbrute as dnsbrute_mod
from ethscan import scanner as scanner_mod
from ethscan import s3 as s3_mod
from ethscan import stale as stale_mod
from ethscan import subdomains as subdomains_mod
from ethscan import subtake as subtake_mod
from ethscan import tls as tls_mod
from ethscan.brute import run_brute
from ethscan.dnsbrute import run_dnsbrute
from ethscan.s3 import run_s3
from ethscan.scanner import scan_ports, scan_ports_with_service, scan_udp_ports
from ethscan.stale import run_stale
from ethscan.subdomains import run_subdomains
from ethscan.subtake import run_subtake
from ethscan.tls import enumerate_tls

LARGE_WORKERS = 10 ** 6


def test_scan_ports_large_workers_clamped(monkeypatch) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_port", lambda host, port, timeout: (port, False)
    )
    result = scan_ports("127.0.0.1", [1, 2, 3], timeout=0.01, max_workers=LARGE_WORKERS)
    assert result == [(1, False), (2, False), (3, False)]


def test_scan_udp_ports_large_workers_clamped(monkeypatch) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_udp_port", lambda host, port, timeout: (port, False)
    )
    result = scan_udp_ports(
        "127.0.0.1", [1, 2, 3], timeout=0.01, max_workers=LARGE_WORKERS
    )
    assert result == [(1, False), (2, False), (3, False)]


def test_scan_ports_with_service_large_workers_clamped(monkeypatch) -> None:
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
def test_sibling_large_workers_does_not_crash(monkeypatch, fn, kwargs, count_key, count_value, patches) -> None:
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
        assert result[count_key] == count_value
    elif count_key is not None:
        assert result[count_key] >= 1
