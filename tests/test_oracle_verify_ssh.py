"""Oracle verification tests for ethscan.ssh pure helpers.

These tests verify the pure helper functions in ethscan.ssh against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_ssh.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- _parse_ssh_banner
- _parse_kexinit
- _analyze_algorithms
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from oracle_verify_ssh import (
    verify_analyze_algorithms,
    verify_parse_kexinit,
    verify_parse_ssh_banner,
)

import pytest


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[str, str, str]]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func_name}({inp}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_parse_ssh_banner_matches_oracle() -> None:
    """_parse_ssh_banner output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_ssh_banner", verify_parse_ssh_banner())


def test_parse_kexinit_matches_oracle() -> None:
    """_parse_kexinit output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_kexinit", verify_parse_kexinit())


def test_analyze_algorithms_matches_oracle() -> None:
    """_analyze_algorithms output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_analyze_algorithms", verify_analyze_algorithms())


def test_analyze_algorithms_oracle_order_is_hash_seed_stable() -> None:
    """The oracle must agree with the implementation's first-seen order.

    The oracle used to combine cipher/MAC lists with ``list(set(...))``, so
    the order depended on ``PYTHONHASHSEED`` and diverged from the
    implementation's ``dict.fromkeys`` first-seen order. The fixed oracle
    produces a stable, hash-seed-independent order.
    """
    code = (
        "import json\n"
        "from oracle_verify_ssh import oracle_analyze_algorithms\n"
        "algorithms = {\n"
        '    "encryption_algorithms_client_to_server": ["aes256-ctr", "aes128-cbc", "chacha20-poly1305@openssh.com", "aes256-ctr"],\n'
        '    "encryption_algorithms_server_to_client": ["aes128-gcm@openssh.com", "aes256-ctr", "chacha20-poly1305@openssh.com"],\n'
        '    "mac_algorithms_client_to_server": ["hmac-sha2-512-etm@openssh.com", "hmac-sha2-256-etm@openssh.com", "hmac-sha2-512"],\n'
        '    "mac_algorithms_server_to_client": ["hmac-sha2-256-etm@openssh.com", "hmac-sha2-512-etm@openssh.com", "hmac-sha2-256"],\n'
        "}\n"
        "result = oracle_analyze_algorithms(algorithms)\n"
        "print(json.dumps({\n"
        '    "ciphers": result["encryption_algorithms"]["supported"],\n'
        '    "macs": result["mac_algorithms"]["supported"],\n'
        "}, sort_keys=True))\n"
    )
    root = Path(__file__).resolve().parents[1]
    outputs: list[str] = []
    for seed in ("0", "1", "2", "3", "4"):
        env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=str(root))
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        outputs.append(proc.stdout)
    assert outputs[0] == outputs[1] == outputs[2] == outputs[3] == outputs[4]
    parsed = json.loads(outputs[0])
    assert parsed["ciphers"] == [
        "aes256-ctr",
        "aes128-cbc",
        "chacha20-poly1305@openssh.com",
        "aes128-gcm@openssh.com",
    ]
    assert parsed["macs"] == [
        "hmac-sha2-512-etm@openssh.com",
        "hmac-sha2-256-etm@openssh.com",
        "hmac-sha2-512",
        "hmac-sha2-256",
    ]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])