"""Regression tests for deferred values under ``config --validate``.

``--ports`` and the CIDR options are plain strings, so Click cannot validate
them at parse time; the command bodies check them later. ``config --validate``
must apply those same checks and exit 1, otherwise it reports a config that
its own command refuses with exit 2 as valid.
"""

from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from ethscan import cli


def _prepare(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> Path:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(body)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    return cfg


def _validate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> Result:
    cfg = _prepare(monkeypatch, tmp_path, body)
    return CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg), "--validate", "--format", "json"],
    )


def _run_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str, *args: str
) -> Result:
    cfg = _prepare(monkeypatch, tmp_path, body)
    return CliRunner().invoke(cli.cli, ["--config", str(cfg), *args])


INVALID_CASES = [
    pytest.param(
        "commands:\n  scan:\n    ports: notaport\n",
        "ports",
        "scan",
        "Invalid port number 'notaport'",
        id="scan-ports",
    ),
    pytest.param(
        'commands:\n  scan:\n    ports: ""\n',
        "ports",
        "scan",
        "Empty port token",
        id="scan-empty-ports",
    ),
    pytest.param(
        "commands:\n  report:\n    ports: notaport\n",
        "ports",
        "report",
        "Invalid port number 'notaport'",
        id="report-ports",
    ),
    pytest.param(
        'commands:\n  report:\n    ports: ""\n',
        "ports",
        "report",
        "Empty port token",
        id="report-empty-ports",
    ),
    pytest.param(
        "commands:\n  service:\n    ports: notaport\n",
        "ports",
        "service",
        "Invalid port number 'notaport'",
        id="service-ports",
    ),
    pytest.param(
        "commands:\n  vuln:\n    ports: notaport\n",
        "ports",
        "vuln",
        "Invalid port number 'notaport'",
        id="vuln-ports",
    ),
    pytest.param(
        "commands:\n  cve:\n    ports: notaport\n",
        "ports",
        "cve",
        "Invalid port number 'notaport'",
        id="cve-ports",
    ),
    pytest.param(
        "commands:\n  osdetect:\n    ports: notaport\n",
        "ports",
        "osdetect",
        "Invalid port number 'notaport'",
        id="osdetect-ports",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: notacidr\n",
        "cidr",
        "cidr",
        "does not appear to be an IPv4 or IPv6 network",
        id="cidr-value",
    ),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    diff: notacidr\n",
        "diff",
        "cidr",
        "does not appear to be an IPv4 or IPv6 network",
        id="cidr-diff",
    ),
    pytest.param(
        'commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    diff: ""\n',
        "diff",
        "cidr",
        "Empty CIDR value",
        id="cidr-empty-diff",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: notacidr\n",
        "cidrs_option",
        "radix",
        "does not appear to be an IPv4 or IPv6 network",
        id="radix-cidrs",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    diff_option: notacidr\n",
        "diff_option",
        "radix",
        "does not appear to be an IPv4 or IPv6 network",
        id="radix-diff",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8,2001:db8::/32\n",
        "cidrs_option",
        "radix",
        "Cannot mix IPv4 and IPv6",
        id="radix-mixed-family",
    ),
]


@pytest.mark.parametrize("body,option,command,detail", INVALID_CASES)
def test_validate_flags_deferred_invalid_values(
    body: str,
    option: str,
    command: str,
    detail: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 1, result.output
    assert f"Invalid value for '{option}' for command '{command}'" in result.output
    assert detail in result.output


VALID_CASES = [
    pytest.param(
        "commands:\n  scan:\n    ports: 80,443,8000-9000\n", id="scan-ports-list"
    ),
    pytest.param("commands:\n  scan:\n    ports: common\n", id="scan-ports-common"),
    pytest.param("commands:\n  scan:\n    ports: all\n", id="scan-ports-all"),
    pytest.param("commands:\n  scan:\n    timeout: 5.0\n", id="scan-timeout"),
    pytest.param('commands:\n  service:\n    ports: ""\n', id="service-empty-ports"),
    pytest.param('commands:\n  vuln:\n    ports: ""\n', id="vuln-empty-ports"),
    pytest.param('commands:\n  cve:\n    ports: ""\n', id="cve-empty-ports"),
    pytest.param('commands:\n  osdetect:\n    ports: ""\n', id="osdetect-empty-ports"),
    pytest.param(
        "commands:\n  cidr:\n    cidr: 10.0.0.0/8\n    diff: 10.0.0.0/24\n",
        id="cidr-valid",
    ),
    pytest.param(
        "commands:\n  radix:\n    cidrs_option: 10.0.0.0/8,192.168.1.0/24\n"
        "    diff_option: 10.0.0.0/24\n",
        id="radix-valid",
    ),
    pytest.param(
        'commands:\n  radix:\n    cidrs_option: 10.0.0.0/8\n    diff_option: ""\n',
        id="radix-empty-diff",
    ),
]


@pytest.mark.parametrize("body", VALID_CASES)
def test_validate_accepts_valid_deferred_values(
    body: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


def test_validate_accepts_radix_empty_option_with_cidr_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cidrs = tmp_path / "cidrs.txt"
    cidrs.write_text("10.0.0.0/8\n")
    body = (
        'commands:\n  radix:\n    cidrs_option: ""\n    cidr_file: ' + str(cidrs) + "\n"
    )
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


def test_validate_does_not_flag_validate_command_ports(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    body = "commands:\n  validate:\n    ports: notaport\n"
    result = _validate(monkeypatch, tmp_path, body)
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "body,args",
    [
        pytest.param(
            "commands:\n  scan:\n    ports: notaport\n",
            ("scan", "--target", "127.0.0.1"),
            id="scan-ports",
        ),
        pytest.param(
            "commands:\n  cidr:\n    cidr: notacidr\n",
            ("cidr",),
            id="cidr-value",
        ),
        pytest.param(
            "commands:\n  radix:\n    cidrs_option: notacidr\n",
            ("radix",),
            id="radix-cidrs",
        ),
    ],
)
def test_validate_exit_matches_command_rejection(
    body: str,
    args: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    validate = _validate(monkeypatch, tmp_path, body)
    assert validate.exit_code == 1, validate.output
    command = _run_command(monkeypatch, tmp_path, body, *args)
    assert command.exit_code == 2, command.output
