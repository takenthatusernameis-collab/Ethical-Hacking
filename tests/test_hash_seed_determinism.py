"""End-to-end regression guard for hash-seed-stable CLI output.

``PYTHONHASHSEED`` changes string hashing. Any unordered collection that leaks
into a report changes JSON/CSV/markdown ordering between processes. The SSH
fix is guarded statically by ``test_no_unordered_set_output.py``; this test
drives the real CLI offline under several hash seeds so a set flowing through a
helper cannot evade that AST check.
"""
from __future__ import annotations

import difflib
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SEEDS = ("0", "1", "2", "3", "4", "12345", "random")
LOCALES = ("C", "C.UTF-8")
TZS = ("UTC", "America/New_York")
VARIANTS = []
for seed in SEEDS:
    for loc in LOCALES:
        for tz in TZS:
            VARIANTS.append((seed, loc, tz))

JWT_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCIsImtpZCI6IjEiLCJ4LWZvbyI6MX0."
    "eyJzdWIiOiIxMjMiLCJuYmYiOjEwMC4wLCJleHAiOjIwMC4wfQ.sig"
)
NESTED_JWT_TOKEN = (
    "eyJhbGciOiJub25lIn0."
    "eyJzdWIiOiIxIjsiLCJuYmYiOlt7ImsiOiJ4In1dLCJhIjoiWiJ9."
)

NMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<nmaprun scanner="nmap" version="7.94" xmloutputversion="1.05" start="1700000000" dur="1.5">
  <host>
    <status state="up" reason="user-set"/>
    <address addr="192.0.2.10" addrtype="ipv4"/>
    <address addr="2001:db8::10" addrtype="ipv6"/>
    <hostnames><hostname name="host1.example.com" type="PTR"/></hostnames>
    <ports>
      <port protocol="tcp" portid="22">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="ssh" product="OpenSSH" version="8.9p1" extrainfo="Ubuntu" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
      <port protocol="tcp" portid="80">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="http" product="nginx" version="1.18.0" extrainfo="" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
      <port protocol="tcp" portid="443">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="https" product="nginx" version="1.18.0" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
      <port protocol="udp" portid="53">
        <state state="open" reason="udp-response" reason_ttl="64"/>
        <service name="domain" product="dnsmasq" version="2.85" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
    </ports>
  </host>
  <host>
    <status state="up" reason="user-set"/>
    <address addr="192.0.2.20" addrtype="ipv4"/>
    <ports>
      <port protocol="tcp" portid="3306">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="mysql" product="MySQL" version="8.0.32" extrainfo="" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
    </ports>
  </host>
  <host>
    <status state="up" reason="user-set"/>
    <address addr="192.0.2.30" addrtype="ipv4"/>
    <ports>
      <port protocol="tcp" portid="21">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="ftp" product="vsftpd" version="2.3.4" extrainfo="" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
      <port protocol="tcp" portid="22">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="ssh" product="OpenSSH" version="8.9p1" extrainfo="Ubuntu" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
    </ports>
  </host>
  <host>
    <status state="up" reason="user-set"/>
    <address addr="192.0.2.40" addrtype="ipv4"/>
    <ports>
      <port protocol="tcp" portid="80">
        <state state="open" reason="syn-ack" reason_ttl="64"/>
        <service name="http" product="Apache" version="2.4.49" extrainfo="" tunnel="none" hostname="" method="probed" conf="10"/>
      </port>
    </ports>
  </host>
</nmaprun>
"""


@dataclass(frozen=True)
class _Fixtures:
    config: Path
    passwords: Path
    nmap: Path


@pytest.fixture
def fixtures(tmp_path: Path) -> _Fixtures:
    config = tmp_path / "ethscan.yaml"
    config.write_text(
        "defaults:\n"
        "  timeout: 2.5\n"
        "  retries: 1\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
        "  ssh:\n"
        "    algorithms: strong\n"
        "unknown_section:\n"
        "  foo: bar\n",
        encoding="utf-8",
    )
    passwords = tmp_path / "passwords.txt"
    passwords.write_text(
        "alice\n"
        "correct-horse\n"
        "Password123!\n"
        "short\n"
        "alice\n"
        "password\n"
        "qwerty\n"
        "pässwörd\n"
        + "a" * 100
        + "\n",
        encoding="utf-8",
    )
    nmap = tmp_path / "scan.xml"
    nmap.write_text(NMAP_XML, encoding="utf-8")
    return _Fixtures(config=config, passwords=passwords, nmap=nmap)


Case = Callable[[_Fixtures], list[str]]

CASES: dict[str, Case] = {
    "hash_pbkdf2": lambda fx: [
        "hash",
        "--password",
        "p@ss w0rd",
        "--password",
        "another",
        "--password",
        "third",
        "--algorithm",
        "sha256",
        "--iterations",
        "1000",
        "--salt",
        "salty",
    ],
    "hash_pepper": lambda fx: [
        "hash",
        "--password",
        "p@ss w0rd",
        "--password",
        "another",
        "--pepper",
        "peppered",
    ],
    "hash_check": lambda fx: [
        "hash",
        "--check",
        "5d41402abc4b2a76b9719d911017c592",
    ],
    "hash_csv": lambda fx: [
        "hash",
        "--password",
        "p@ss w0rd",
        "--password",
        "another",
        "--algorithm",
        "sha256",
        "--output-format",
        "csv",
    ],
    "cidr": lambda fx: [
        "cidr",
        "--cidr",
        "10.0.0.0/8",
        "--contains",
        "10.1.2.3",
        "--diff",
        "10.0.0.0/16",
    ],
    "radix": lambda fx: [
        "radix",
        "--cidrs",
        "10.0.0.0/8,192.168.1.0/24,172.16.0.0/12",
        "--diff",
        "10.1.0.0/16",
    ],
    "radix_no_merge": lambda fx: [
        "radix",
        "--cidrs",
        "10.0.0.0/8,192.168.1.0/24,172.16.0.0/12",
        "--no-merge",
    ],
    "radix_csv": lambda fx: [
        "radix",
        "--cidrs",
        "10.0.0.0/8,192.168.1.0/24,172.16.0.0/12",
        "--output-format",
        "csv",
    ],
    "jwt": lambda fx: ["jwt", "--token", JWT_TOKEN],
    "jwt_nested": lambda fx: ["jwt", "--token", NESTED_JWT_TOKEN],
    "config": lambda fx: [
        "config",
        "--config",
        str(fx.config),
        "--format",
        "json",
    ],
    "config_set": lambda fx: [
        "config",
        "--config",
        str(fx.config),
        "--set",
        "defaults.timeout=3.0",
        "--set",
        "commands.scan.ports=all",
        "--format",
        "json",
    ],
    "validate": lambda fx: [
        "validate",
        "--ports",
        "22,80,443,1000-2000",
        "--cidr",
        "10.0.0.0/24,192.168.1.1/32",
    ],
    "validate_full": lambda fx: ["validate", "--profile", "full"],
    "audit": lambda fx: [
        "audit",
        "--file",
        str(fx.passwords),
        "--output-format",
        "json",
    ],
    "audit_length": lambda fx: [
        "audit",
        "--file",
        str(fx.passwords),
        "--sort",
        "length",
    ],
    "audit_verdict": lambda fx: [
        "audit",
        "--file",
        str(fx.passwords),
        "--sort",
        "verdict",
        "--sort-desc",
    ],
    "audit_csv": lambda fx: [
        "audit",
        "--file",
        str(fx.passwords),
        "--output-format",
        "csv",
    ],
    "audit_salted": lambda fx: [
        "audit",
        "--file",
        str(fx.passwords),
        "--salt",
        "salty",
        "--pepper",
        "peppered",
        "--algorithm",
        "sha256",
    ],
    "nmap_json": lambda fx: ["nmap", "--input-file", str(fx.nmap)],
    "nmap_csv": lambda fx: [
        "nmap",
        "--input-file",
        str(fx.nmap),
        "--output-format",
        "csv",
    ],
    "nmap_markdown": lambda fx: [
        "nmap",
        "--input-file",
        str(fx.nmap),
        "--output-format",
        "markdown",
    ],
    "completion_bash": lambda fx: [
        "completion",
        "bash",
        "--prog-name",
        "ethscan",
    ],
    "completion_zsh": lambda fx: [
        "completion",
        "zsh",
        "--prog-name",
        "ethscan",
    ],
    "completion_fish": lambda fx: [
        "completion",
        "fish",
        "--prog-name",
        "ethscan",
    ],
}


def _run(args: list[str], *, seed: str, locale: str, tz: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = seed
    env["LC_ALL"] = locale
    env["TZ"] = tz
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "ethscan", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize("case_name", sorted(CASES), ids=sorted(CASES))
def test_output_is_hash_seed_stable(case_name: str, fixtures: _Fixtures) -> None:
    args = CASES[case_name](fixtures)
    outputs: list[tuple[int, str, str]] = []
    for seed, loc, tz in VARIANTS:
        proc = _run(args, seed=seed, locale=loc, tz=tz)
        assert proc.returncode == 0, (
            f"{case_name} failed under PYTHONHASHSEED={seed} LC_ALL={loc} TZ={tz}: {proc.stderr}"
        )
        outputs.append((proc.returncode, proc.stdout, proc.stderr))

    baseline = outputs[0]
    for (seed, loc, tz), output in zip(VARIANTS, outputs, strict=True):
        if output == baseline:
            continue
        parts = [f"{case_name} output differs under PYTHONHASHSEED={seed}"]
        if output[0] != baseline[0]:
            parts.append(f"returncode: {baseline[0]} != {output[0]}")
        if output[2] != baseline[2]:
            parts.append(f"stderr differs:\n{baseline[2]!r}\n{output[2]!r}")
        if output[1] != baseline[1]:
            parts.append(
                "\n".join(
                    list(
                        difflib.unified_diff(
                            baseline[1].splitlines(),
                            output[1].splitlines(),
                            "PYTHONHASHSEED=0 LC_ALL=C TZ=UTC",
                            f"PYTHONHASHSEED={seed} LC_ALL={loc} TZ={tz}",
                            lineterm="",
                        )
                    )[:80]
                )
            )
        pytest.fail("\n".join(parts), pytrace=False)