"""Tests for the ethscan ssh module."""

from __future__ import annotations

import csv
import io
import json
import os
import socket
import subprocess
import struct
import sys
import types
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock

from ethscan.ssh import (
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    PARAMIKO_AVAILABLE,
    STRONG_CIPHERS,
    STRONG_HOST_KEY_TYPES,
    STRONG_KEX_ALGORITHMS,
    STRONG_MACS,
    WEAK_CIPHERS,
    WEAK_HOST_KEY_TYPES,
    WEAK_KEX_ALGORITHMS,
    WEAK_MACS,
    _analyze_algorithms,
    _assess_ssh_banner,
    _extract_port,
    _get_host_key_info_paramiko,
    _get_host_key_info_stdlib,
    _normalize_host,
    _parse_kexinit,
    _parse_ssh_banner,
    _read_packet,
    _send_kexinit,
    _ssh_banner_exchange,
    format_ssh_report_csv,
    format_ssh_report_json,
    format_ssh_report_markdown,
    run_ssh,
)


def test_defaults() -> None:
    assert DEFAULT_PORT == 22
    assert DEFAULT_TIMEOUT == 10.0


def test_normalize_host_bare() -> None:
    assert _normalize_host("example.com") == "example.com"
    assert _normalize_host("EXAMPLE.COM") == "example.com"


def test_normalize_host_url() -> None:
    assert _normalize_host("ssh://example.com") == "example.com"
    assert _normalize_host("ssh://user@example.com:2222/path") == "example.com"
    assert _normalize_host("https://example.com/path") == "example.com"


def test_normalize_host_with_port() -> None:
    assert _normalize_host("example.com:2222") == "example.com"


def test_normalize_host_rejects_empty_target() -> None:
    from ethscan.target import TargetSpecError

    for bad in ("", "   ", "https://"):
        try:
            _normalize_host(bad)
        except TargetSpecError as exc:
            assert "Could not parse host from target" in str(exc)
        else:
            raise AssertionError(f"Expected TargetSpecError for {bad!r}")


def test_extract_port_default() -> None:
    assert _extract_port("example.com") == 22
    assert _extract_port("ssh://example.com") == 22


def test_extract_port_from_url() -> None:
    assert _extract_port("ssh://example.com:2222") == 2222
    assert _extract_port("https://example.com:2222/path") == 2222


def test_extract_port_explicit() -> None:
    assert _extract_port("example.com", default=2222) == 2222


def test_weak_kex_algorithms() -> None:
    assert "diffie-hellman-group1-sha1" in WEAK_KEX_ALGORITHMS
    assert "diffie-hellman-group14-sha1" in WEAK_KEX_ALGORITHMS
    assert "diffie-hellman-group-exchange-sha1" in WEAK_KEX_ALGORITHMS


def test_strong_kex_algorithms() -> None:
    assert "curve25519-sha256" in STRONG_KEX_ALGORITHMS
    assert "curve25519-sha256@libssh.org" in STRONG_KEX_ALGORITHMS
    assert "diffie-hellman-group16-sha512" in STRONG_KEX_ALGORITHMS


def test_weak_ciphers() -> None:
    assert "3des-cbc" in WEAK_CIPHERS
    assert "arcfour" in WEAK_CIPHERS
    assert "arcfour128" in WEAK_CIPHERS
    assert "arcfour256" in WEAK_CIPHERS
    assert "aes128-cbc" in WEAK_CIPHERS


def test_strong_ciphers() -> None:
    assert "aes128-ctr" in STRONG_CIPHERS
    assert "aes256-ctr" in STRONG_CIPHERS
    assert "chacha20-poly1305@openssh.com" in STRONG_CIPHERS
    assert "aes128-gcm@openssh.com" in STRONG_CIPHERS


def test_weak_macs() -> None:
    assert "hmac-md5" in WEAK_MACS
    assert "hmac-sha1" in WEAK_MACS
    assert "hmac-sha1-96" in WEAK_MACS


def test_strong_macs() -> None:
    assert "hmac-sha2-256-etm@openssh.com" in STRONG_MACS
    assert "umac-64-etm@openssh.com" in STRONG_MACS


def test_weak_host_key_types() -> None:
    assert "ssh-dss" in WEAK_HOST_KEY_TYPES
    assert "ssh-rsa" in WEAK_HOST_KEY_TYPES


def test_strong_host_key_types() -> None:
    assert "ssh-ed25519" in STRONG_HOST_KEY_TYPES
    assert "ecdsa-sha2-nistp256" in STRONG_HOST_KEY_TYPES
    assert "rsa-sha2-256" in STRONG_HOST_KEY_TYPES


def test_analyze_algorithms() -> None:
    algorithms = {
        "kex_algorithms": [
            "curve25519-sha256",
            "diffie-hellman-group1-sha1",
            "diffie-hellman-group14-sha1",
        ],
        "server_host_key_algorithms": ["ssh-ed25519", "ssh-rsa", "ssh-dss"],
        "encryption_algorithms_client_to_server": ["aes256-ctr", "aes128-cbc", "3des-cbc"],
        "encryption_algorithms_server_to_client": ["aes256-ctr", "arcfour"],
        "mac_algorithms_client_to_server": ["hmac-sha2-256-etm@openssh.com", "hmac-sha1"],
        "mac_algorithms_server_to_client": ["hmac-sha2-256-etm@openssh.com", "hmac-md5"],
    }

    result = _analyze_algorithms(algorithms)

    assert "curve25519-sha256" in result["kex_algorithms"]["strong"]
    assert "diffie-hellman-group1-sha1" in result["kex_algorithms"]["weak"]
    assert "diffie-hellman-group14-sha1" in result["kex_algorithms"]["weak"]

    assert "ssh-ed25519" in result["host_key_algorithms"]["strong"]
    assert "ssh-rsa" in result["host_key_algorithms"]["weak"]
    assert "ssh-dss" in result["host_key_algorithms"]["weak"]

    assert "aes256-ctr" in result["encryption_algorithms"]["strong"]
    assert "aes128-cbc" in result["encryption_algorithms"]["weak"]
    assert "3des-cbc" in result["encryption_algorithms"]["weak"]
    assert "arcfour" in result["encryption_algorithms"]["weak"]

    assert "hmac-sha2-256-etm@openssh.com" in result["mac_algorithms"]["strong"]
    assert "hmac-sha1" in result["mac_algorithms"]["weak"]
    assert "hmac-md5" in result["mac_algorithms"]["weak"]


def test_analyze_algorithms_preserves_first_seen_order() -> None:
    algorithms = {
        "kex_algorithms": ["curve25519-sha256"],
        "server_host_key_algorithms": ["ssh-ed25519"],
        "encryption_algorithms_client_to_server": ["aes256-ctr", "aes128-cbc", "aes256-ctr"],
        "encryption_algorithms_server_to_client": ["aes128-cbc", "arcfour", "aes256-ctr"],
        "mac_algorithms_client_to_server": ["hmac-sha2-256", "hmac-md5"],
        "mac_algorithms_server_to_client": ["hmac-md5", "hmac-sha2-512-etm@openssh.com", "hmac-sha1"],
    }

    result = _analyze_algorithms(algorithms)

    # Combined lists keep first-seen order (client-to-server first, then new
    # server-to-client entries) instead of an arbitrary set order. The old
    # list(set(...)) implementation produced hash-seed-dependent order.
    assert result["encryption_algorithms"]["supported"] == [
        "aes256-ctr",
        "aes128-cbc",
        "arcfour",
    ]
    assert result["mac_algorithms"]["supported"] == [
        "hmac-sha2-256",
        "hmac-md5",
        "hmac-sha2-512-etm@openssh.com",
        "hmac-sha1",
    ]
    assert result["encryption_algorithms"]["weak"] == ["aes128-cbc", "arcfour"]
    assert result["encryption_algorithms"]["strong"] == ["aes256-ctr"]
    assert result["mac_algorithms"]["weak"] == [
        "hmac-sha2-256",
        "hmac-md5",
        "hmac-sha1",
    ]
    assert result["mac_algorithms"]["strong"] == ["hmac-sha2-512-etm@openssh.com"]


def test_analyze_algorithms_output_is_hash_seed_stable() -> None:
    code = (
        "import json\n"
        "from ethscan.ssh import _analyze_algorithms\n"
        "algorithms = {\n"
        '    "encryption_algorithms_client_to_server": ["aes256-ctr", "aes128-cbc", "chacha20-poly1305@openssh.com", "aes256-ctr"],\n'
        '    "encryption_algorithms_server_to_client": ["aes128-gcm@openssh.com", "aes256-ctr", "chacha20-poly1305@openssh.com"],\n'
        '    "mac_algorithms_client_to_server": ["hmac-sha2-512-etm@openssh.com", "hmac-sha2-256-etm@openssh.com", "hmac-sha2-512"],\n'
        '    "mac_algorithms_server_to_client": ["hmac-sha2-256-etm@openssh.com", "hmac-sha2-512-etm@openssh.com", "hmac-sha2-256"],\n'
        "}\n"
        "print(json.dumps(_analyze_algorithms(algorithms), sort_keys=True))\n"
    )
    root = Path(__file__).resolve().parents[1]
    outputs = []
    for seed in ("1", "2", "3"):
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

    # Regression: list(set(...)) made the supported order (and therefore the
    # JSON report) depend on PYTHONHASHSEED. The fixed implementation is stable.
    assert outputs[0] == outputs[1] == outputs[2]
    parsed = json.loads(outputs[0])
    assert parsed["encryption_algorithms"]["supported"] == [
        "aes256-ctr",
        "aes128-cbc",
        "chacha20-poly1305@openssh.com",
        "aes128-gcm@openssh.com",
    ]
    assert parsed["mac_algorithms"]["supported"] == [
        "hmac-sha2-512-etm@openssh.com",
        "hmac-sha2-256-etm@openssh.com",
        "hmac-sha2-512",
        "hmac-sha2-256",
    ]


def test_analyze_algorithms_empty() -> None:
    result = _analyze_algorithms({})
    assert result["kex_algorithms"]["supported"] == []
    assert result["kex_algorithms"]["weak"] == []
    assert result["kex_algorithms"]["strong"] == []


def test_parse_kexinit_minimal() -> None:
    cookie = b"\x00" * 16
    payload = b"\x14" + cookie
    for _ in range(10):
        payload += struct.pack(">I", 0)
    result = _parse_kexinit(payload)
    assert result["kex_algorithms"] == []
    assert result["server_host_key_algorithms"] == []


def test_parse_kexinit_with_algorithms() -> None:
    import struct

    cookie = b"\x00" * 16

    def name_list(names: list[str]) -> bytes:
        data = ",".join(names).encode("ascii")
        return struct.pack(">I", len(data)) + data

    payload = b"\x14" + cookie
    payload += name_list(["curve25519-sha256", "diffie-hellman-group1-sha1"])
    payload += name_list(["ssh-ed25519", "ssh-rsa"])
    payload += name_list(["aes256-ctr", "aes128-cbc"])
    payload += name_list(["aes256-ctr", "3des-cbc"])
    payload += name_list(["hmac-sha2-256", "hmac-sha1"])
    payload += name_list(["hmac-sha2-256", "hmac-md5"])
    payload += name_list(["none"])
    payload += name_list(["none"])
    payload += name_list([""])
    payload += name_list([""])

    result = _parse_kexinit(payload)
    assert "curve25519-sha256" in result["kex_algorithms"]
    assert "diffie-hellman-group1-sha1" in result["kex_algorithms"]
    assert "ssh-ed25519" in result["server_host_key_algorithms"]
    assert "ssh-rsa" in result["server_host_key_algorithms"]
    assert "aes256-ctr" in result["encryption_algorithms_client_to_server"]
    assert "aes128-cbc" in result["encryption_algorithms_client_to_server"]
    assert "3des-cbc" in result["encryption_algorithms_server_to_client"]
    assert "hmac-sha2-256" in result["mac_algorithms_client_to_server"]
    assert "hmac-sha1" in result["mac_algorithms_client_to_server"]
    assert "hmac-md5" in result["mac_algorithms_server_to_client"]


def test_format_ssh_report_json() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": "SSH-2.0-OpenSSH_8.9",
        "paramiko_available": False,
        "kex_algorithms": {"supported": ["curve25519-sha256"], "weak": [], "strong": ["curve25519-sha256"]},
        "host_key_algorithms": {"supported": ["ssh-ed25519"], "weak": [], "strong": ["ssh-ed25519"]},
        "encryption_algorithms": {"supported": ["aes256-ctr"], "weak": [], "strong": ["aes256-ctr"]},
        "mac_algorithms": {"supported": ["hmac-sha2-256"], "weak": [], "strong": ["hmac-sha2-256"]},
        "host_key": {"fingerprint": "aa:bb:cc", "key_type": "ssh-ed25519", "key_bits": 256},
        "findings": [],
        "error": None,
    }
    output = format_ssh_report_json(data)
    assert "example.com" in output
    assert "SSH-2.0-OpenSSH_8.9" in output
    assert "curve25519-sha256" in output
    assert "ssh-ed25519" in output


def test_format_ssh_report_json_error() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": None,
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [],
        "error": "connection refused",
    }
    output = format_ssh_report_json(data)
    assert "connection refused" in output


def test_format_ssh_report_markdown() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": "SSH-2.0-OpenSSH_8.9",
        "paramiko_available": False,
        "kex_algorithms": {"supported": ["curve25519-sha256", "diffie-hellman-group1-sha1"], "weak": ["diffie-hellman-group1-sha1"], "strong": ["curve25519-sha256"]},
        "host_key_algorithms": {"supported": ["ssh-ed25519", "ssh-rsa"], "weak": ["ssh-rsa"], "strong": ["ssh-ed25519"]},
        "encryption_algorithms": {"supported": ["aes256-ctr", "aes128-cbc"], "weak": ["aes128-cbc"], "strong": ["aes256-ctr"]},
        "mac_algorithms": {"supported": ["hmac-sha2-256", "hmac-sha1"], "weak": ["hmac-sha1"], "strong": ["hmac-sha2-256"]},
        "host_key": {"fingerprint": "aa:bb:cc", "key_type": "ssh-ed25519", "key_bits": 256},
        "findings": [
            {"type": "weak_kex", "algorithm": "diffie-hellman-group1-sha1", "severity": "medium", "description": "Weak key exchange algorithm supported: diffie-hellman-group1-sha1"},
            {"type": "weak_host_key", "algorithm": "ssh-rsa", "severity": "high", "description": "Weak host key type supported: ssh-rsa"},
        ],
        "error": None,
    }
    output = format_ssh_report_markdown(data)
    assert "# ethscan SSH Security Assessment Report" in output
    assert "example.com" in output
    assert "SSH-2.0-OpenSSH_8.9" in output
    assert "diffie-hellman-group1-sha1" in output
    assert "ssh-rsa" in output
    assert "⚠️" in output
    assert "✓" in output
    assert "Security Findings" in output
    assert "🔴" in output or "🟡" in output


def test_format_ssh_report_markdown_error() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": None,
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [],
        "error": "connection refused",
    }
    output = format_ssh_report_markdown(data)
    assert "connection refused" in output


def test_format_ssh_report_markdown_keeps_partial_data_when_error() -> None:
    """Banner, algorithms, and findings collected before a failure are kept."""
    data = _ssh_result(
        banner="SSH-2.0-OpenSSH_6.6",
        error="Connection error: connection reset by peer",
        findings=[
            {
                "type": "old_ssh_version",
                "algorithm": "OpenSSH_6.6",
                "severity": "high",
                "description": "Old OpenSSH server version detected (6.6; major < 8.4, out of support and may lack security features)",
            }
        ],
    )
    output = format_ssh_report_markdown(data)
    assert "SSH-2.0-OpenSSH_6.6" in output
    assert "Old OpenSSH server version detected" in output
    assert "Connection error: connection reset by peer" in output


def test_run_ssh_offline(monkeypatch: Any) -> None:
    def mock_create_connection(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr("ethscan.ssh.socket.create_connection", mock_create_connection)

    result = run_ssh("nonexistent.invalid.host", port=22, timeout=0.1)
    assert result["host"] == "nonexistent.invalid.host"
    assert result["target"] == "nonexistent.invalid.host"
    assert result["port"] == 22
    assert result["error"] == "Connection refused"
    assert result["banner"] is None


def test_run_ssh_timeout(monkeypatch: Any) -> None:
    def mock_create_connection(*args: Any, **kwargs: Any) -> Any:
        raise socket.timeout("timed out")

    import socket
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", mock_create_connection)

    result = run_ssh("example.com", port=22, timeout=0.1)
    assert result["error"] == "Connection timeout"


def test_paramiko_available_flag() -> None:
    assert isinstance(PARAMIKO_AVAILABLE, bool)


# Need to import struct and socket for some tests

# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_ssh_report_csv_basic() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": "SSH-2.0-OpenSSH_8.9",
        "paramiko_available": False,
        "kex_algorithms": {
            "supported": ["curve25519-sha256", "diffie-hellman-group1-sha1"],
            "weak": ["diffie-hellman-group1-sha1"],
            "strong": ["curve25519-sha256"],
        },
        "host_key_algorithms": {
            "supported": ["ssh-ed25519", "ssh-rsa"],
            "weak": ["ssh-rsa"],
            "strong": ["ssh-ed25519"],
        },
        "encryption_algorithms": {
            "supported": ["aes256-ctr", "aes128-cbc"],
            "weak": ["aes128-cbc"],
            "strong": ["aes256-ctr"],
        },
        "mac_algorithms": {
            "supported": ["hmac-sha2-256", "hmac-sha1"],
            "weak": ["hmac-sha1"],
            "strong": ["hmac-sha2-256"],
        },
        "host_key": {"fingerprint": "aa:bb:cc", "key_type": "ssh-ed25519", "key_bits": 256},
        "findings": [
            {"type": "weak_kex", "algorithm": "diffie-hellman-group1-sha1", "severity": "medium", "description": "Weak key exchange algorithm supported: diffie-hellman-group1-sha1"},
            {"type": "weak_host_key", "algorithm": "ssh-rsa", "severity": "high", "description": "Weak host key type supported: ssh-rsa"},
        ],
        "error": None,
    }
    output = format_ssh_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "type,algorithm,severity,description"
    assert "weak_kex,diffie-hellman-group1-sha1,medium,Weak key exchange algorithm supported: diffie-hellman-group1-sha1" in lines[1]
    assert "weak_host_key,ssh-rsa,high,Weak host key type supported: ssh-rsa" in lines[2]


def test_format_ssh_report_csv_empty() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": None,
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [],
        "error": None,
    }
    output = format_ssh_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "type,algorithm,severity,description"


def test_format_ssh_report_csv_missing_fields() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": None,
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [
            {"type": "weak_kex", "algorithm": "diffie-hellman-group1-sha1"}  # missing severity, description
        ],
        "error": None,
    }
    output = format_ssh_report_csv(data)

    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert "weak_kex,diffie-hellman-group1-sha1,," in lines[1]


def test_format_ssh_report_csv_pipe_escaping() -> None:
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": None,
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [
            {"type": "weak_kex", "algorithm": "pipe|algo", "severity": "high", "description": "pipe|desc"}
        ],
        "error": None,
    }
    output = format_ssh_report_csv(data)

    # With QUOTE_MINIMAL, pipe characters don't require quoting
    assert "pipe|algo" in output
    assert "pipe|desc" in output


def test_format_ssh_report_csv_non_list_findings() -> None:
    """Non-list findings are normalized to an empty list (ssh.py:549)."""
    data = _ssh_result(findings="notalist")
    output = format_ssh_report_csv(data)
    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines == ["type,algorithm,severity,description"]


def test_format_ssh_report_csv_non_dict_findings() -> None:
    """Non-dict finding items are skipped (ssh.py:552)."""
    data = _ssh_result(findings=["not a dict", 42, None, {"type": "x"}])
    output = format_ssh_report_csv(data)
    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "type,algorithm,severity,description"
    assert len(lines) == 2


def test_format_ssh_report_csv_error() -> None:
    """Error branch writes an error row (ssh.py:632-633)."""
    data = _ssh_result(error="boom", findings=[])
    output = format_ssh_report_csv(data)
    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "type,algorithm,severity,description"
    assert lines[1] == "error,,,boom"


def test_format_ssh_report_csv_keeps_findings_when_error() -> None:
    """Findings collected before a failure are not dropped by the CSV formatter."""
    data = _ssh_result(
        error="Connection error: connection reset by peer",
        findings=[
            {
                "type": "old_ssh_version",
                "algorithm": "OpenSSH_6.6",
                "severity": "high",
                "description": "Old OpenSSH server version detected (6.6; major < 8.4, out of support and may lack security features)",
            }
        ],
    )
    output = format_ssh_report_csv(data)
    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "type,algorithm,severity,description"
    assert lines[1] == 'old_ssh_version,OpenSSH_6.6,high,"Old OpenSSH server version detected (6.6; major < 8.4, out of support and may lack security features)"'
    assert lines[2] == "error,,,Connection error: connection reset by peer"


def test_format_ssh_report_csv_sanitizes_formula_finding() -> None:
    """CWE-1236: attacker-controlled finding ``algorithm``/``description`` are CSV-sanitized."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": None,
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [
            {
                "type": "weak_kex",
                "algorithm": "=cmd|' /C calc'!A0",
                "severity": "medium",
                "description": "@SUM(A1:A2)",
            }
        ],
        "error": None,
    }
    output = format_ssh_report_csv(data)
    reader = list(csv.reader(io.StringIO(output)))
    assert reader[0] == ["type", "algorithm", "severity", "description"]
    assert reader[1][1] == "'=cmd|' /C calc'!A0"
    assert reader[1][3] == "'@SUM(A1:A2)"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _kexinit_response(
    kex: list[str] | None = None,
    host_keys: list[str] | None = None,
    ciphers_c2s: list[str] | None = None,
    ciphers_s2c: list[str] | None = None,
    macs_c2s: list[str] | None = None,
    macs_s2c: list[str] | None = None,
    compressions: list[str] | None = None,
    languages: list[str] | None = None,
) -> bytes:
    """Build a valid SSH_MSG_KEXINIT server response (msg_type + cookie + name lists)."""
    cookie = b"\x00" * 16

    def name_list(names: list[str]) -> bytes:
        data = ",".join(names).encode("ascii")
        return struct.pack(">I", len(data)) + data

    payload = b"\x14" + cookie
    payload += name_list(kex or [])
    payload += name_list(host_keys or [])
    payload += name_list(ciphers_c2s or [])
    payload += name_list(ciphers_s2c or [])
    payload += name_list(macs_c2s or [])
    payload += name_list(macs_s2c or [])
    payload += name_list(compressions or ["none"])
    payload += name_list(compressions or ["none"])
    payload += name_list(languages or [""])
    payload += name_list(languages or [""])
    return payload


def _ssh_result(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": "SSH-2.0-OpenSSH_8.9",
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [],
        "error": None,
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# _ssh_banner_exchange
# ---------------------------------------------------------------------------


def test_ssh_banner_exchange_success() -> None:
    sock = MagicMock()
    sock.recv.return_value = b"SSH-2.0-OpenSSH_8.9\r\n"
    assert _ssh_banner_exchange(sock, 5.0) == "SSH-2.0-OpenSSH_8.9"
    sock.settimeout.assert_called_once_with(5.0)


def test_ssh_banner_exchange_non_ssh_prefix() -> None:
    sock = MagicMock()
    sock.recv.return_value = b"HELLO\r\n"
    assert _ssh_banner_exchange(sock, 5.0) is None


def test_ssh_banner_exchange_timeout() -> None:
    sock = MagicMock()
    sock.recv.side_effect = socket.timeout("timed out")
    assert _ssh_banner_exchange(sock, 5.0) is None


def test_ssh_banner_exchange_oserror() -> None:
    sock = MagicMock()
    sock.recv.side_effect = OSError("connection reset")
    assert _ssh_banner_exchange(sock, 5.0) is None


# ---------------------------------------------------------------------------
# _send_kexinit
# ---------------------------------------------------------------------------


def test_send_kexinit_sends_packet() -> None:
    sock = MagicMock()
    _send_kexinit(sock)
    sock.sendall.assert_called_once()
    sent = sock.sendall.call_args[0][0]
    # [4-byte length][SSH_MSG_KEXINIT(0x14)]...
    assert sent[4:5] == b"\x14"
    assert len(sent) > 5 + 16


# ---------------------------------------------------------------------------
# _read_packet
# ---------------------------------------------------------------------------


def test_read_packet_short_length_reply() -> None:
    sock = MagicMock()
    sock.recv.return_value = b"\x00\x00"
    assert _read_packet(sock) is None


def test_read_packet_too_large() -> None:
    sock = MagicMock()
    sock.recv.return_value = struct.pack(">I", 40000)
    assert _read_packet(sock) is None


def test_read_packet_valid() -> None:
    body = b"\x01hello"
    sock = MagicMock()
    sock.recv.side_effect = [struct.pack(">I", len(body)), body]
    assert _read_packet(sock) == b"hello"


def test_read_packet_partial_chunks() -> None:
    body = b"\x00abcdefg"
    sock = MagicMock()
    sock.recv.side_effect = [struct.pack(">I", len(body)), b"\x00ab", b"cdefg"]
    assert _read_packet(sock) == b"abcdefg"


def test_read_packet_empty_chunk() -> None:
    body = b"\x00abcdefg"
    sock = MagicMock()
    sock.recv.side_effect = [struct.pack(">I", len(body)), b"\x00ab", b""]
    assert _read_packet(sock) is None


def test_read_packet_timeout() -> None:
    sock = MagicMock()
    sock.recv.side_effect = socket.timeout("timed out")
    assert _read_packet(sock) is None


def test_read_packet_oserror() -> None:
    sock = MagicMock()
    sock.recv.side_effect = OSError("reset")
    assert _read_packet(sock) is None


def test_read_packet_struct_error() -> None:
    sock = MagicMock()
    def bad_unpack(*args: Any, **kwargs: Any) -> Any:
        raise struct.error("bad length")
    sock.recv.return_value = b"\x00\x00\x00\x01"
    # patch struct.unpack to raise
    import ethscan.ssh as ssh_mod
    orig = ssh_mod.struct.unpack
    try:
        ssh_mod.struct.unpack = bad_unpack
        assert _read_packet(sock) is None
    finally:
        ssh_mod.struct.unpack = orig


def test_read_packet_generic_exception() -> None:
    sock = MagicMock()
    sock.recv.side_effect = RuntimeError("weird error")
    assert _read_packet(sock) is None


# ---------------------------------------------------------------------------
# _parse_kexinit edge cases
# ---------------------------------------------------------------------------


def test_parse_kexinit_too_short() -> None:
    assert _parse_kexinit(b"\x14\x00\x00") == {}


def test_parse_kexinit_truncated_name_length() -> None:
    cookie = b"\x00" * 16
    payload = b"\x14" + cookie + struct.pack(">I", 10)
    assert _parse_kexinit(payload) == {}


def test_parse_kexinit_truncated_length_field() -> None:
    cookie = b"\x00" * 16
    payload = b"\x14" + cookie
    for _ in range(8):
        payload += struct.pack(">I", 0)
    payload += b"\x00\x00"
    result = _parse_kexinit(payload)
    assert len(result) == 8
    assert result["kex_algorithms"] == []


def test_parse_kexinit_rejects_non_bytes() -> None:
    import pytest

    with pytest.raises(ValueError, match="payload must be bytes"):
        _parse_kexinit(cast(Any, "not-bytes"))


# ---------------------------------------------------------------------------
# _get_host_key_info_paramiko / _get_host_key_info_stdlib
# ---------------------------------------------------------------------------


def test_get_host_key_info_paramiko_unavailable(monkeypatch: Any) -> None:
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", False)
    assert _get_host_key_info_paramiko("example.com", 22, 1.0) is None


def test_get_host_key_info_stdlib_returns_none() -> None:
    assert _get_host_key_info_stdlib(MagicMock()) is None


def test_get_host_key_info_paramiko_success(monkeypatch: Any) -> None:
    fake_paramiko = types.ModuleType("paramiko")
    fake_host_key = MagicMock()
    fake_host_key.get_fingerprint.return_value = b"\xde\xad\xbe\xef"
    fake_host_key.get_name.return_value = "ssh-ed25519"
    fake_host_key.get_bits.return_value = 256
    fake_transport = MagicMock()
    fake_transport.get_remote_server_key.return_value = fake_host_key
    fake_paramiko.Transport = lambda sock: fake_transport  # type: ignore[attr-defined]

    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *_a, **_k: fake_sock)
    monkeypatch.setattr("ethscan.ssh.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)

    result = _get_host_key_info_paramiko("example.com", 22, 1.0)
    assert result is not None
    assert result["fingerprint"] == "de:ad:be:ef"
    assert result["key_type"] == "ssh-ed25519"
    assert result["key_bits"] == 256
    fake_transport.close.assert_called_once()
    fake_sock.close.assert_called_once()


def test_get_host_key_info_paramiko_exception(monkeypatch: Any) -> None:
    fake_paramiko = types.ModuleType("paramiko")
    fake_transport = MagicMock()
    fake_transport.start_client.side_effect = Exception("handshake failed")
    fake_paramiko.Transport = lambda sock: fake_transport  # type: ignore[attr-defined]

    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *_a, **_k: fake_sock)
    monkeypatch.setattr("ethscan.ssh.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)

    assert _get_host_key_info_paramiko("example.com", 22, 1.0) is None


def test_get_host_key_info_paramiko_oserror(monkeypatch: Any) -> None:
    fake_paramiko = types.ModuleType("paramiko")
    fake_paramiko.Transport = MagicMock()  # type: ignore[attr-defined]

    def raise_oserror(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("connection refused")

    monkeypatch.setattr("ethscan.ssh.socket.create_connection", raise_oserror)
    monkeypatch.setattr("ethscan.ssh.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)

    assert _get_host_key_info_paramiko("example.com", 22, 1.0) is None


# ---------------------------------------------------------------------------
# run_ssh paths
# ---------------------------------------------------------------------------


def test_run_ssh_success(monkeypatch: Any) -> None:
    response = _kexinit_response(
        kex=["curve25519-sha256", "diffie-hellman-group1-sha1"],
        host_keys=["ssh-ed25519", "ssh-rsa"],
        ciphers_c2s=["aes256-ctr", "aes128-cbc"],
        ciphers_s2c=[],
        macs_c2s=["hmac-sha2-256", "hmac-sha1"],
        macs_s2c=[],
    )
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")
    monkeypatch.setattr("ethscan.ssh._send_kexinit", lambda s: None)
    monkeypatch.setattr("ethscan.ssh._read_packet", lambda s: response)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", False)

    result = run_ssh("example.com", port=22, timeout=1.0)

    assert result["banner"] == "SSH-2.0-OpenSSH_8.9"
    assert result["error"] is None
    assert result["paramiko_available"] is False
    assert "curve25519-sha256" in result["kex_algorithms"]["supported"]
    assert "diffie-hellman-group1-sha1" in result["kex_algorithms"]["weak"]
    assert "ssh-rsa" in result["host_key_algorithms"]["weak"]
    assert "aes128-cbc" in result["encryption_algorithms"]["weak"]
    assert "hmac-sha1" in result["mac_algorithms"]["weak"]
    finding_types = {f["type"] for f in result["findings"]}
    assert {"weak_kex", "weak_host_key", "weak_cipher", "weak_mac"} <= finding_types
    fake_sock.close.assert_called_once()


def test_run_ssh_no_banner(monkeypatch: Any) -> None:
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: None)

    result = run_ssh("example.com", port=22, timeout=1.0)

    assert result["banner"] is None
    assert result["error"] == "No SSH banner received"
    fake_sock.close.assert_called_once()


def test_run_ssh_no_kexinit_response(monkeypatch: Any) -> None:
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")
    monkeypatch.setattr("ethscan.ssh._send_kexinit", lambda s: None)
    monkeypatch.setattr("ethscan.ssh._read_packet", lambda s: None)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", False)

    result = run_ssh("example.com", port=22, timeout=1.0)

    assert result["banner"] == "SSH-2.0-OpenSSH_8.9"
    assert result["error"] is None
    assert result["findings"] == []
    fake_sock.close.assert_called_once()


def test_run_ssh_non_kexinit_response(monkeypatch: Any) -> None:
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")
    monkeypatch.setattr("ethscan.ssh._send_kexinit", lambda s: None)
    monkeypatch.setattr("ethscan.ssh._read_packet", lambda s: b"\x99something")
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", False)

    result = run_ssh("example.com", port=22, timeout=1.0)

    assert result["banner"] == "SSH-2.0-OpenSSH_8.9"
    assert result["error"] is None
    assert result["kex_algorithms"]["supported"] == []
    fake_sock.close.assert_called_once()


def test_run_ssh_oserror(monkeypatch: Any) -> None:
    def mock_create_connection(*args: Any, **kwargs: Any) -> Any:
        raise OSError("network is unreachable")

    monkeypatch.setattr("ethscan.ssh.socket.create_connection", mock_create_connection)

    result = run_ssh("example.com", port=22, timeout=1.0)
    assert result["error"] == "Connection error: network is unreachable"
    assert result["banner"] is None


def test_run_ssh_send_kexinit_oserror(monkeypatch: Any) -> None:
    fake_sock = MagicMock()
    fake_sock.sendall.side_effect = OSError("send failed")
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")

    result = run_ssh("example.com", port=22, timeout=1.0)
    assert result["error"] == "Connection error: send failed"
    fake_sock.close.assert_called_once()


def test_run_ssh_close_swallows_exception(monkeypatch: Any) -> None:
    fake_sock = MagicMock()
    fake_sock.close.side_effect = RuntimeError("close failed")
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: None)

    result = run_ssh("example.com", port=22, timeout=1.0)
    assert result["error"] == "No SSH banner received"
    assert result["banner"] is None
    fake_sock.close.assert_called_once()


def test_run_ssh_paramiko_weak_host_key(monkeypatch: Any) -> None:
    response = _kexinit_response(kex=["curve25519-sha256"], host_keys=["ssh-ed25519"])
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")
    monkeypatch.setattr("ethscan.ssh._send_kexinit", lambda s: None)
    monkeypatch.setattr("ethscan.ssh._read_packet", lambda s: response)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)
    monkeypatch.setattr(
        "ethscan.ssh._get_host_key_info_paramiko",
        lambda host, port, timeout: {
            "fingerprint": "aa:bb:cc",
            "key_type": "ssh-rsa",
            "key_bits": 2048,
        },
    )

    result = run_ssh("example.com", port=22, timeout=1.0)
    assert result["paramiko_available"] is True
    assert result["host_key"] is not None
    assert result["host_key"]["key_type"] == "ssh-rsa"
    assert any(
        f["type"] == "weak_host_key" and f["algorithm"] == "ssh-rsa"
        for f in result["findings"]
    )
    fake_sock.close.assert_called_once()


def test_run_ssh_paramiko_strong_host_key(monkeypatch: Any) -> None:
    response = _kexinit_response(kex=["curve25519-sha256"], host_keys=["ssh-ed25519"])
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")
    monkeypatch.setattr("ethscan.ssh._send_kexinit", lambda s: None)
    monkeypatch.setattr("ethscan.ssh._read_packet", lambda s: response)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)
    monkeypatch.setattr(
        "ethscan.ssh._get_host_key_info_paramiko",
        lambda host, port, timeout: {
            "fingerprint": "aa:bb:cc",
            "key_type": "ssh-ed25519",
            "key_bits": 256,
        },
    )

    result = run_ssh("example.com", port=22, timeout=1.0)
    assert result["host_key"] is not None
    assert result["host_key"]["key_type"] == "ssh-ed25519"
    # Strong host key type must not add a weak_host_key finding.
    assert not any(f["type"] == "weak_host_key" for f in result["findings"])


def test_run_ssh_paramiko_no_host_key(monkeypatch: Any) -> None:
    response = _kexinit_response(kex=["curve25519-sha256"], host_keys=["ssh-ed25519"])
    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh._ssh_banner_exchange", lambda s, t: "SSH-2.0-OpenSSH_8.9")
    monkeypatch.setattr("ethscan.ssh._send_kexinit", lambda s: None)
    monkeypatch.setattr("ethscan.ssh._read_packet", lambda s: response)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)
    monkeypatch.setattr("ethscan.ssh._get_host_key_info_paramiko", lambda host, port, timeout: None)

    result = run_ssh("example.com", port=22, timeout=1.0)
    assert result["host_key"] is None


# ---------------------------------------------------------------------------
# Markdown formatter edge cases
# ---------------------------------------------------------------------------


def test_format_ssh_report_markdown_neutral_algo() -> None:
    data = _ssh_result(
        kex_algorithms={"supported": ["custom-kex"], "weak": [], "strong": []},
        banner="SSH-2.0-test",
        findings=[],
    )
    output = format_ssh_report_markdown(data)
    assert "- custom-kex" in output


def test_format_ssh_report_markdown_no_findings() -> None:
    data = _ssh_result(banner="SSH-2.0-test", findings=[])
    output = format_ssh_report_markdown(data)
    assert "No weak algorithms detected" in output
def test_paramiko_import_success(monkeypatch: Any) -> None:
    """Test paramiko import when available."""
    import sys
    from importlib import reload

    import ethscan.ssh

    # Create a mock paramiko module
    mock_paramiko = types.ModuleType('paramiko')
    _absent = object()
    _original_paramiko = sys.modules.get('paramiko', _absent)
    _original_attr = ethscan.ssh.__dict__.get('paramiko', _absent)
    monkeypatch.setitem(sys.modules, 'paramiko', mock_paramiko)

    try:
        # Reload the ssh module to trigger the import
        reload(ethscan.ssh)
        assert ethscan.ssh.PARAMIKO_AVAILABLE is True
    finally:
        # Restore the original sys.modules entry exactly, then reload back.
        # ethscan.ssh's except branch does not clear ``paramiko``, so a reload
        # against an absent paramiko would leave the mock bound in the module
        # dict; restore the original attribute state explicitly.
        if _original_paramiko is _absent:
            sys.modules.pop('paramiko', None)
        else:
            sys.modules['paramiko'] = cast(Any, _original_paramiko)
        reload(ethscan.ssh)
        if _original_attr is _absent:
            ethscan.ssh.__dict__.pop('paramiko', None)
        else:
            ethscan.ssh.__dict__['paramiko'] = _original_attr


def test_paramiko_import_failure(monkeypatch: Any) -> None:
    """Reload with paramiko unimportable to cover the ImportError fallback."""
    from importlib import reload

    import ethscan.ssh as ssh_mod

    original_paramiko = sys.modules.get("paramiko")
    original_attr = ssh_mod.__dict__.get("paramiko")
    expected_available = original_paramiko is not None
    monkeypatch.setitem(sys.modules, "paramiko", None)

    try:
        reload(ssh_mod)
        assert ssh_mod.PARAMIKO_AVAILABLE is False
    finally:
        if original_paramiko is not None:
            sys.modules["paramiko"] = original_paramiko
        else:
            sys.modules.pop("paramiko", None)
        if original_attr is None:
            ssh_mod.__dict__.pop("paramiko", None)
        reload(ssh_mod)
        assert ssh_mod.PARAMIKO_AVAILABLE is expected_available


def test_paramiko_reload_does_not_pollute_module() -> None:
    """Regression: the reload test above must not leave the mock paramiko
    bound in ethscan.ssh. Run after it."""
    import sys

    import ethscan.ssh as ssh_mod

    assert ssh_mod.PARAMIKO_AVAILABLE is ("paramiko" in sys.modules)
    if "paramiko" in sys.modules:
        assert ssh_mod.paramiko is sys.modules["paramiko"]
    else:
        assert "paramiko" not in ssh_mod.__dict__


def test_get_host_key_info_paramiko_ssh_exception(monkeypatch: Any) -> None:
    """paramiko.SSHException is swallowed by the guard (ssh.py:332-333)."""
    import ethscan.ssh as ssh_mod

    class SSHException(Exception):
        pass

    fake_paramiko = types.ModuleType("paramiko")
    fake_paramiko.SSHException = SSHException  # type: ignore[attr-defined]
    fake_transport = MagicMock()
    fake_transport.start_client.side_effect = SSHException("handshake failed")
    fake_paramiko.Transport = lambda sock: fake_transport  # type: ignore[attr-defined]

    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)

    assert ssh_mod._get_host_key_info_paramiko("example.com", 22, 1.0) is None


def test_get_host_key_info_paramiko_authentication_exception(monkeypatch: Any) -> None:
    """paramiko.AuthenticationException (an SSHException subclass) is swallowed (ssh.py:332-333)."""
    import ethscan.ssh as ssh_mod

    class SSHException(Exception):
        pass

    class AuthenticationException(SSHException):
        pass

    fake_paramiko = types.ModuleType("paramiko")
    fake_paramiko.SSHException = SSHException  # type: ignore[attr-defined]
    fake_paramiko.AuthenticationException = AuthenticationException  # type: ignore[attr-defined]
    fake_transport = MagicMock()
    fake_transport.start_client.side_effect = AuthenticationException("rejected")
    fake_paramiko.Transport = lambda sock: fake_transport  # type: ignore[attr-defined]

    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)

    assert ssh_mod._get_host_key_info_paramiko("example.com", 22, 1.0) is None


def test_get_host_key_info_paramiko_eof_error(monkeypatch: Any) -> None:
    """EOFError from paramiko is swallowed by the guard (ssh.py:332-333)."""
    import ethscan.ssh as ssh_mod

    fake_paramiko = types.ModuleType("paramiko")
    fake_transport = MagicMock()
    fake_transport.start_client.side_effect = EOFError("closed")
    fake_paramiko.Transport = lambda sock: fake_transport  # type: ignore[attr-defined]

    fake_sock = MagicMock()
    monkeypatch.setattr("ethscan.ssh.socket.create_connection", lambda *a, **k: fake_sock)
    monkeypatch.setattr("ethscan.ssh.paramiko", fake_paramiko, raising=False)
    monkeypatch.setattr("ethscan.ssh.PARAMIKO_AVAILABLE", True)

    assert ssh_mod._get_host_key_info_paramiko("example.com", 22, 1.0) is None


from ethscan import ssh


def test_run_ssh_transport_failure_unnamed_type_on_connect_reported(monkeypatch: Any) -> None:
    """Transport failures of unnamed types on connect must not crash run_ssh."""

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise TypeError("hostile")

    monkeypatch.setattr("socket.create_connection", boom)
    result = ssh.run_ssh("127.0.0.1")
    assert result["error"] is not None
    assert "hostile" in result["error"]


def test_run_ssh_transport_failure_unnamed_type_in_recv_reported(monkeypatch: Any) -> None:
    """Transport failures of unnamed types from recv must not crash run_ssh."""

    class DummySock:
        def settimeout(self, timeout: float) -> None:
            pass

        def recv(self, bufsize: int) -> None:
            raise TypeError("hostile")

        def close(self) -> None:
            pass

    monkeypatch.setattr("socket.create_connection", lambda *a, **k: DummySock())
    result = ssh.run_ssh("127.0.0.1")
    assert result["error"] is not None


# ---------------------------------------------------------------------------
# _parse_ssh_banner / _assess_ssh_banner
# ---------------------------------------------------------------------------


def test_parse_ssh_banner_full() -> None:
    parsed = _parse_ssh_banner("SSH-2.0-OpenSSH_8.9 Ubuntu-3ubuntu0.6")
    assert parsed["protocol_version"] == "2.0"
    assert parsed["software_name"] == "OpenSSH"
    assert parsed["software_version"] == "8.9"
    assert parsed["comments"] == "Ubuntu-3ubuntu0.6"


def test_parse_ssh_banner_padded_version() -> None:
    parsed = _parse_ssh_banner("SSH-2.0-OpenSSH_9.3p1")
    assert parsed["software_name"] == "OpenSSH"
    assert parsed["software_version"] == "9.3p1"


def test_parse_ssh_banner_non_openssh() -> None:
    parsed = _parse_ssh_banner("SSH-2.0-libssh_0.9.0")
    assert parsed["software_name"] == "libssh"
    assert parsed["software_version"] == "0.9.0"


def test_parse_ssh_banner_empty() -> None:
    parsed = _parse_ssh_banner("")
    assert parsed["software_name"] is None
    assert parsed["software_version"] is None


def test_parse_ssh_banner_malformed() -> None:
    # A banner with fewer than 4 dash-separated fields cannot be parsed.
    parsed = _parse_ssh_banner("SSH-2.0")
    assert parsed["software_name"] is None
    assert parsed["software_version"] is None


def test_parse_ssh_banner_rejects_non_str() -> None:
    import pytest

    with pytest.raises(ValueError, match="banner must be a string"):
        _parse_ssh_banner(cast(Any, 123))


def test_assess_ssh_banner_old_version() -> None:
    findings = _assess_ssh_banner("SSH-2.0-OpenSSH_7.6p1")
    assert len(findings) == 1
    assert findings[0]["type"] == "old_ssh_version"
    assert findings[0]["severity"] == "high"
    assert "7.6p1" in findings[0]["description"]
    assert "out of support" in findings[0]["description"]


def test_assess_ssh_banner_ancient_version() -> None:
    findings = _assess_ssh_banner("SSH-1.99-OpenSSH_3.4")
    assert len(findings) == 1
    assert findings[0]["severity"] == "high"


def test_assess_ssh_banner_modern_version() -> None:
    findings = _assess_ssh_banner("SSH-2.0-OpenSSH_8.9")
    assert findings == []


def test_assess_ssh_banner_boundary_version() -> None:
    # OpenSSH 8.4 is the cutoff; 8.4 itself is supported.
    assert _assess_ssh_banner("SSH-2.0-OpenSSH_8.4") == []
    # 8.3 is out of support.
    findings = _assess_ssh_banner("SSH-2.0-OpenSSH_8.3")
    assert len(findings) == 1


def test_assess_ssh_banner_non_openssh_ignored() -> None:
    # Non-OpenSSH implementations are not version-flagged.
    assert _assess_ssh_banner("SSH-2.0-libssh_0.5.0") == []


def test_assess_ssh_banner_unparseable_version() -> None:
    assert _assess_ssh_banner("SSH-2.0-OpenSSH_abc") == []


def test_assess_ssh_banner_no_version() -> None:
    assert _assess_ssh_banner("SSH-2.0-") == []


def test_run_ssh_flags_old_banner(monkeypatch: Any) -> None:
    """run_ssh should surface old-version findings in the result dict."""

    class DummySock:
        def __init__(self) -> None:
            self._banner = b"SSH-2.0-OpenSSH_7.4p1\r\n"

        def settimeout(self, _: Any) -> None:
            pass

        def recv(self, bufsize: int) -> bytes:
            if self._banner:
                data, self._banner = self._banner, b""
                return data
            return b""

        def sendall(self, _: Any) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr("socket.create_connection", lambda *a, **k: DummySock())
    result = run_ssh("127.0.0.1")
    assert result["banner"] == "SSH-2.0-OpenSSH_7.4p1"
    types = [f["type"] for f in result["findings"]]
    assert "old_ssh_version" in types


# ---------------------------------------------------------------------------
# Coverage for defensive code paths in formatters and helpers
# ---------------------------------------------------------------------------


def test_ssh_connect_uses_connector() -> None:
    """Cover line 483: _ssh_connect uses provided connector."""
    from ethscan.ssh import _ssh_connect

    def fake_connector(host: str, port: int, timeout: float) -> Any:
        class FakeSock:
            def close(self) -> None:
                pass

        return FakeSock()

    sock = _ssh_connect("example.com", 22, 1.0, connector=fake_connector)
    assert sock is not None
    sock.close()


def test_run_ssh_keeps_banner_findings_when_post_banner_error() -> None:
    """A failure after the banner must not discard the banner assessment."""
    class _PostBannerErrorSock:
        def __init__(self) -> None:
            self._stage = 0

        def settimeout(self, timeout: float) -> None:
            pass

        def recv(self, size: int) -> bytes:
            if self._stage == 0:
                self._stage = 1
                return b"SSH-2.0-OpenSSH_6.6\r\n"
            raise OSError("connection reset by peer")

        def sendall(self, data: bytes) -> None:
            raise OSError("connection reset by peer")

        def close(self) -> None:
            pass

    result = run_ssh(
        "example.com",
        22,
        1.0,
        connector=lambda host, port, timeout: _PostBannerErrorSock(),
    )
    assert result["error"] == "Connection error: connection reset by peer"
    assert any(finding.get("type") == "old_ssh_version" for finding in result["findings"])
    assert "Old OpenSSH" in format_ssh_report_csv(result)
    assert "Old OpenSSH" in format_ssh_report_markdown(result)


def test_normalize_algo_list_non_iterable() -> None:
    """Cover line 629: non-list/tuple value returns empty list."""
    from ethscan.ssh import _normalize_algo_list

    assert _normalize_algo_list("not-a-list") == []
    assert _normalize_algo_list(123) == []
    assert _normalize_algo_list(None) == []
    assert _normalize_algo_list({"key": "value"}) == []


def test_format_ssh_report_json_non_mapping() -> None:
    """Cover line 636: non-Mapping data returns empty JSON object."""
    output = format_ssh_report_json(cast(Any, "not-a-dict"))
    assert output == "{}"
    output = format_ssh_report_json(cast(Any, 123))
    assert output == "{}"
    output = format_ssh_report_json(cast(Any, None))
    assert output == "{}"


def test_format_ssh_report_markdown_non_mapping() -> None:
    """Cover line 643: non-Mapping data is replaced with empty dict."""
    output = format_ssh_report_markdown(cast(Any, "not-a-dict"))
    assert "# ethscan SSH Security Assessment Report" in output
    assert "**Target:** " in output


def test_format_ssh_report_markdown_non_dict_algo_data() -> None:
    """Cover line 664: non-dict algo_data is replaced with empty dict."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": "SSH-2.0-test",
        "paramiko_available": False,
        "kex_algorithms": "not-a-dict",
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [],
        "error": None,
    }
    output = format_ssh_report_markdown(data)
    assert "## Key Exchange Algorithms" in output
    assert "*No algorithms reported*" in output


def test_format_ssh_report_markdown_skips_non_dict_finding() -> None:
    """Cover line 701: non-dict finding is skipped."""
    data = {
        "target": "example.com",
        "host": "example.com",
        "port": 22,
        "timeout": 10.0,
        "banner": "SSH-2.0-test",
        "paramiko_available": False,
        "kex_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key_algorithms": {"supported": [], "weak": [], "strong": []},
        "encryption_algorithms": {"supported": [], "weak": [], "strong": []},
        "mac_algorithms": {"supported": [], "weak": [], "strong": []},
        "host_key": None,
        "findings": [
            {"type": "weak_kex", "algorithm": "test", "severity": "high", "description": "desc"},
            "not-a-dict",
            123,
            None,
        ],
        "error": None,
    }
    output = format_ssh_report_markdown(data)
    assert "## Security Findings" in output
    assert "🔴" in output or "🟡" in output
    assert "desc" in output


def test_format_ssh_report_csv_non_mapping() -> None:
    """Cover line 716: non-Mapping data is replaced with empty dict."""
    output = format_ssh_report_csv(cast(Any, "not-a-dict"))
    lines = [line.rstrip("\r") for line in output.strip().split("\n")]
    assert lines[0] == "type,algorithm,severity,description"
    assert len(lines) == 1
