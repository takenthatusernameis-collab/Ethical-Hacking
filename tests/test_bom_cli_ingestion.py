"""End-to-end BOM regressions for the CLI file-ingestion paths.

The unit-level fix in ``ethscan/fileio.py`` must survive the command
boundary: a leading UTF-8 BOM is a file signature for wordlists, CIDR sets,
and JSON reports, not content. Each test fails against the pre-fix
``read_text``/``read_lines``/``load_json`` behavior.
"""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from ethscan.cli import cli

_BOM = b"\xef\xbb\xbf"


def _runner() -> CliRunner:
    """Return a ``CliRunner`` that captures stderr separately from stdout.

    click 8.1 requires ``mix_stderr=False`` to split the two streams; click
    8.2 removed that argument and always captures stderr separately. Falling
    back to ``CliRunner()`` keeps the suite working on both click lines.
    """
    try:
        return CliRunner(mix_stderr=False)  # type: ignore[call-arg, unused-ignore]
    except TypeError:
        return CliRunner()


def test_radix_accepts_a_bom_prefixed_cidr_file(tmp_path: Path) -> None:
    """A BOM-prefixed CIDR list is ingested as plain CIDRs."""
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_bytes(_BOM + b"10.0.0.0/8\n192.168.1.0/24\n")

    result = _runner().invoke(
        cli,
        ["radix", "--cidr-file", str(cidr_file), "--output-format", "json"],
    )

    assert result.exit_code == 0, result.output
    assert "\ufeff" not in result.output
    assert json.loads(result.output)["cidrs"] == ["10.0.0.0/8", "192.168.1.0/24"]


def test_audit_accepts_a_bom_prefixed_password_file(tmp_path: Path) -> None:
    """A BOM-prefixed password list is audited without a leaked signature."""
    password_file = tmp_path / "passwords.txt"
    password_file.write_bytes(_BOM + "password123\nletmein\n".encode("utf-8"))

    result = _runner().invoke(
        cli,
        ["audit", "--file", str(password_file), "--output-format", "json"],
    )

    assert result.exit_code == 0, result.output
    assert "\ufeff" not in result.output
    audited = json.loads(result.output)["results"]
    assert {entry["password"] for entry in audited} == {"password123", "letmein"}


def test_vuln_accepts_a_bom_prefixed_services_file(tmp_path: Path) -> None:
    """A BOM-prefixed services JSON report is loaded as an object."""
    services_file = tmp_path / "services.json"
    services_file.write_bytes(
        _BOM
        + json.dumps(
            {
                "target": "example.com",
                "host": "example.com",
                "results": [
                    {
                        "port": 21,
                        "banner": "220 ProFTPD 1.3.5 Server (Debian)",
                        "service": "ProFTPD",
                    }
                ],
            }
        ).encode("utf-8")
    )

    result = _runner().invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--services-file",
            str(services_file),
            "--timeout",
            "1.0",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "\ufeff" not in result.output
    assert "CVE-2015-3306" in result.output