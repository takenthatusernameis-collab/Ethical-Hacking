"""Non-positive ``max_workers`` must not crash the scan/service entry points.

``concurrent.futures.ThreadPoolExecutor`` rejects ``max_workers <= 0`` with
``ValueError: max_workers must be greater than 0``. The CLI already guards
``--workers`` through a click range, but the public library functions must be
robust for direct callers too (mirroring ``ethscan.fuzz.run_fuzz``, which runs
serially for ``workers <= 1``, and ``ethscan.osdetect.run_osdetect``, which
degrades instead of raising). A non-positive value is clamped to a single
worker so enumeration still completes.
"""

from __future__ import annotations

import pytest
from typing import Any

from ethscan import scanner as scanner_mod
from ethscan import service as service_mod
from ethscan.scanner import scan_ports, scan_ports_with_service, scan_udp_ports
from ethscan.service import run_service

NON_POSITIVE = [0, -1, -100]


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_scan_ports_non_positive_workers_does_not_crash(monkeypatch: Any, workers: int) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_port", lambda host, port, timeout: (port, False)
    )

    result = scan_ports("127.0.0.1", [1, 2, 3], timeout=0.01, max_workers=workers)

    assert result == [(1, False), (2, False), (3, False)]


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_scan_udp_ports_non_positive_workers_does_not_crash(
    monkeypatch: Any, workers: int
) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_udp_port", lambda host, port, timeout: (port, False)
    )

    result = scan_udp_ports("127.0.0.1", [1, 2, 3], timeout=0.01, max_workers=workers)

    assert result == [(1, False), (2, False), (3, False)]


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_scan_ports_with_service_non_positive_workers_does_not_crash(
    monkeypatch: Any, workers: int
) -> None:
    monkeypatch.setattr(
        scanner_mod, "scan_port", lambda host, port, timeout: (port, True)
    )

    result = scan_ports_with_service(
        "127.0.0.1", [80], timeout=0.01, max_workers=workers
    )

    assert result == [(80, True, None)]


@pytest.mark.parametrize("workers", NON_POSITIVE)
def test_run_service_non_positive_workers_does_not_crash(monkeypatch: Any, workers: int) -> None:
    monkeypatch.setattr(
        service_mod,
        "grab_banner",
        lambda host, port, timeout: (port, "banner", "http"),
    )

    result = run_service("example.com", ports=[80], timeout=0.01, max_workers=workers)

    assert result["ports_scanned"] == 1
    assert result["services_found"] == 1