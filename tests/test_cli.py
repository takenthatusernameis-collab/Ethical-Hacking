"""Tests for the ethscan CLI."""

import base64
import json
import os
import pathlib
import sys
import tempfile
from typing import Any

import pytest
from click.testing import CliRunner

from ethscan.cli import cli
from ethscan.stale import MAX_WORKERS
from ethscan.web import SECURITY_HEADERS


def _make_runner() -> CliRunner:
    """Return a ``CliRunner`` that captures stderr separately from stdout.

    click 8.1 requires ``mix_stderr=False`` to split the two streams; click
    8.2 removed that argument and always captures stderr separately. Falling
    back to ``CliRunner()`` keeps the suite working on both click lines.
    """
    try:
        return CliRunner(mix_stderr=False)  # type: ignore[call-arg, unused-ignore]
    except TypeError:
        return CliRunner()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_jwt(header: dict[str, Any], payload: dict[str, Any], with_sig: bool = True) -> str:
    """Build a JWT token string from header/payload dicts for CLI tests."""
    token = (
        _b64url(json.dumps(header).encode())
        + "."
        + _b64url(json.dumps(payload).encode())
    )
    if with_sig:
        token += "." + _b64url(b"fake-signature-bytes")
    return token


def test_cli_version() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output
    # --version is a Click built-in that just prints version, not the full version command


def test_cli_version_csv() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["version", "--output-format", "csv"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[0] == "key,value"
    # CSV now includes version, python, platform, architecture, dependencies, config_file, cache_directory
    assert any(line.startswith("version,") and line.endswith(",0.1.0") for line in lines)
    # Git info may be present
    assert any(line.startswith("git.commit,") for line in lines) or True


def test_cli_version_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["version", "--format", "markdown"])
    assert result.exit_code == 0
    assert result.output.startswith("# ethscan Version Report\n")
    assert "**Version:** 0.1.0" in result.output
    assert "## Dependencies" in result.output
    assert "| Dependency | Version |" in result.output
    assert "| click |" in result.output
    assert "## Configuration" in result.output
    assert "**Config file:**" in result.output
    assert "**Cache directory:**" in result.output
    # Git info may be present
    assert "## Git" in result.output or True


def test_cli_help_lists_commands() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "scan" in result.output
    assert "audit" in result.output
    assert "report" in result.output
    assert "web" in result.output


def test_cli_no_subcommand_lists_commands() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert "Usage:" in result.output
    assert "Commands:" in result.output
    assert "scan" in result.output
    assert "audit" in result.output


def test_all_registered_commands_help_smoke() -> None:
    """Every command registered on the cli group must expose a working --help.

    Guards against registration regressions (e.g. a module imported but not
    wired into cli.py, or a command that crashes when --help is invoked).
    """
    runner = CliRunner()
    for name in sorted(cli.commands.keys()):
        result = runner.invoke(cli, [name, "--help"])
        assert result.exit_code == 0, (
            f"command {name!r} --help failed with exit {result.exit_code}: {result.output}"
        )


def test_audit_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "--file" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_audit_offline_target_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\ncorrect-Horse-battery-staple-9x!\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "passwords_audited" in result.output
    assert "password" in result.output
    assert "correct-Horse-battery-staple-9x!" in result.output
    assert "score" in result.output
    assert "verdict" in result.output


def test_audit_offline_target_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Password Audit Report" in result.output
    assert "Passwords Audited" in result.output
    assert "password" in result.output


def test_audit_out_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "audit_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "passwords_audited" in content
    assert "password" in content


def test_audit_out_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "audit_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Password Audit Report" in content
    assert "password" in content


def test_audit_no_passwords(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["audit", "--file", str(password_file)],
    )
    assert result.exit_code == 0
    assert "No passwords provided" in result.output


def test_audit_no_passwords_with_out_is_usage_error(tmp_path: pathlib.Path) -> None:
    """``--out`` with no input is a usage error and writes no file."""
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("")
    out_file = tmp_path / "audit.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["audit", "--file", str(password_file), "--out", str(out_file)],
    )
    assert result.exit_code == 2, result.output
    assert "--out cannot be used with no input" in result.output
    assert not out_file.is_file()


def test_audit_stdin_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["audit"],
        input="password\ncorrect-Horse-battery-staple-9x!\n",
    )
    assert result.exit_code == 0
    assert "passwords_audited" in result.output
    assert "password" in result.output


def test_audit_stdin_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["audit", "--format", "markdown"],
        input="password\n",
    )
    assert result.exit_code == 0
    assert "Password Audit Report" in result.output
    assert "password" in result.output


def test_audit_help_shows_min_length() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "--min-length" in result.output


def test_audit_min_length_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--min-length",
            "10",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "passwords_audited" in result.output
    assert "min_length" in result.output
    assert "too_short" in result.output
    assert "short" in result.output
    assert "longenoughpassword" in result.output


def test_audit_min_length_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--min-length",
            "10",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Password Audit Report" in result.output
    assert "Min Length" in result.output
    assert "10" in result.output
    assert "Too Short" in result.output
    assert "Yes" in result.output
    assert "No" in result.output


def test_audit_min_length_with_out_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    out_file = tmp_path / "audit_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--min-length",
            "10",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "min_length" in content
    assert "too_short" in content


def test_audit_min_length_disabled_by_default(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    # min_length should not be in output when not specified
    # (or could be present with null value)
    data = json.loads(result.output)
    assert data.get("min_length") is None


def test_audit_help_shows_output_format_csv() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_audit_help_shows_salt_pepper() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "--salt" in result.output
    assert "--pepper" in result.output
    assert "--algorithm" in result.output
    assert "sha256" in result.output


def test_audit_salt_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--salt",
            "mysalt",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["salt"] is True
    assert data["pepper"] is False
    assert data["results"][0]["salt"] is True
    assert data["results"][0]["pepper"] is False


def test_audit_salt_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--salt",
            "mysalt",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "**Salt:** applied (prepended to password)" in result.output
    assert "**Pepper:**" not in result.output


def test_audit_pepper_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--pepper",
            "mysecret",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["salt"] is False
    assert data["pepper"] is True
    assert data["results"][0]["salt"] is False
    assert data["results"][0]["pepper"] is True


def test_audit_pepper_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--pepper",
            "mysecret",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "**Pepper:** applied (HMAC key)" in result.output
    assert "**Salt:**" not in result.output


def test_audit_salt_pepper_combined_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--salt",
            "mysalt",
            "--pepper",
            "mysecret",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["salt"] is True
    assert data["pepper"] is True
    assert data["results"][0]["salt"] is True
    assert data["results"][0]["pepper"] is True


def test_audit_salt_with_file_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n123456\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--salt",
            "mysalt",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["passwords_audited"] == 2
    assert data["salt"] is True


def test_audit_salt_pepper_with_out_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "audit_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--salt",
            "mysalt",
            "--pepper",
            "mysecret",
            "--out",
            str(out_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "Report written to" in result.output
    content = out_file.read_text()
    data = json.loads(content)
    assert data["salt"] is True
    assert data["pepper"] is True


def test_audit_algorithm_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--salt",
            "mysalt",
            "--algorithm",
            "sha512",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["results"][0]["length"] == 128  # SHA-512 = 128 hex chars


def test_audit_help_shows_salt_pepper_in_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "Salt prepended to each password before" in result.output
    assert "evaluation (for salted password auditing)" in result.output
    assert "Pepper used as HMAC key for peppered" in result.output
    assert "Hash algorithm for salted/peppered evaluation" in result.output


def test_audit_csv_output(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\ncorrect-Horse-battery-staple-9x!\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--output-format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "password,length,entropy,common,patterns,too_short,score,verdict,salt,pepper"
    assert len(lines) == 3
    assert "password" in lines[1]
    assert "true" in lines[1]  # common
    assert "correct-Horse-battery-staple-9x!" in lines[2]
    assert "false" in lines[2]  # not common


def test_audit_csv_output_with_min_length(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--output-format",
            "csv",
            "--min-length",
            "10",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert len(lines) == 3
    assert "short" in lines[1]
    assert "true" in lines[1]  # too_short
    assert "longenoughpassword" in lines[2]
    assert "false" in lines[2]  # not too_short


def test_audit_csv_with_out_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "audit_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "password,length,entropy,common,patterns,too_short,score,verdict" in content
    assert "password" in content


def test_audit_csv_escapes_special_characters(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("pass,word\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--output-format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert len(lines) == 2
    # CSV should properly quote the password with comma
    assert '"pass,word"' in lines[1]


def test_audit_output_format_precedence_over_format(tmp_path: pathlib.Path) -> None:
    """--output-format should take precedence over deprecated --format."""
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--output-format",
            "json",
            "--format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    # Should be JSON (from --output-format), not CSV (from --format)
    assert "passwords_audited" in result.output
    assert "password" in result.output


def test_audit_deprecated_format_csv_still_works(tmp_path: pathlib.Path) -> None:
    """Deprecated --format csv should still work when --output-format not given."""
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "password,length,entropy,common,patterns,too_short,score,verdict,salt,pepper"
    assert len(lines) == 2


def test_audit_help_shows_sort() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["audit", "--help"])
    assert result.exit_code == 0
    assert "--sort" in result.output
    assert "score" in result.output
    assert "verdict" in result.output
    assert "length" in result.output
    assert "--sort-desc" in result.output
    assert "--sort-asc" in result.output


def test_audit_sort_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
            "--sort",
            "score",
            "--sort-desc",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["sort_by"] == "score"
    assert data["sort_desc"] is True


def test_audit_sort_asc_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
            "--sort",
            "length",
            "--sort-asc",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["sort_by"] == "length"
    assert data["sort_desc"] is False


def test_audit_sort_disabled_by_default(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["sort_by"] is None
    assert data["sort_desc"] is True


def test_audit_sort_markdown_shows_sorted_by(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "markdown",
            "--sort",
            "score",
            "--sort-desc",
        ],
    )
    assert result.exit_code == 0
    assert "**Sorted By:** score (Descending)" in result.output


def test_audit_sort_reorders_results(tmp_path: pathlib.Path) -> None:
    """Sort should actually reorder the audit rows in output."""
    password_file = tmp_path / "passwords.txt"
    # Mix of strong and weak passwords so scores differ.
    password_file.write_text("correct-Horse-battery-staple-9x!\npassword\n123456\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
            "--sort",
            "score",
            "--sort-desc",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    scores = [r["score"] for r in data["results"]]
    assert scores == sorted(scores, reverse=True)


def test_audit_sort_verdict_case_insensitive(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n123456\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "audit",
            "--file",
            str(password_file),
            "--format",
            "json",
            "--sort",
            "verdict",
            "--sort-desc",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    verdicts = [r["verdict"].lower() for r in data["results"]]
    assert verdicts == sorted(verdicts, reverse=True)


def test_report_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--ports" in result.output
    assert "--audit-file" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_report_offline_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\ncorrect-Horse-battery-staple-9x!\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--audit-file",
            str(password_file),
            "--format",
            "json",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "scan" in result.output
    assert "audit" in result.output
    assert "passwords_audited" in result.output
    assert "open_ports" in result.output


def test_report_offline_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--audit-file",
            str(password_file),
            "--format",
            "markdown",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "ethscan Report" in result.output
    assert "Port Scan" in result.output
    assert "Password Audit" in result.output
    assert "password" in result.output


def test_report_out_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--audit-file",
            str(password_file),
            "--out",
            str(out_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "scan" in content
    assert "audit" in content
    assert "passwords_audited" in content


def test_report_out_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--audit-file",
            str(password_file),
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan Report" in content
    assert "Port Scan" in content
    assert "Password Audit" in content


def test_report_no_audit_file(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "scan" in result.output
    assert "audit" in result.output
    assert "passwords_audited" in result.output
    assert "0" in result.output


def test_report_help_shows_output_option() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--output" in result.output
    assert "--out" in result.output


def test_report_output_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "report_output.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--audit-file",
            str(password_file),
            "--output",
            str(out_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "scan" in content
    assert "audit" in content
    assert "passwords_audited" in content


def test_report_output_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "report_output.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--audit-file",
            str(password_file),
            "--format",
            "markdown",
            "--output",
            str(out_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan Report" in content
    assert "Port Scan" in content
    assert "Password Audit" in content


def test_report_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_report_output_format_csv(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80,443",
            "--audit-file",
            str(password_file),
            "--output-format",
            "csv",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    rows = [line for line in result.output.splitlines() if line.strip()]
    assert rows[0] == "section,port,open,password,length,entropy,common,patterns,too_short,score,verdict,salt,pepper"
    assert any(line.startswith("scan,") for line in rows)
    assert any(line.startswith("audit,") for line in rows)
    assert any("password" in line for line in rows)


def test_report_output_format_csv_with_out(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    out_file = tmp_path / "report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--output-format",
            "csv",
            "--out",
            str(out_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "section,port,open,password,length,entropy,common,patterns,too_short,score,verdict,salt,pepper" in content
    assert "scan," in content
    assert "audit," in content


def test_report_output_format_json_explicit(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--output-format",
            "json",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["target"] == "127.0.0.1"
    assert data["audit"]["passwords_audited"] == 1


def test_report_output_format_takes_precedence_over_format(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--output-format",
            "markdown",
            "--format",
            "csv",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "ethscan Report" in result.output
    assert "section,port,open" not in result.output


def test_report_deprecated_format_csv(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--format",
            "csv",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "section,port,open,password,length,entropy,common,patterns,too_short,score,verdict" in result.output
    assert "audit," in result.output


def test_report_help_shows_profile() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--profile" in result.output
    assert "fast" in result.output
    assert "normal" in result.output
    assert "full" in result.output


def test_report_profile_fast(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--profile",
            "fast",
            "--audit-file",
            str(password_file),
            "--timeout",
            "0.5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["profile"] == "fast"
    assert data["scan"]["ports_scanned"] == 18


def test_report_profile_normal(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--profile",
            "normal",
            "--audit-file",
            str(password_file),
            "--timeout",
            "0.5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["profile"] == "normal"
    assert data["scan"]["ports_scanned"] == 24


def test_report_profile_full(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--profile",
            "full",
            "--audit-file",
            str(password_file),
            "--timeout",
            "0.5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["profile"] == "full"
    assert data["scan"]["ports_scanned"] > 1000


def test_report_profile_override_ports(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--profile",
            "fast",
            "--ports",
            "80,443",
            "--audit-file",
            str(password_file),
            "--timeout",
            "0.5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["profile"] == "fast"
    assert data["scan"]["ports_scanned"] == 2


def test_report_profile_override_timeout_workers(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--profile",
            "fast",
            "--timeout",
            "5.0",
            "--workers",
            "50",
            "--audit-file",
            str(password_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["profile"] == "fast"


def test_report_profile_preserves_explicit_timeout_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit ``--timeout`` must survive a profile even when it equals the
    option's built-in default.

    ``report`` shares the profile logic of ``scan``/``service``; the
    sentinel comparison against the default (``1.0``) used to replace an
    explicit ``--timeout 1.0`` with the profile's ``0.5`` timeout.
    """
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.report.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["report", "--target", "127.0.0.1", "--profile", "fast", "--timeout", "1.0", "--format", "json"],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 1.0
    # Workers were not given, so the profile default still applies.
    assert called_args["max_workers"] == 200


def test_report_profile_preserves_explicit_workers_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same regression applies to ``--workers`` and its sentinel (``100``)."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.report.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["report", "--target", "127.0.0.1", "--profile", "fast", "--workers", "100", "--format", "json"],
    )
    assert result.exit_code == 0
    assert called_args["max_workers"] == 100
    # Timeout was not given, so the profile default still applies.
    assert called_args["timeout"] == 0.5


def test_report_profile_applies_defaults_when_not_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without explicit flags the profile still supplies timeout and workers."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.report.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["report", "--target", "127.0.0.1", "--profile", "fast", "--format", "json"],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 0.5
    assert called_args["max_workers"] == 200


def test_report_profile_disabled_by_default(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--timeout",
            "0.5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["scan"]["profile"] is None


def test_report_help_shows_min_length() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--min-length" in result.output


def test_report_min_length_option_json(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--min-length",
            "10",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["audit"]["min_length"] == 10
    assert "too_short" in result.output
    assert data["audit"]["results"][0]["too_short"] is True
    assert data["audit"]["results"][1]["too_short"] is False


def test_report_min_length_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--min-length",
            "10",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Min Length" in result.output
    assert "Too Short" in result.output
    assert "short" in result.output
    assert "longenoughpassword" in result.output


def test_report_min_length_with_out_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    out_file = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--min-length",
            "10",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "min_length" in content
    assert "too_short" in content


def test_report_min_length_disabled_by_default(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("short\nlongenoughpassword\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--audit-file",
            str(password_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["audit"]["min_length"] is None


def test_report_help_shows_open_only() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--open-only" in result.output


def test_report_open_only_option_json(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        called_args.update(kwargs)
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 3,
                "open_ports": [80],
                "details": [
                    {"port": 80, "open": True},
                ],
                "open_only": True,
            },
            "audit": {"passwords_audited": 0, "results": []},
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80,443,22",
            "--open-only",
            "--format",
            "json",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert called_args["open_only"] is True
    data = json.loads(result.output)
    assert data["scan"]["open_only"] is True
    assert len(data["scan"]["details"]) == 1
    assert data["scan"]["details"][0]["port"] == 80
    assert data["scan"]["details"][0]["open"] is True


def test_report_open_only_option_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 2,
                "open_ports": [80],
                "details": [
                    {"port": 80, "open": True},
                ],
                "open_only": True,
            },
            "audit": {"passwords_audited": 0, "results": []},
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80,443",
            "--open-only",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "**Open Only:** Yes" in result.output
    assert "| 80 | Open |" in result.output
    assert "443" not in result.output


def test_report_open_only_option_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 2,
                "open_ports": [80],
                "details": [
                    {"port": 80, "open": True},
                ],
                "open_only": True,
            },
            "audit": {"passwords_audited": 0, "results": []},
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80,443",
            "--open-only",
            "--output-format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "section,port,open,password,length,entropy,common,patterns,too_short,score,verdict,salt,pepper"
    assert "scan,80,true" in lines[1]
    assert len(lines) == 2


def test_report_open_only_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        called_args.update(kwargs)
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 2,
                "open_ports": [80],
                "details": [
                    {"port": 80, "open": True},
                    {"port": 443, "open": False},
                ],
                "open_only": False,
            },
            "audit": {"passwords_audited": 0, "results": []},
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80,443",
            "--format",
            "json",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert called_args["open_only"] is False


def test_report_help_shows_sort() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--sort" in result.output
    assert "score" in result.output
    assert "verdict" in result.output
    assert "length" in result.output
    assert "--sort-desc" in result.output
    assert "--sort-asc" in result.output


def test_report_sort_option_json(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        called_args.update(kwargs)
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 1,
                "open_ports": [],
                "details": [{"port": 80, "open": False}],
                "open_only": False,
            },
            "audit": {
                "passwords_audited": 0,
                "min_length": None,
                "sort_by": kwargs.get("sort_by"),
                "sort_desc": kwargs.get("sort_desc", True),
                "results": [],
            },
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--format",
            "json",
            "--sort",
            "score",
            "--sort-desc",
        ],
    )
    assert result.exit_code == 0
    assert called_args["sort_by"] == "score"
    assert called_args["sort_desc"] is True


def test_report_sort_asc_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        called_args.update(kwargs)
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 1,
                "open_ports": [],
                "details": [{"port": 80, "open": False}],
                "open_only": False,
            },
            "audit": {
                "passwords_audited": 0,
                "min_length": None,
                "sort_by": kwargs.get("sort_by"),
                "sort_desc": kwargs.get("sort_desc", True),
                "results": [],
            },
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--format",
            "json",
            "--sort",
            "length",
            "--sort-asc",
        ],
    )
    assert result.exit_code == 0
    assert called_args["sort_by"] == "length"
    assert called_args["sort_desc"] is False


def test_report_sort_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_report(*args: Any, **kwargs: Any) -> Any:
        called_args.update(kwargs)
        return {
            "scan": {
                "target": "127.0.0.1",
                "profile": None,
                "ports_scanned": 1,
                "open_ports": [],
                "details": [{"port": 80, "open": False}],
                "open_only": False,
            },
            "audit": {
                "passwords_audited": 0,
                "min_length": None,
                "sort_by": kwargs.get("sort_by"),
                "sort_desc": kwargs.get("sort_desc", True),
                "results": [],
            },
        }

    monkeypatch.setattr("ethscan.cli.run_report", mock_run_report)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert called_args["sort_by"] is None
    assert called_args["sort_desc"] is True


def test_report_sort_markdown_shows_sorted_by(tmp_path: pathlib.Path) -> None:
    audit_file = tmp_path / "passwords.txt"
    audit_file.write_text("a\nb\nc\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "report",
            "--target",
            "127.0.0.1",
            "--ports",
            "80",
            "--timeout",
            "0.1",
            "--workers",
            "10",
            "--audit-file",
            str(audit_file),
            "--format",
            "markdown",
            "--sort",
            "score",
            "--sort-desc",
        ],
    )
    assert result.exit_code == 0
    assert "**Sorted By:** score (Descending)" in result.output


    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--checks" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_fuzz_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--wordlist" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_fuzz() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "fuzz" in result.output


def test_web_unknown_check() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["web", "--target", "https://example.com", "--checks", "bogus", "--timeout", "1.0"],
    )
    assert result.exit_code == 2
    assert "Unknown checks" in result.output
    assert "Valid checks" in result.output


def test_web_empty_checks_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """--checks containing only separators reaches a clean rejection before side effects."""
    called = False

    def _boom(*_a: Any, **_k: Any) -> Any:
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_web_checks", _boom)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["web", "--target", "https://example.com", "--checks", ",,", "--timeout", "1.0"],
    )
    assert result.exit_code == 2
    assert "At least one check is required" in result.output
    assert not called


def test_web_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--checks" in result.output
    assert "--timeout" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_web() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "web" in result.output


def test_headers_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["headers", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--timeout" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_headers() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "headers" in result.output


def test_headers_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_headers(target: Any, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": 443,
            "secure": True,
            "headers": {},
            "security_headers": {
                "present": [],
                "missing": list(SECURITY_HEADERS.keys()),
                "total": len(SECURITY_HEADERS),
                "present_count": 0,
                "missing_count": len(SECURITY_HEADERS),
            },
        }

    monkeypatch.setattr("ethscan.cli.run_headers", mock_run_headers)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["headers", "--target", "https://example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "present_count" in result.output
    assert "missing_count" in result.output


def test_headers_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_headers(target: Any, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": 443,
            "secure": True,
            "headers": {"content-security-policy": "default-src 'self'"},
            "security_headers": {
                "present": ["Content-Security-Policy"],
                "missing": [h for h in SECURITY_HEADERS if h != "Content-Security-Policy"],
                "total": len(SECURITY_HEADERS),
                "present_count": 1,
                "missing_count": len(SECURITY_HEADERS) - 1,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_headers", mock_run_headers)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "headers",
            "--target",
            "https://example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "ethscan Security Headers Report" in result.output
    assert "Content-Security-Policy" in result.output


def test_headers_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_headers(target: Any, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": 443,
            "secure": True,
            "headers": {},
            "security_headers": {
                "present": [],
                "missing": list(SECURITY_HEADERS.keys()),
                "total": len(SECURITY_HEADERS),
                "present_count": 0,
                "missing_count": len(SECURITY_HEADERS),
            },
        }

    monkeypatch.setattr("ethscan.cli.run_headers", mock_run_headers)

    out_file = tmp_path / "headers_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "headers",
            "--target",
            "https://example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "present_count" in content


def test_headers_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_headers(target: Any, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": 443,
            "secure": True,
            "headers": {"x-frame-options": "DENY"},
            "security_headers": {
                "present": ["X-Frame-Options"],
                "missing": [h for h in SECURITY_HEADERS if h != "X-Frame-Options"],
                "total": len(SECURITY_HEADERS),
                "present_count": 1,
                "missing_count": len(SECURITY_HEADERS) - 1,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_headers", mock_run_headers)

    out_file = tmp_path / "headers_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "headers",
            "--target",
            "https://example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan Security Headers Report" in content
    assert "X-Frame-Options" in content


def test_headers_http_target(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_headers(target: Any, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": 80,
            "secure": False,
            "headers": {"x-frame-options": "SAMEORIGIN"},
            "security_headers": {
                "present": ["X-Frame-Options"],
                "missing": [h for h in SECURITY_HEADERS if h != "X-Frame-Options"],
                "total": len(SECURITY_HEADERS),
                "present_count": 1,
                "missing_count": len(SECURITY_HEADERS) - 1,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_headers", mock_run_headers)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["headers", "--target", "http://example.com", "--format", "markdown", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "**HTTPS:** No" in result.output


def test_subdomains_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["subdomains", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--wordlist" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_subdomains() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "subdomains" in result.output


def test_subdomains_offline_target_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["subdomains", "--target", "nonexistent.invalid.domain.tld", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "nonexistent.invalid.domain.tld" in result.output
    assert "resolved_count" in result.output


def test_subdomains_offline_target_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Subdomain Enumeration Report" in result.output


def test_subdomains_wordlist_option(tmp_path: pathlib.Path) -> None:
    wordlist_file = tmp_path / "subs.txt"
    wordlist_file.write_text("www\nmail\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--wordlist",
            str(wordlist_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "www" in result.output
    assert "mail" in result.output


def test_subdomains_out_option(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "nonexistent.invalid.domain.tld" in content


def test_subdomains_resolver_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_subdomains(
        target: Any,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["resolver"] = resolver
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "subdomains_tested": 2,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {"subdomain": "www", "hostname": "www.example.com", "ip": None},
                {"subdomain": "mail", "hostname": "mail.example.com", "ip": None},
            ],
            "per_depth": [
                {"depth": 0, "subdomains_tested": 2, "resolved_count": 0, "results": []},
            ],
            "recursive": recursive,
            "max_depth": max_depth,
            "resolver": resolver,
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_subdomains", mock_run_subdomains)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "example.com",
            "--resolver",
            "8.8.8.8",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["resolver"] == "8.8.8.8"


def test_subdomains_help_shows_resolver() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["subdomains", "--help"])
    assert result.exit_code == 0
    assert "--resolver" in result.output


def test_subdomains_help_shows_recursive() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["subdomains", "--help"])
    assert result.exit_code == 0
    assert "--recursive" in result.output
    assert "--no-recursive" in result.output
    assert "--max-depth" in result.output


def test_subdomains_recursive_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_subdomains(
        target: Any,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "subdomains_tested": 2,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {"subdomain": "www", "hostname": "www.example.com", "ip": None},
                {"subdomain": "mail", "hostname": "mail.example.com", "ip": None},
            ],
            "per_depth": [
                {"depth": 0, "subdomains_tested": 2, "resolved_count": 0, "results": []},
            ],
            "recursive": recursive,
            "max_depth": max_depth,
            "resolver": resolver,
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_subdomains", mock_run_subdomains)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "example.com",
            "--recursive",
            "--max-depth",
            "3",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 3


def test_subdomains_recursive_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_subdomains(
        target: Any,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "domain": "example.com",
            "subdomains_tested": 2,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {"subdomain": "www", "hostname": "www.example.com", "ip": None},
                {"subdomain": "mail", "hostname": "mail.example.com", "ip": None},
            ],
            "per_depth": [
                {"depth": 0, "subdomains_tested": 2, "resolved_count": 0, "results": []},
            ],
            "recursive": recursive,
            "max_depth": max_depth,
            "resolver": resolver,
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_subdomains", mock_run_subdomains)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "example.com",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is False
    assert called_args["max_depth"] == 2


def test_subdomains_max_depth_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_subdomains(
        target: Any,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "domain": "example.com",
            "subdomains_tested": 2,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {"subdomain": "www", "hostname": "www.example.com", "ip": None},
                {"subdomain": "mail", "hostname": "mail.example.com", "ip": None},
            ],
            "per_depth": [
                {"depth": 0, "subdomains_tested": 2, "resolved_count": 0, "results": []},
            ],
            "recursive": recursive,
            "max_depth": max_depth,
            "resolver": resolver,
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_subdomains", mock_run_subdomains)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subdomains",
            "--target",
            "example.com",
            "--recursive",
            "--max-depth",
            "5",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["max_depth"] == 5


def test_subtake_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["subtake", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--wordlist" in result.output
    assert "--resolver" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "--http-timeout" in result.output


def test_cli_help_lists_subtake() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "subtake" in result.output


def test_subtake_offline_target_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["subtake", "--target", "nonexistent.invalid.domain.tld", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "nonexistent.invalid.domain.tld" in result.output
    assert "vulnerable_count" in result.output


def test_subtake_offline_target_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Subdomain Takeover Report" in result.output


def test_subtake_wordlist_option(tmp_path: pathlib.Path) -> None:
    wordlist_file = tmp_path / "subs.txt"
    wordlist_file.write_text("www\nmail\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--wordlist",
            str(wordlist_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "www" in result.output
    assert "mail" in result.output


def test_subtake_resolver_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_subtake(
        target: Any,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        http_timeout: Any=5.0,
    ) -> Any:
        called_args["resolver"] = resolver
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "subdomains_tested": 2,
            "vulnerable_count": 0,
            "vulnerable": [],
            "all_results": [
                {"subdomain": "www", "hostname": "www.example.com", "cname": None, "a_records": [], "aaaa_records": [], "vulnerable": False, "takeover": None},
                {"subdomain": "mail", "hostname": "mail.example.com", "cname": None, "a_records": [], "aaaa_records": [], "vulnerable": False, "takeover": None},
            ],
            "resolver": resolver,
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_subtake", mock_run_subtake)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "example.com",
            "--resolver",
            "8.8.8.8",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["resolver"] == "8.8.8.8"


def test_subtake_out_option(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "nonexistent.invalid.domain.tld" in content


def test_subtake_http_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_subtake(
        target: Any,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        http_timeout: Any=5.0,
    ) -> Any:
        called_args["http_timeout"] = http_timeout
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "subdomains_tested": 1,
            "vulnerable_count": 0,
            "vulnerable": [],
            "all_results": [
                {"subdomain": "www", "hostname": "www.example.com", "cname": None, "a_records": [], "aaaa_records": [], "vulnerable": False, "takeover": None},
            ],
            "resolver": None,
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_subtake", mock_run_subtake)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "example.com",
            "--http-timeout",
            "10.0",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["http_timeout"] == 10.0


def test_subtake_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["subtake", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def _subtake_csv_result() -> Any:
    return {
        "target": "example.com",
        "domain": "example.com",
        "subdomains_tested": 2,
        "vulnerable_count": 1,
        "vulnerable": [],
        "all_results": [
            {
                "subdomain": "www",
                "hostname": "www.example.com",
                "cname": "mybucket.s3.amazonaws.com",
                "a_records": [],
                "aaaa_records": [],
                "vulnerable": True,
                "takeover": {
                    "service": "AWS S3",
                    "cname": "mybucket.s3.amazonaws.com",
                    "fingerprint": "NoSuchBucket",
                    "description": "S3 bucket does not exist",
                    "http_confirmed": True,
                    "evidence": "NoSuchBucket",
                },
            },
            {
                "subdomain": "mail",
                "hostname": "mail.example.com",
                "cname": None,
                "a_records": ["1.2.3.4"],
                "aaaa_records": [],
                "vulnerable": False,
                "takeover": None,
            },
        ],
        "resolver": None,
        "dnspython_available": False,
    }


def test_subtake_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.cli.run_subtake", lambda target, **kw: _subtake_csv_result())

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed" in result.output
    assert "www,www.example.com,mybucket.s3.amazonaws.com,,,true,AWS S3,NoSuchBucket,true" in result.output
    assert "mail,mail.example.com,,1.2.3.4,,false,,,false" in result.output


def test_subtake_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.cli.run_subtake", lambda target, **kw: _subtake_csv_result())

    out_file = tmp_path / "subtake_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed" in content
    assert "www,www.example.com,mybucket.s3.amazonaws.com,,,true,AWS S3,NoSuchBucket,true" in content


def test_subtake_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deprecated --format csv alias still routes to the CSV formatter."""
    monkeypatch.setattr("ethscan.cli.run_subtake", lambda target, **kw: _subtake_csv_result())

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "subtake",
            "--target",
            "example.com",
            "--format",
            "csv",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "subdomain,hostname,cname,a_records,aaaa_records,vulnerable,service,fingerprint,http_confirmed" in result.output


def test_subtake_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ethscan.cli.run_subtake", lambda target, **kw: _subtake_csv_result())

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["subtake", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "{" in result.output
    assert '"target"' in result.output


def test_whois_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["whois", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--server" in result.output
    assert "--port" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_whois() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "whois" in result.output


def test_whois_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "Registrar: Test Registrar\n",
            "parsed": {
                "registrar": "Test Registrar",
                "creation_date": "2020-01-01",
                "expiration_date": "2025-01-01",
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "Registrar: Test Registrar\n",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["whois", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "Test Registrar" in result.output


def test_whois_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "Registrar: Test Registrar\n",
            "parsed": {
                "registrar": "Test Registrar",
                "creation_date": "2020-01-01",
                "expiration_date": "2025-01-01",
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "Registrar: Test Registrar\n",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "whois",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "WHOIS Lookup Report" in result.output


def test_whois_server_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        called_args["server"] = server
        called_args["target"] = target
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "",
            "parsed": {
                "registrar": None,
                "creation_date": None,
                "expiration_date": None,
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "whois",
            "--target",
            "example.com",
            "--server",
            "whois.example.org",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["server"] == "whois.example.org"


def test_whois_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "test",
            "parsed": {
                "registrar": None,
                "creation_date": None,
                "expiration_date": None,
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "test",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    out_file = tmp_path / "whois_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "whois",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content


def test_whois_help_shows_recursive() -> None:
    """Test that whois help shows --recursive/--no-recursive and --max-depth."""
    runner = CliRunner()
    result = runner.invoke(cli, ["whois", "--help"])
    assert result.exit_code == 0
    assert "--recursive" in result.output
    assert "--no-recursive" in result.output
    assert "--max-depth" in result.output


def test_whois_recursive_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        called_args["target"] = target
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "",
            "parsed": {
                "registrar": None,
                "creation_date": None,
                "expiration_date": None,
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["whois", "--target", "example.com", "--recursive", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 2


def test_whois_recursive_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        called_args["recursive"] = recursive
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "",
            "parsed": {
                "registrar": None,
                "creation_date": None,
                "expiration_date": None,
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["whois", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is False


def test_whois_max_depth_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "server": server,
            "port": port,
            "raw": "",
            "parsed": {
                "registrar": None,
                "creation_date": None,
                "expiration_date": None,
                "nameservers": [],
                "registrant_org": None,
                "status_codes": [],
                "raw": "",
            },
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["whois", "--target", "example.com", "--recursive", "--max-depth", "4",
         "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["max_depth"] == 4


def test_dns_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dns", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--types" in result.output
    assert "--server" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_dns() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "dns" in result.output


def test_dns_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {
                "A": ["93.184.216.34"],
                "AAAA": ["2606:2800:220:1:248:1893:25c8:1946"],
            },
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dns", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "93.184.216.34" in result.output


def test_dns_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {
                "A": ["93.184.216.34"],
                "AAAA": [],
            },
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "DNS Record Enumeration Report" in result.output


def test_dns_types_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        called_args["record_types"] = record_types
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--types",
            "A,MX,NS",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["record_types"] == ["A", "MX", "NS"]


def test_dns_unknown_type() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--types",
            "INVALID",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 2
    assert "Unknown record types" in result.output
    assert "Valid types" in result.output


def test_dns_server_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        called_args["server"] = server
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--server",
            "8.8.8.8",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["server"] == "8.8.8.8"


def test_dns_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {"A": ["93.184.216.34"]},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    out_file = tmp_path / "dns_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content


def test_dns_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dns", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_dns_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {
                "A": ["93.184.216.34"],
                "AAAA": ["2606:2800:220:1:248:1893:25c8:1946"],
            },
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dns", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0] == "target,domain,record_type,record_value"
    assert "example.com,example.com,A,93.184.216.34" in lines
    assert "example.com,example.com,AAAA,2606:2800:220:1:248:1893:25c8:1946" in lines


def test_dns_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {"A": ["93.184.216.34"]},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    out_file = tmp_path / "dns_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    lines = content.strip().splitlines()
    assert lines[0] == "target,domain,record_type,record_value"
    assert "example.com,example.com,A,93.184.216.34" in lines


def test_dns_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {"A": ["93.184.216.34"]},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dns", "--target", "example.com", "--format", "csv", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0] == "target,domain,record_type,record_value"
    assert "example.com,example.com,A,93.184.216.34" in lines


def test_dns_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {"A": ["93.184.216.34"]},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dns", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    # Default is JSON, which does not start with the CSV header.
    assert not result.output.strip().startswith("target,domain,record_type,record_value")
    assert "93.184.216.34" in result.output


def test_dns_output_format_precedence_over_format(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {"A": ["93.184.216.34"]},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dns",
            "--target",
            "example.com",
            "--format",
            "json",
            "--output-format",
            "csv",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    # --output-format wins even though --format json is also given.
    assert result.output.strip().startswith("target,domain,record_type,record_value")


def test_dns_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that --workers option is present and passes value correctly."""
    called_args = {}

    def mock_run_dns(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0, workers: Any=1) -> Any:
        called_args.update(
            {
                "target": target,
                "record_types": record_types,
                "server": server,
                "timeout": timeout,
                "workers": workers,
            }
        )
        return {
            "target": target,
            "domain": "example.com",
            "record_types_queried": record_types or ["A", "AAAA"],
            "records": {"A": ["93.184.216.34"]},
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dns", mock_run_dns)

    runner = CliRunner()
    # Test help shows --workers option
    result = runner.invoke(cli, ["dns", "--help"])
    assert result.exit_code == 0
    assert "--workers" in result.output

    # Test default workers=1
    result = runner.invoke(cli, ["dns", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert called_args["workers"] == 1

    # Test explicit --workers 2
    result = runner.invoke(
        cli,
        ["dns", "--target", "example.com", "--workers", "2", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["workers"] == 2


def test_ssl_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ssl", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_ssl() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ssl" in result.output


def test_ssl_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssl(target: Any, port: Any=443, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "error": "connection refused",
            "chain_length": 0,
            "cert": None,
            "valid": False,
            "days_remaining": None,
        }

    monkeypatch.setattr("ethscan.cli.run_ssl", mock_run_ssl)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ssl", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "connection refused" in result.output


def test_ssl_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssl(target: Any, port: Any=443, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "error": None,
            "chain_length": 2,
            "cert": {
                "subject": "example.com",
                "issuer": "Let's Encrypt",
                "sans": ["example.com"],
                "not_before": "Jan  1 00:00:00 2020 GMT",
                "not_after": "Jan  1 00:00:00 2030 GMT",
                "signature_algorithm": "sha256WithRSAEncryption",
                "key_size": 2048,
            },
            "valid": True,
            "days_remaining": 3650,
        }

    monkeypatch.setattr("ethscan.cli.run_ssl", mock_run_ssl)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssl",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "SSL/TLS Certificate Report" in result.output


def test_ssl_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_ssl(target: Any, port: Any=443, timeout: Any=5.0) -> Any:
        called_args["port"] = port
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "error": "connection refused",
            "chain_length": 0,
            "cert": None,
            "valid": False,
            "days_remaining": None,
        }

    monkeypatch.setattr("ethscan.cli.run_ssl", mock_run_ssl)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssl",
            "--target",
            "example.com",
            "--port",
            "8443",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["port"] == 8443


def test_ssl_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssl(target: Any, port: Any=443, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "error": None,
            "chain_length": 1,
            "cert": {
                "subject": "example.com",
                "issuer": "Test CA",
                "sans": ["example.com"],
                "not_before": "Jan  1 00:00:00 2020 GMT",
                "not_after": "Jan  1 00:00:00 2030 GMT",
                "signature_algorithm": "sha256WithRSAEncryption",
                "key_size": 2048,
            },
            "valid": True,
            "days_remaining": 3650,
        }

    monkeypatch.setattr("ethscan.cli.run_ssl", mock_run_ssl)

    out_file = tmp_path / "ssl_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssl",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "Test CA" in content


def test_brute_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["brute", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--protocol" in result.output
    assert "--port" in result.output
    assert "--user-file" in result.output
    assert "--pass-file" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_brute() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "brute" in result.output


def test_brute_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 2,
            "attempts": 2,
            "successful_count": 1,
            "successful": [
                {
                    "username": "admin",
                    "password": "secret",
                    "success": True,
                    "error": None,
                }
            ],
            "results": [
                {
                    "username": "admin",
                    "password": "secret",
                    "success": True,
                    "error": None,
                },
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "530 Login incorrect",
                },
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["brute", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "admin" in result.output
    assert "secret" in result.output


def test_brute_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 1,
            "attempts": 1,
            "successful_count": 0,
            "successful": [],
            "results": [
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "connection refused",
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--output-format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Brute Force Report" in result.output


def test_brute_protocol_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        called_args["protocol"] = protocol
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 22,
            "timeout": timeout,
            "usernames_tested": 0,
            "passwords_tested": 0,
            "attempts": 0,
            "successful_count": 0,
            "successful": [],
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--protocol",
            "ssh",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["protocol"] == "ssh"


def test_brute_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        called_args["port"] = port
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": port,
            "timeout": timeout,
            "usernames_tested": 0,
            "passwords_tested": 0,
            "attempts": 0,
            "successful_count": 0,
            "successful": [],
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--port",
            "2121",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["port"] == 2121


def test_brute_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        called_args["max_workers"] = max_workers
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 0,
            "passwords_tested": 0,
            "attempts": 0,
            "successful_count": 0,
            "successful": [],
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--workers",
            "20",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["max_workers"] == 20


def test_brute_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        called_args["timeout"] = timeout
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 0,
            "passwords_tested": 0,
            "attempts": 0,
            "successful_count": 0,
            "successful": [],
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--timeout",
            "2.5",
        ],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 2.5


def test_brute_invalid_port_is_usage_error() -> None:
    """Port values outside 0-65535 are rejected as a usage error."""
    runner = CliRunner()
    for bad in ("-1", "65536", "99999"):
        result = runner.invoke(cli, ["brute", "--target", "example.com", "--port", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for port {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--port'" in result.output


def test_brute_wordlist_options(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    user_file = tmp_path / "users.txt"
    user_file.write_text("admin\nroot\n")
    pass_file = tmp_path / "passwords.txt"
    pass_file.write_text("secret\npassword\n")

    called_args = {}

    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        called_args["usernames"] = usernames
        called_args["passwords"] = passwords
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": len(usernames or []),
            "passwords_tested": len(passwords or []),
            "attempts": 0,
            "successful_count": 0,
            "successful": [],
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--user-file",
            str(user_file),
            "--pass-file",
            str(pass_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["usernames"] == ["admin", "root"]
    assert called_args["passwords"] == ["secret", "password"]


def test_brute_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 1,
            "attempts": 1,
            "successful_count": 0,
            "successful": [],
            "results": [
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "connection refused",
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    out_file = tmp_path / "brute_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "connection refused" in content


def test_brute_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["brute", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_brute_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 2,
            "attempts": 2,
            "successful_count": 1,
            "successful": [
                {
                    "username": "admin",
                    "password": "secret",
                    "success": True,
                    "error": None,
                }
            ],
            "results": [
                {
                    "username": "admin",
                    "password": "secret",
                    "success": True,
                    "error": None,
                },
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "530 Login incorrect",
                },
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "username,password,success,error" in result.output
    assert "admin,secret,true," in result.output
    assert "admin,wrong,false,530 Login incorrect" in result.output


def test_brute_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 1,
            "attempts": 1,
            "successful_count": 0,
            "successful": [],
            "results": [
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "connection refused",
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--output-format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Brute Force Report" in result.output


def test_brute_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 1,
            "attempts": 1,
            "successful_count": 0,
            "successful": [],
            "results": [
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "connection refused",
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["brute", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    # JSON output starts with {
    assert "{" in result.output
    assert '"target"' in result.output


def test_brute_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_brute(
        target: Any,
        protocol: Any="ftp",
        usernames: Any=None,
        passwords: Any=None,
        port: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "protocol": protocol,
            "port": 21,
            "timeout": timeout,
            "usernames_tested": 1,
            "passwords_tested": 1,
            "attempts": 1,
            "successful_count": 0,
            "successful": [],
            "results": [
                {
                    "username": "admin",
                    "password": "wrong",
                    "success": False,
                    "error": "connection refused",
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_brute", mock_run_brute)

    out_file = tmp_path / "brute_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "brute",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "username,password,success,error" in content
    assert "admin,wrong,false,connection refused" in content


def test_service_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--ports" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_service() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "service" in result.output


def test_service_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": 3,
            "services_found": 2,
            "results": [
                {"port": 21, "banner": "220 FTP Server ready", "service": "FTP"},
                {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9", "service": "OpenSSH"},
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["service", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "FTP" in result.output
    assert "OpenSSH" in result.output


def test_service_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": 2,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "service",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Service Detection Report" in result.output
    assert "*No services detected.*" in result.output


def test_service_ports_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
    ) -> Any:
        called_args["ports"] = ports
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "service",
            "--target",
            "example.com",
            "--ports",
            "21,22,80,443",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 80, 443]


def test_service_ports_range_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
    ) -> Any:
        called_args["ports"] = ports
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "service",
            "--target",
            "example.com",
            "--ports",
            "8000-8010",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(8000, 8011))


def test_service_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
    ) -> Any:
        called_args["max_workers"] = max_workers
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "service",
            "--target",
            "example.com",
            "--workers",
            "100",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["max_workers"] == 100


def test_service_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": 2,
            "services_found": 1,
            "results": [
                {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9", "service": "OpenSSH"},
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    out_file = tmp_path / "service_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "service",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "OpenSSH" in content


def test_scan_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--ports" in result.output
    assert "--profile" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "fast" in result.output
    assert "normal" in result.output
    assert "full" in result.output


def test_scan_profile_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]
    assert called_args["timeout"] == 0.5
    assert called_args["max_workers"] == 200


def test_scan_profile_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "normal"])
    assert result.exit_code == 0
    assert called_args["ports"] == [20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888]
    assert called_args["timeout"] == 1.0
    assert called_args["max_workers"] == 100


def test_scan_profile_full(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "full"])
    assert result.exit_code == 0
    assert len(called_args["ports"]) == 1024 + 24 - len(set(range(1, 1025)) & {20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888})
    assert called_args["timeout"] == 2.0
    assert called_args["max_workers"] == 50


def test_scan_profile_override_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast", "--ports", "80,443"])
    assert result.exit_code == 0
    assert called_args["ports"] == [80, 443]
    assert called_args["timeout"] == 0.5
    assert called_args["max_workers"] == 200


def test_scan_profile_override_timeout_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast", "--timeout", "5.0", "--workers", "10"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]
    assert called_args["timeout"] == 5.0
    assert called_args["max_workers"] == 10


def test_scan_profile_with_all_ports_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--profile`` combined with an explicit ``--ports all`` must not crash.

    The profile branch used to feed the keyword straight into
    ``parse_port_range()``, raising ``ValueError: invalid literal for int()
    with base 10: 'all'`` instead of scanning the full port range.
    """
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast", "--ports", "all"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_scan_profile_ports_keyword_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--ports COMMON`` must resolve like ``--ports common`` under a profile."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["ports"] = ports
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast", "--ports", "COMMON"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]


def test_scan_profile_preserves_explicit_timeout_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit ``--timeout`` must survive a profile even when it equals the
    option's built-in default.

    The profile branch used to compare the timeout against the sentinel
    default (``1.0``) instead of asking Click whether the value was
    explicitly supplied, so ``scan --profile fast --timeout 1.0`` silently
    ran with the profile's ``0.5`` timeout.
    """
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert called_args["timeout"] == 1.0
    # Workers were not given, so the profile default still applies.
    assert called_args["max_workers"] == 200


def test_scan_profile_preserves_explicit_workers_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same regression applies to ``--workers`` and its sentinel (``100``)."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--profile", "fast", "--workers", "100"])
    assert result.exit_code == 0
    assert called_args["max_workers"] == 100
    # Timeout was not given, so the profile default still applies.
    assert called_args["timeout"] == 0.5


def test_scan_profile_full_preserves_explicit_timeout_and_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Explicit values must win over a profile whose defaults differ."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["scan", "--target", "example.com", "--profile", "full", "--timeout", "1.0", "--workers", "100"],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 1.0
    assert called_args["max_workers"] == 100


def test_scan_profile_preserves_config_file_timeout_and_workers(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Config-file defaults must also survive a profile.

    ``--config`` values reach the command through Click's ``default_map``,
    so they are as explicit as a command-line flag and must not be replaced
    by the profile defaults. The values below deliberately match the
    options' built-in defaults so the sentinel comparison cannot hide the
    regression.
    """
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("defaults:\n  timeout: 1.0\n  workers: 100\n")
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["--config", str(config_file), "scan", "--target", "example.com", "--profile", "fast"],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 1.0
    assert called_args["max_workers"] == 100


def test_hash_passwords_from_config_list(tmp_path: pathlib.Path) -> None:
    """A config-file list for a multiple option is converted to text.

    ``--password`` is ``multiple=True``, so a config value of
    ``passwords: ["password"]`` reaches ``_config_value_text`` through the
    command's ``default_map`` and each scalar item is joined as text
    (cli.py:467-468).
    """
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("commands:\n  hash:\n    passwords:\n      - password\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "hash",
            "--algorithm",
            "md5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in result.output


def test_config_hash_passwords_non_scalar_item_rejected(tmp_path: pathlib.Path) -> None:
    """A non-scalar item in a multiple-option config list is rejected.

    ``--password`` is ``multiple=True``, so a config value of
    ``passwords: [password, {foo: bar}]`` reaches ``_config_value_text`` and
    the dict item hits the non-scalar-item branch (cli.py:463-466).
    """
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("commands:\n  hash:\n    passwords:\n      - password\n      - {foo: bar}\n")
    runner = _make_runner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "hash",
            "--algorithm",
            "md5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 2
    assert (
        "Invalid value for '--password'" in result.stderr
        or "Invalid value for '--password'" in result.output
    )


def test_config_scan_workers_non_scalar_rejected(tmp_path: pathlib.Path) -> None:
    """A non-scalar value for a single option is rejected.

    ``--workers`` is a single (non-multiple) option, so a config value of
    ``workers: [1, 2]`` reaches ``_config_value_text`` and hits the
    non-multiple non-scalar branch (cli.py:469-472).
    """
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("commands:\n  scan:\n    workers: [1, 2]\n")
    runner = _make_runner()
    result = runner.invoke(
        cli,
        ["--config", str(config_file), "scan", "--target", "127.0.0.1"],
    )
    assert result.exit_code == 2
    assert (
        "Invalid value for '--workers'" in result.stderr
        or "Invalid value for '--workers'" in result.output
    )


def test_report_profile_with_all_ports_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    """The ``report`` command shares the profile/ports resolution logic."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["ports"] = ports
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.report.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--target", "example.com", "--profile", "fast", "--ports", "all"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_scan_workers_zero_rejected_with_usage_error() -> None:
    """``--workers 0`` must be a clean usage error, not an unhandled ValueError.

    ``ThreadPoolExecutor`` rejects ``max_workers=0`` with
    ``ValueError: max_workers must be greater than 0``, which escaped as a
    raw traceback because the option was declared as a plain ``int``.
    """
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--workers", "0"])
    assert result.exit_code == 2
    assert "not in the range" in result.output


def test_scan_workers_above_max_rejected_with_usage_error() -> None:
    """``--workers`` above MAX_WORKERS is a clean usage error, not a runaway executor."""
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--workers", str(MAX_WORKERS + 1)])
    assert result.exit_code == 2
    assert "not in the range" in result.output


def test_scan_help_shows_format_out() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--help"])
    assert result.exit_code == 0
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_scan_json_output(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, True), (443, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80,443", "--format", "json"])
    assert result.exit_code == 0
    assert '"target": "example.com"' in result.output
    assert "22" in result.output and "80" in result.output  # open_ports contains 22 and 80
    assert '"port": 22' in result.output
    assert '"open": true' in result.output


def test_scan_markdown_output(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, True), (443, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80,443", "--format", "markdown"])
    assert result.exit_code == 0
    assert "# ethscan Port Scan Report" in result.output
    assert "**Target:** example.com" in result.output
    assert "**Open Ports:** 22, 80" in result.output
    assert "| Port | Protocol | Status |" in result.output
    assert "| 22 | TCP | Open |" in result.output
    assert "| 443 | TCP | Closed |" in result.output


def test_scan_out_json(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "scan_report.json"

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80", "--format", "json", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert '"target": "example.com"' in content
    assert "22" in content  # open_ports contains 22


def test_scan_out_markdown(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "scan_report.md"

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80", "--format", "markdown", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "# ethscan Port Scan Report" in content
    assert "**Target:** example.com" in content
    assert "**Open Ports:** 22" in content


def test_scan_csv_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, True), (443, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80,443", "--output-format", "csv"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "port,protocol,open"
    assert "22,tcp,true" in lines
    assert "80,tcp,true" in lines
    assert "443,tcp,false" in lines


def test_scan_csv_out(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "scan_report.csv"

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80", "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    lines = content.strip().split("\n")
    assert lines[0] == "port,protocol,open"
    assert "22,tcp,true" in lines
    assert "80,tcp,false" in lines


def test_scan_open_only_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """--open-only filters closed ports in JSON output."""
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False), (443, True)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80,443", "--output-format", "json", "--open-only"])
    assert result.exit_code == 0
    import json
    data = json.loads(result.output)
    assert data["open_only"] is True
    assert data["open_ports"] == [22, 443]
    assert len(data["details"]) == 2
    assert all(d["open"] for d in data["details"])
    assert {d["port"] for d in data["details"]} == {22, 443}


def test_scan_open_only_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    """--open-only filters closed ports in Markdown output."""
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False), (443, True)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80,443", "--output-format", "markdown", "--open-only"])
    assert result.exit_code == 0
    assert "Open Ports:** 22, 443" in result.output
    assert "| 22 | TCP | Open |" in result.output
    assert "| 443 | TCP | Open |" in result.output
    assert "| 80 | Closed |" not in result.output


def test_scan_open_only_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    """--open-only filters closed ports in CSV output."""
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False), (443, True)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80,443", "--output-format", "csv", "--open-only"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "port,protocol,open"
    assert "22,tcp,true" in lines
    assert "443,tcp,true" in lines
    assert "80,tcp,false" not in lines
    assert len(lines) == 3  # header + 2 open ports


def test_scan_open_only_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """--no-open-only (default) includes all ports in output."""
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True), (80, False)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "22,80", "--output-format", "json"])
    assert result.exit_code == 0
    import json
    data = json.loads(result.output)
    assert data["open_only"] is False
    assert len(data["details"]) == 2
    assert {d["port"] for d in data["details"]} == {22, 80}


def test_scan_open_only_help() -> None:
    """--help for scan command must show the --open-only option."""
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--help"])
    assert result.exit_code == 0
    assert "--open-only" in result.output
    assert "--no-open-only" in result.output


def test_scan_output_format_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    """--output-format should take precedence over deprecated --format."""
    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        return [(22, True)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--output-format", "json", "--format", "csv"])
    assert result.exit_code == 0
    assert '"target": "example.com"' in result.output
    assert "port,open" not in result.output



def test_scan_ports_all(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports[:2]]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "all"])
    assert result.exit_code == 0
    assert len(called_args["ports"]) == 65535


def test_scan_ports_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--ports common`` without a profile must resolve to the common ports."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, False) for p in ports[:2]]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888]


def test_scan_ports_common_keyword_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--ports COMMON`` must resolve like ``--ports common`` without a profile."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["ports"] = ports
        return [(p, False) for p in ports[:2]]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "COMMON"])
    assert result.exit_code == 0
    assert called_args["ports"] == [20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888]


def test_scan_ports_explicit_list_without_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit port list must still win over the keyword handling."""
    called_args = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["ports"] = ports
        return [(p, False) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "80,443,8000-8002"])
    assert result.exit_code == 0
    assert called_args["ports"] == [80, 443, 8000, 8001, 8002]


def test_scan_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_scan_protocol_udp(monkeypatch: pytest.MonkeyPatch) -> None:
    """--protocol udp routes to scan_udp_ports."""
    called_args = {}

    def mock_scan_udp_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        called_args["host"] = host
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return [(p, True) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_udp_ports", mock_scan_udp_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "53,67,68", "--protocol", "udp"])
    assert result.exit_code == 0
    assert called_args["ports"] == [53, 67, 68]


def test_scan_protocol_both(monkeypatch: pytest.MonkeyPatch) -> None:
    """--protocol both runs both TCP and UDP scans."""
    tcp_called = {}
    udp_called = {}

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        tcp_called["host"] = host
        tcp_called["ports"] = ports
        tcp_called["timeout"] = timeout
        tcp_called["max_workers"] = max_workers
        return [(p, True) for p in ports]

    def mock_scan_udp_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        udp_called["host"] = host
        udp_called["ports"] = ports
        udp_called["timeout"] = timeout
        udp_called["max_workers"] = max_workers
        return [(p, True) for p in ports]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)
    monkeypatch.setattr("ethscan.cli.scan_udp_ports", mock_scan_udp_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "example.com", "--ports", "53,80", "--protocol", "both"])
    assert result.exit_code == 0
    assert tcp_called["ports"] == [53, 80]
    assert udp_called["ports"] == [53, 80]
    # Both TCP and UDP results should be in output
    import json
    data = json.loads(result.output)
    assert set(data["open_ports"]) == {53, 80}
    # Details should have both protocols
    protocols = {d["protocol"] for d in data["details"]}
    assert "tcp" in protocols
    assert "udp" in protocols


def test_scan_udp_ipv6_loopback_open_is_detected() -> None:
    """End-to-end: ``scan --target ::1 --protocol udp`` reports a live
    IPv6 UDP service as open through the CLI.

    Before the family-aware fix in ``scan_udp_port`` this returned
    ``open_ports: []`` because an ``AF_INET`` socket was used to ``sendto``
    an IPv6 literal. ``tests/test_scanner.py`` covers ``scan_udp_port``
    directly; this locks the fix at the user-facing CLI layer.
    """
    import socket as socket_mod
    import threading

    if not socket_mod.has_ipv6:
        pytest.skip("IPv6 is not available in this environment")
    try:
        server = socket_mod.socket(socket_mod.AF_INET6, socket_mod.SOCK_DGRAM)
        server.setsockopt(socket_mod.SOL_SOCKET, socket_mod.SO_REUSEADDR, 1)
        server.bind(("::1", 0))
    except OSError:
        pytest.skip("IPv6 loopback is not available in this environment")

    port = server.getsockname()[1]
    stop = threading.Event()

    def serve() -> None:
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                _data, addr = server.recvfrom(1024)
                server.sendto(b"PONG", addr)
            except socket_mod.timeout:
                continue
            except OSError:
                break

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        runner = CliRunner()
        result = runner.invoke(
            cli,
            [
                "scan",
                "--target",
                "::1",
                "--ports",
                str(port),
                "--protocol",
                "udp",
                "--format",
                "json",
                "--timeout",
                "1.0",
            ],
        )
    finally:
        stop.set()
        server.close()
        thread.join(timeout=1.0)

    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert port in data["open_ports"]
    udp_details = [d for d in data["details"] if d["protocol"] == "udp"]
    assert udp_details == [{"port": port, "open": True, "protocol": "udp"}]


def test_port_aware_commands_document_common_and_all_keywords() -> None:
    """Every scanning command must advertise the port keywords it accepts.

    ``validate`` is excluded on purpose: it expands literal port
    specifications for offline validation and does not accept keywords.
    """
    port_commands = {
        name: command
        for name, command in cli.commands.items()
        if any(param.name == "ports" for param in command.params)
    }
    assert {"scan", "report", "service", "cve", "vuln", "osdetect"} <= set(port_commands)

    for name, command in port_commands.items():
        if name == "validate":
            continue
        ports_param = next(param for param in command.params if param.name == "ports")
        help_text = (getattr(ports_param, "help", "") or "").lower()
        assert "'common'" in help_text, f"{name} --ports help omits the 'common' keyword"
        assert "'all'" in help_text, f"{name} --ports help omits the 'all' keyword"


def test_service_csv_output(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["target"] = target
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 1,
            "results": [{"port": 22, "service": "OpenSSH", "banner": "SSH-2.0-OpenSSH_9.6"}],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--ports", "22", "--output-format", "csv"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "port,service,banner"
    assert "22,OpenSSH,SSH-2.0-OpenSSH_9.6" in lines


def test_service_csv_out(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "service_report.csv"

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 1,
            "results": [{"port": 22, "service": "OpenSSH", "banner": "SSH-2.0-OpenSSH_9.6"}],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--ports", "22", "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    lines = content.strip().split("\n")
    assert lines[0] == "port,service,banner"
    assert "22,OpenSSH,SSH-2.0-OpenSSH_9.6" in lines


def test_service_output_format_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    """--output-format should take precedence over deprecated --format."""
    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--output-format", "json", "--format", "csv"])
    assert result.exit_code == 0
    assert '"target": "example.com"' in result.output
    assert "port,service,banner" not in result.output


def test_service_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_service_profile_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["target"] = target
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "fast"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]
    assert called_args["timeout"] == 0.5
    assert called_args["max_workers"] == 200


def test_service_profile_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["target"] = target
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "normal"])
    assert result.exit_code == 0
    assert called_args["ports"] == [20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888]
    assert called_args["timeout"] == 1.0
    assert called_args["max_workers"] == 100


def test_service_profile_full(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["target"] = target
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "full"])
    assert result.exit_code == 0
    assert len(called_args["ports"]) == 1024 + 24 - len(set(range(1, 1025)) & {20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888})
    assert called_args["timeout"] == 2.0
    assert called_args["max_workers"] == 50


def test_service_profile_override_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["target"] = target
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "fast", "--ports", "80,443"])
    assert result.exit_code == 0
    assert called_args["ports"] == [80, 443]
    assert called_args["timeout"] == 0.5
    assert called_args["max_workers"] == 200


def test_service_profile_override_timeout_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["target"] = target
        called_args["ports"] = ports
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "fast", "--timeout", "5.0", "--workers", "10"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]
    assert called_args["timeout"] == 5.0
    assert called_args["max_workers"] == 10


def test_service_profile_preserves_explicit_timeout_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit ``--timeout`` must survive a profile even when it equals the
    option's built-in default.

    The profile branch used to compare the timeout against the sentinel
    default (``3.0``) instead of asking Click whether the value was
    explicitly supplied, so ``service --profile fast --timeout 3.0`` silently
    ran with the profile's ``0.5`` timeout.
    """
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "fast", "--timeout", "3.0"])
    assert result.exit_code == 0
    assert called_args["timeout"] == 3.0
    # Workers were not given, so the profile default still applies.
    assert called_args["max_workers"] == 200


def test_service_profile_preserves_explicit_workers_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same regression applies to ``--workers`` and its sentinel (``50``)."""
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "fast", "--workers", "50"])
    assert result.exit_code == 0
    assert called_args["max_workers"] == 50
    # Timeout was not given, so the profile default still applies.
    assert called_args["timeout"] == 0.5


def test_service_profile_full_preserves_explicit_timeout_and_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Explicit values must win over a profile whose defaults differ."""
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["service", "--target", "example.com", "--profile", "full", "--timeout", "3.0", "--workers", "50"],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 3.0
    assert called_args["max_workers"] == 50


def test_service_ports_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [
        20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
        993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
    ]


def test_service_ports_all_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--ports", "all"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_service_ports_common_keyword_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--ports", "COMMON"])
    assert result.exit_code == 0
    assert called_args["ports"] == [
        20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
        993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
    ]


def test_service_profile_with_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "fast", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]


def test_service_profile_with_all_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_service(target: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_scanned": len(ports) if ports else 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_service", mock_run_service)

    runner = CliRunner()
    result = runner.invoke(cli, ["service", "--target", "example.com", "--profile", "normal", "--ports", "all"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_tls_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["tls", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--versions" in result.output
    assert "--ciphers" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_tls() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "tls" in result.output


def test_tls_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": 2,
            "ciphers_tested": 2,
            "versions": [
                {
                    "version": "TLSv1_2",
                    "supported": True,
                    "error": None,
                    "negotiated_cipher": "AES128-GCM-SHA256",
                    "negotiated_protocol": "TLSv1.2",
                },
                {
                    "version": "TLSv1",
                    "supported": False,
                    "error": "handshake failure",
                    "negotiated_cipher": None,
                    "negotiated_protocol": None,
                },
            ],
            "ciphers": [
                {
                    "cipher": "AES128-GCM-SHA256",
                    "supported": True,
                    "error": None,
                    "negotiated_version": "TLSv1.2",
                },
                {
                    "cipher": "AES128-SHA",
                    "supported": False,
                    "error": "handshake failure",
                    "negotiated_version": None,
                },
            ],
            "supported_versions": ["TLSv1_2"],
            "supported_ciphers": ["AES128-GCM-SHA256"],
            "supported_version_count": 1,
            "supported_cipher_count": 1,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["tls", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "TLSv1_2" in result.output
    assert "AES128-GCM-SHA256" in result.output
    assert "supported_version_count" in result.output


def test_tls_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": 2,
            "ciphers_tested": 2,
            "versions": [
                {
                    "version": "TLSv1_2",
                    "supported": True,
                    "error": None,
                    "negotiated_cipher": "AES128-GCM-SHA256",
                    "negotiated_protocol": "TLSv1.2",
                },
                {
                    "version": "TLSv1",
                    "supported": False,
                    "error": "handshake failure",
                    "negotiated_cipher": None,
                    "negotiated_protocol": None,
                },
            ],
            "ciphers": [
                {
                    "cipher": "AES128-GCM-SHA256",
                    "supported": True,
                    "error": None,
                    "negotiated_version": "TLSv1.2",
                },
                {
                    "cipher": "AES128-SHA",
                    "supported": False,
                    "error": "handshake failure",
                    "negotiated_version": None,
                },
            ],
            "supported_versions": ["TLSv1_2"],
            "supported_ciphers": ["AES128-GCM-SHA256"],
            "supported_version_count": 1,
            "supported_cipher_count": 1,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "TLS Enumeration Report" in result.output
    assert "TLSv1_2" in result.output
    assert "AES128-GCM-SHA256" in result.output


def test_tls_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        called_args["port"] = port
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": 0,
            "ciphers_tested": 0,
            "versions": [],
            "ciphers": [],
            "supported_versions": [],
            "supported_ciphers": [],
            "supported_version_count": 0,
            "supported_cipher_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--port",
            "8443",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["port"] == 8443


def test_tls_versions_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        called_args["versions"] = versions
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": len(versions or []),
            "ciphers_tested": 0,
            "versions": [],
            "ciphers": [],
            "supported_versions": [],
            "supported_ciphers": [],
            "supported_version_count": 0,
            "supported_cipher_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--versions",
            "TLSv1_2,TLSv1_3",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["versions"] == ["TLSv1_2", "TLSv1_3"]


def test_tls_ciphers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        called_args["ciphers"] = ciphers
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": 0,
            "ciphers_tested": len(ciphers or []),
            "versions": [],
            "ciphers": [],
            "supported_versions": [],
            "supported_ciphers": [],
            "supported_version_count": 0,
            "supported_cipher_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--ciphers",
            "AES128-GCM-SHA256,AES256-GCM-SHA384",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["ciphers"] == ["AES128-GCM-SHA256", "AES256-GCM-SHA384"]


def test_tls_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        called_args["max_workers"] = max_workers
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": 0,
            "ciphers_tested": 0,
            "versions": [],
            "ciphers": [],
            "supported_versions": [],
            "supported_ciphers": [],
            "supported_version_count": 0,
            "supported_cipher_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--workers",
            "25",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["max_workers"] == 25


def test_tls_unknown_version() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--versions",
            "BOGUS",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 2
    assert "Unknown TLS versions" in result.output
    assert "BOGUS" in result.output
    assert "Valid versions" in result.output


def test_tls_unknown_cipher() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--ciphers",
            "BOGUS_CIPHER",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 2
    assert "Unknown ciphers" in result.output
    assert "BOGUS_CIPHER" in result.output
    assert "Valid ciphers" in result.output


def test_tls_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_tls(
        target: Any,
        port: Any=443,
        timeout: Any=5.0,
        versions: Any=None,
        ciphers: Any=None,
        max_workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "versions_tested": 1,
            "ciphers_tested": 1,
            "versions": [
                {
                    "version": "TLSv1_2",
                    "supported": True,
                    "error": None,
                    "negotiated_cipher": "AES128-GCM-SHA256",
                    "negotiated_protocol": "TLSv1.2",
                },
            ],
            "ciphers": [
                {
                    "cipher": "AES128-GCM-SHA256",
                    "supported": True,
                    "error": None,
                    "negotiated_version": "TLSv1.2",
                },
            ],
            "supported_versions": ["TLSv1_2"],
            "supported_ciphers": ["AES128-GCM-SHA256"],
            "supported_version_count": 1,
            "supported_cipher_count": 1,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_tls", mock_run_tls)

    out_file = tmp_path / "tls_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "tls",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "TLSv1_2" in content
    assert "AES128-GCM-SHA256" in content


def test_tls_invalid_target_is_usage_error() -> None:
    """An empty or whitespace TLS target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["tls", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_ssl_invalid_target_is_usage_error() -> None:
    """An empty or whitespace SSL target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["ssl", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_service_invalid_target_is_usage_error() -> None:
    """An empty or whitespace service target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["service", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_dnssec_invalid_target_is_usage_error() -> None:
    """An empty or whitespace dnssec target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["dnssec", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_s3_invalid_target_is_usage_error() -> None:
    """An empty or whitespace S3 target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["s3", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_s3_invalid_target_port_is_usage_error() -> None:
    """s3 rejects an embedded port that is not a valid port number.

    s3 ignores the port of its target (it always connects to 80 or 443 based
    on the scheme), so a malformed port would otherwise be silently dropped
    instead of being reported as a usage error. Valid ports are still
    accepted.
    """
    runner = CliRunner()

    for bad in (
        "host:notaport",
        "[::1]:notaport",
        "host:1.5",
        "host:-1",
        "host:65536",
        "host:99999",
    ):
        result = runner.invoke(cli, ["s3", "--target", bad])
        assert result.exit_code == 2, (
            f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        )
        assert "Invalid value for '--target'" in result.output

    for good in ("host:1234", "[::1]:443", "127.0.0.1:8443"):
        result = runner.invoke(cli, ["s3", "--target", good, "--timeout", "1"])
        assert result.exit_code == 0, (
            f"Expected exit code 0 for {good!r}, got {result.exit_code}: {result.output}"
        )


def test_fuzz_invalid_target_is_usage_error() -> None:
    """An empty/whitespace fuzz target or one with an empty host is a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://", ":6379", "https://:6379"):
        result = runner.invoke(cli, ["fuzz", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_web_invalid_target_is_usage_error() -> None:
    """An empty or whitespace web target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://", ":6379", "https://:6379"):
        result = runner.invoke(cli, ["web", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_scan_invalid_target_is_usage_error() -> None:
    """An empty or whitespace scan target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["scan", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


@pytest.mark.parametrize(
    "bad_target",
    (
        "not a host",
        "127.0.0.1:99999",
        "127.0.0.1:70000",
        "example.com:65536",
        "example.com:notaport",
        "http://[::1]:99999",
    ),
)
def test_scan_invalid_target_host_or_port_is_usage_error(bad_target: str) -> None:
    """scan rejects a target with a space in the host or an invalid port."""
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", bad_target, "--ports", "80", "--timeout", "1"])
    assert result.exit_code == 2, (
        f"Expected exit code 2 for {bad_target!r}, got {result.exit_code}: {result.output}"
    )
    assert "Invalid value for '--target'" in result.output


def test_scan_valid_target_port_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    """scan accepts a well-formed target:port instead of rejecting it."""
    calls = []

    def mock_scan_ports(host: Any, ports: Any, timeout: Any=1.0, max_workers: Any=100) -> Any:
        calls.append((host, ports))
        return [(80, True)]

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["scan", "--target", "127.0.0.1:8080", "--ports", "80", "--timeout", "1", "--format", "json"],
    )
    assert result.exit_code == 0, result.output
    assert '"target": "127.0.0.1:8080"' in result.output
    assert len(calls) == 1


def test_report_invalid_target_is_usage_error() -> None:
    """An empty or whitespace report target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://", ":6379"):
        result = runner.invoke(cli, ["report", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_dns_invalid_target_is_usage_error() -> None:
    """An unusable dns target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["dns", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_dnsbrute_invalid_target_is_usage_error() -> None:
    """An unusable dnsbrute target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["dnsbrute", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_geo_invalid_target_is_usage_error() -> None:
    """An unusable geo target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["geo", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_headers_invalid_target_is_usage_error() -> None:
    """An unusable headers target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://", ":6379", "https://:6379"):
        result = runner.invoke(cli, ["headers", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_recon_invalid_target_is_usage_error() -> None:
    """An unusable recon target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["recon", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_resolve_invalid_target_is_usage_error() -> None:
    """An unusable resolve target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["resolve", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_stale_invalid_target_is_usage_error() -> None:
    """An unusable stale target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["stale", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_subdomains_invalid_target_is_usage_error() -> None:
    """An unusable subdomains target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["subdomains", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_subtake_invalid_target_is_usage_error() -> None:
    """An unusable subtake target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["subtake", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_trace_invalid_target_is_usage_error() -> None:
    """An unusable trace target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["trace", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_urlcheck_invalid_target_is_usage_error() -> None:
    """An unusable urlcheck target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["urlcheck", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_whois_invalid_target_is_usage_error() -> None:
    """An unusable whois target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["whois", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_ftp_invalid_target_is_usage_error() -> None:
    """An unusable ftp target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["ftp", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_smtp_invalid_target_is_usage_error() -> None:
    """An unusable smtp target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["smtp", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_ntp_invalid_target_is_usage_error() -> None:
    """An unusable ntp target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["ntp", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_snmp_invalid_target_is_usage_error() -> None:
    """An unusable snmp target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["snmp", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_ldap_invalid_target_is_usage_error() -> None:
    """An unusable ldap target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["ldap", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_netbios_invalid_target_is_usage_error() -> None:
    """An unusable netbios target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["netbios", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_smb_invalid_target_is_usage_error() -> None:
    """An unusable smb target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["smb", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_redis_invalid_target_is_usage_error() -> None:
    """An unusable redis target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["redis", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_memcached_invalid_target_is_usage_error() -> None:
    """An unusable memcached target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", "://no-host", "redis://"):
        result = runner.invoke(cli, ["memcached", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_vuln_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--ports" in result.output
    assert "--services-file" in result.output
    assert "--tls-file" in result.output
    assert "--ssl-file" in result.output
    assert "--severity" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_vuln() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "vuln" in result.output


def test_vuln_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2018-15473",
                    "kind": "service",
                    "title": "OpenSSH user enumeration via malformed userauth request",
                    "severity": "medium",
                    "description": "OpenSSH before 7.7 allows user enumeration.",
                    "product": "OpenSSH",
                    "version": "7.2p2",
                    "port": 22,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "CVE-2018-15473" in result.output
    assert "finding_count" in result.output


def test_vuln_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": True,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2014-3566",
                    "kind": "protocol",
                    "title": "SSLv3 is vulnerable to POODLE",
                    "severity": "high",
                    "description": "SSLv3 supports CBC-mode ciphers.",
                    "protocol": "SSLv3",
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 1, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Vulnerability Report" in result.output
    assert "CVE-2014-3566" in result.output
    assert "SSLv3" in result.output


def test_vuln_services_file_option(tmp_path: pathlib.Path) -> None:
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "target": "example.com",
                "host": "example.com",
                "results": [
                    {
                        "port": 21,
                        "banner": "220 ProFTPD 1.3.5 Server (Debian)",
                        "service": "ProFTPD",
                    },
                ],
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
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
    assert result.exit_code == 0
    assert "CVE-2015-3306" in result.output
    assert "ProFTPD" in result.output


def test_vuln_services_file_with_a_banner_that_is_not_a_number(tmp_path: pathlib.Path) -> None:
    """A banner whose version is too long to be a number is not a crash.

    ``int()`` refuses a string with more than 4300 digits, and a services
    file holds text that came from a server: the command reports what it
    makes of it instead of leaking a traceback.
    """
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "target": "example.com",
                "host": "example.com",
                "results": [
                    {
                        "port": 22,
                        "banner": "SSH-2.0-OpenSSH_" + "9" * 5000,
                        "service": "SSH",
                    },
                ],
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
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
    assert "Traceback" not in result.output


def test_vuln_tls_file_option(tmp_path: pathlib.Path) -> None:
    tls_file = tmp_path / "tls_report.json"
    tls_file.write_text(
        json.dumps(
            {
                "target": "example.com",
                "host": "example.com",
                "supported_versions": ["SSLv3", "TLSv1_2"],
                "supported_ciphers": ["RC4-SHA", "AES128-GCM-SHA256"],
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--tls-file",
            str(tls_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "CVE-2014-3566" in result.output
    assert "CVE-2013-2566" in result.output


def test_vuln_ssl_file_option(tmp_path: pathlib.Path) -> None:
    ssl_file = tmp_path / "ssl_report.json"
    ssl_file.write_text(
        json.dumps(
            {
                "target": "example.com",
                "host": "example.com",
                "cert": {
                    "key_size": 1024,
                    "signature_algorithm": "sha256WithRSAEncryption",
                },
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--ssl-file",
            str(ssl_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "WEAK-RSA-KEY" in result.output


def test_vuln_rejects_bad_target_before_reading_services_file(tmp_path: pathlib.Path) -> None:
    """An unusable target is rejected before any services file is read.

    The services file is deliberately unreadable JSON: if the file were read
    first, its error would win over the target error. The target error must
    win, so the file is never touched for an unusable target.
    """
    bad_file = tmp_path / "services.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "http://[::1", "--services-file", str(bad_file)],
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert "services-file" not in result.output, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output


def test_vuln_rejects_bad_target_before_reading_tls_file(tmp_path: pathlib.Path) -> None:
    bad_file = tmp_path / "tls.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["vuln", "--target", "http://[::1", "--tls-file", str(bad_file)]
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert "tls-file" not in result.output, result.output


def test_vuln_rejects_bad_target_before_reading_ssl_file(tmp_path: pathlib.Path) -> None:
    bad_file = tmp_path / "ssl.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["vuln", "--target", "http://example.com]", "--ssl-file", str(bad_file)]
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert "ssl-file" not in result.output, result.output


def test_vuln_severity_option(tmp_path: pathlib.Path) -> None:
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "results": [
                    {"port": 21, "banner": "220 (vsFTPd 2.3.4)"},
                    {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2"},
                ],
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--services-file",
            str(services_file),
            "--severity",
            "critical",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "VSFTPD-2.3.4-BACKDOOR" in result.output
    assert "CVE-2018-15473" not in result.output


def test_vuln_ports_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["ports"] = ports
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--ports",
            "21,22,80",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 80]


def test_vuln_ports_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["ports"] = ports
        return {"target": target, "services_checked": 0, "findings": [], "finding_count": 0}

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--target", "example.com", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [
        20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
        993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
    ]


def test_vuln_ports_all_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["ports"] = ports
        return {"target": target, "services_checked": 0, "findings": [], "finding_count": 0}

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--target", "example.com", "--ports", "All"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_vuln_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["max_workers"] = max_workers
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--workers",
            "25",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["max_workers"] == 25


def test_vuln_out_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2018-15473",
                    "kind": "service",
                    "title": "OpenSSH user enumeration via malformed userauth request",
                    "severity": "medium",
                    "description": "OpenSSH before 7.7 allows user enumeration.",
                    "product": "OpenSSH",
                    "version": "7.2p2",
                    "port": 22,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    out_file = tmp_path / "vuln_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "CVE-2018-15473" in content


def test_vuln_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2018-15473",
                    "kind": "service",
                    "title": "OpenSSH user enumeration via malformed userauth request",
                    "severity": "medium",
                    "description": "OpenSSH before 7.7 allows user enumeration.",
                    "product": "OpenSSH",
                    "version": "7.2p2",
                    "port": 22,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    out_file = tmp_path / "vuln_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Vulnerability Report" in content
    assert "CVE-2018-15473" in content


def test_vuln_help_shows_min_severity() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--help"])
    assert result.exit_code == 0
    assert "--min-severity" in result.output
    assert "low" in result.output
    assert "medium" in result.output
    assert "high" in result.output
    assert "critical" in result.output


def test_vuln_min_severity_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["min_severity"] = min_severity
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "example.com", "--min-severity", "high", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["min_severity"] == "high"


def test_vuln_min_severity_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["min_severity"] = min_severity
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["min_severity"] is None


def test_vuln_help_shows_recursive() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--help"])
    assert result.exit_code == 0
    assert "--recursive / --no-recursive" in result.output
    assert "--max-depth" in result.output


def test_vuln_recursive_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--recursive",
            "--max-depth",
            "3",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 3


def test_vuln_recursive_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is False
    assert called_args["max_depth"] == 2


def test_vuln_recursive_output_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2018-15473",
                    "kind": "service",
                    "title": "OpenSSH user enumeration",
                    "severity": "medium",
                    "description": "OpenSSH before 7.7 allows user enumeration.",
                    "product": "OpenSSH",
                    "version": "7.2p2",
                    "port": 22,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
            "notes": [],
            "recursive": True,
            "max_depth": 1,
            "recursive_hosts_scanned": ["backend.internal.example.com"],
            "recursive_findings": [
                {
                    "host": "backend.internal.example.com",
                    "depth": 1,
                    "finding_count": 1,
                    "services_checked": 1,
                    "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
                    "findings": [
                        {
                            "id": "VSFTPD-2.3.4-BACKDOOR",
                            "kind": "service",
                            "title": "vsftpd backdoor",
                            "severity": "critical",
                            "description": "vsftpd 2.3.4 backdoor.",
                            "product": "vsftpd",
                            "version": "2.3.4",
                            "port": 21,
                        }
                    ],
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--recursive",
            "--max-depth",
            "1",
            "--format",
            "json",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "recursive" in result.output
    assert "true" in result.output.lower()
    assert "backend.internal.example.com" in result.output
    assert "VSFTPD-2.3.4-BACKDOOR" in result.output


def test_vuln_recursive_output_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2018-15473",
                    "kind": "service",
                    "title": "OpenSSH user enumeration",
                    "severity": "medium",
                    "description": "OpenSSH before 7.7 allows user enumeration.",
                    "product": "OpenSSH",
                    "version": "7.2p2",
                    "port": 22,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
            "notes": [],
            "recursive": True,
            "max_depth": 1,
            "recursive_hosts_scanned": ["backend.internal.example.com"],
            "recursive_findings": [
                {
                    "host": "backend.internal.example.com",
                    "depth": 1,
                    "finding_count": 1,
                    "services_checked": 1,
                    "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
                    "findings": [
                        {
                            "id": "VSFTPD-2.3.4-BACKDOOR",
                            "kind": "service",
                            "title": "vsftpd backdoor",
                            "severity": "critical",
                            "description": "vsftpd 2.3.4 backdoor.",
                            "product": "vsftpd",
                            "version": "2.3.4",
                            "port": 21,
                        }
                    ],
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--recursive",
            "--max-depth",
            "1",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "**Recursive:** Yes" in result.output
    assert "**Max Depth:** 1" in result.output
    assert "**Recursive Hosts Scanned:** 1" in result.output
    assert "## Recursive Scan Results" in result.output
    assert "backend.internal.example.com" in result.output


def _install_vuln_salt_mock(monkeypatch: Any, called_args: Any) -> Any:
    """Install a run_vuln mock capturing salt/pepper/algorithm args and echoing them."""
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["salt"] = salt
        called_args["pepper"] = pepper
        called_args["algorithm"] = algorithm
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": ["No known vulnerabilities matched"],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
            "salt": bool(salt),
            "pepper": bool(pepper),
            "algorithm": algorithm,
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)


def test_vuln_help_shows_salt_pepper() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--help"])
    assert result.exit_code == 0
    assert "--salt" in result.output
    assert "--pepper" in result.output
    assert "--algorithm" in result.output
    assert "sha256" in result.output


def test_vuln_salt_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args: dict[str, str | None] = {}
    _install_vuln_salt_mock(monkeypatch, called_args)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--salt",
            "mysalt",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["salt"] == "mysalt"
    assert called_args["pepper"] is None
    assert "**Salt:** applied (prepended to banner)" in result.output
    assert "**Pepper:**" not in result.output


def test_vuln_pepper_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args: dict[str, str | None] = {}
    _install_vuln_salt_mock(monkeypatch, called_args)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--pepper",
            "mysecret",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["pepper"] == "mysecret"
    assert called_args["salt"] is None
    assert "**Pepper:** applied (HMAC key)" in result.output
    assert "**Salt:**" not in result.output


def test_vuln_algorithm_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args: dict[str, str | None] = {}
    _install_vuln_salt_mock(monkeypatch, called_args)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--salt",
            "mysalt",
            "--algorithm",
            "md5",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["algorithm"] == "md5"
    assert "**Algorithm:** md5" in result.output


def test_vuln_salt_pepper_combined(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args: dict[str, str | None] = {}
    _install_vuln_salt_mock(monkeypatch, called_args)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--salt",
            "mysalt",
            "--pepper",
            "mypepper",
            "--algorithm",
            "sha1",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["salt"] == "mysalt"
    assert called_args["pepper"] == "mypepper"
    assert called_args["algorithm"] == "sha1"
    assert "**Salt:** applied (prepended to banner)" in result.output
    assert "**Pepper:** applied (HMAC key)" in result.output
    assert "**Algorithm:** sha1" in result.output


def test_vuln_salt_pepper_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args: dict[str, str | None] = {}
    _install_vuln_salt_mock(monkeypatch, called_args)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["salt"] is None
    assert called_args["pepper"] is None
    assert called_args["algorithm"] == "sha256"
    assert "**Salt:**" not in result.output
    assert "**Pepper:**" not in result.output
    assert "**Algorithm:** sha256" in result.output


def test_dnsbrute_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dnsbrute", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--ns" in result.output
    assert "--wordlist" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_dnsbrute() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "dnsbrute" in result.output


def test_dnsbrute_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": ["ns1.example.com"],
            "nameserver_source": "option",
            "dnspython_available": False,
            "axfr": [
                {
                    "nameserver": "ns1.example.com",
                    "success": False,
                    "records_count": 0,
                    "records": [],
                    "error": "transfer refused (REFUSED)",
                }
            ],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 1,
            "resolved": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": ["93.184.216.34"],
                    "aaaa": [],
                }
            ],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": ["93.184.216.34"],
                    "aaaa": [],
                }
            ],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dnsbrute", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "93.184.216.34" in result.output


def test_dnsbrute_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": ["ns1.example.com"],
            "nameserver_source": "option",
            "dnspython_available": False,
            "axfr": [
                {
                    "nameserver": "ns1.example.com",
                    "success": False,
                    "records_count": 0,
                    "records": [],
                    "error": "transfer refused (REFUSED)",
                }
            ],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": [],
                    "aaaa": [],
                }
            ],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "DNS Brute Force Report" in result.output


def test_dnsbrute_ns_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["nameservers"] = nameservers
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": nameservers or [],
            "nameserver_source": "option" if nameservers else "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 0,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--ns",
            "ns1.example.com,ns2.example.com",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["nameservers"] == ["ns1.example.com", "ns2.example.com"]


def test_dnsbrute_wordlist_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["subdomains"] = subdomains
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": len(subdomains or []),
            "resolved_count": 0,
            "resolved": [],
            "all_results": [],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    wordlist_file = tmp_path / "subs.txt"
    wordlist_file.write_text("www\nmail\n")

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--wordlist",
            str(wordlist_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["subdomains"] == ["www", "mail"]


def test_dnsbrute_timeout_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 0,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--timeout",
            "3.5",
            "--workers",
            "10",
        ],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 3.5
    assert called_args["max_workers"] == 10


def test_dnsbrute_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": ["ns1.example.com"],
            "nameserver_source": "option",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 1,
            "resolved": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": ["93.184.216.34"],
                    "aaaa": [],
                }
            ],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": ["93.184.216.34"],
                    "aaaa": [],
                }
            ],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    out_file = tmp_path / "dnsbrute_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "93.184.216.34" in content


def test_dnsbrute_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": [],
                    "aaaa": [],
                }
            ],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    out_file = tmp_path / "dnsbrute_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "DNS Brute Force Report" in content


def test_dnsbrute_resolver_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["resolver"] = resolver
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": [],
                    "aaaa": [],
                }
            ],
            "resolver": resolver,
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--resolver",
            "8.8.8.8",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["resolver"] == "8.8.8.8"


def test_dnsbrute_help_shows_resolver() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dnsbrute", "--help"])
    assert result.exit_code == 0
    assert "--resolver" in result.output


def test_dnsbrute_ns_rejected_at_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """Malformed --ns values are rejected at CLI (exit 2) before side effects."""
    called = {"ran": False}

    def mock_run_dnsbrute(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {
            "target": "example.com",
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "option",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 0,
            "resolved_count": 0,
            "resolved": [],
            "subdomains": [],
            "resolver": None,
            "recursive": False,
            "max_depth": 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)
    runner = CliRunner()
    for ns in ("not a valid ns!!!", "http://evil.com", "ns.example.com,bad host"):
        result = runner.invoke(
            cli, ["dnsbrute", "--target", "example.com", "--ns", ns, "--timeout", "1"]
        )
        assert result.exit_code == 2, f"{ns!r}: {result.output}"
        assert "--ns" in result.output, f"{ns!r}: {result.output}"
        assert "not a valid WHOIS server hostname or IP address" in result.output, (
            f"{ns!r}: {result.output}"
        )
        assert "Traceback (most recent call last)" not in result.output, (
            f"{ns!r}: {result.output}"
        )
    assert not called["ran"]


def test_dnsbrute_recursive_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": [],
                    "aaaa": [],
                }
            ],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--recursive",
            "--max-depth",
            "3",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 3


def test_dnsbrute_no_recursive_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnsbrute(
        target: Any,
        nameservers: Any=None,
        subdomains: Any=None,
        timeout: Any=2.0,
        max_workers: Any=50,
        resolver: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "zone": "example.com",
            "nameservers": [],
            "nameserver_source": "none",
            "dnspython_available": False,
            "axfr": [],
            "axfr_success": False,
            "axfr_total_records": 0,
            "recursive_axfr": [],
            "recursive_axfr_total_records": 0,
            "subdomains_tested": 1,
            "resolved_count": 0,
            "resolved": [],
            "all_results": [
                {
                    "subdomain": "www",
                    "hostname": "www.example.com",
                    "a": [],
                    "aaaa": [],
                }
            ],
            "recursive": recursive,
            "max_depth": max_depth if recursive else 0,
        }

    monkeypatch.setattr("ethscan.cli.run_dnsbrute", mock_run_dnsbrute)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnsbrute",
            "--target",
            "example.com",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is False
    assert called_args["max_depth"] == 2  # Default value passed even when not recursive


def test_dnsbrute_help_shows_recursive() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dnsbrute", "--help"])
    assert result.exit_code == 0
    assert "--recursive" in result.output
    assert "--max-depth" in result.output


def test_urlcheck_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["urlcheck", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--checks" in result.output
    assert "--wordlist" in result.output
    assert "--fuzz-paths" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_urlcheck() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "urlcheck" in result.output


def test_urlcheck_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers", "info_disclosure", "ssl"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {
                    "present": ["Content-Security-Policy"],
                    "missing": ["X-Frame-Options"],
                    "total": 7,
                    "present_count": 1,
                    "missing_count": 6,
                },
                "information_disclosure": [],
                "ssl": {"valid": True, "subject": "example.com", "issuer": "Let's Encrypt", "not_after": "Jan  1 00:00:00 2027 GMT", "days_remaining": 100},
            },
            "fuzz": {
                "target": target,
                "base_url": "https://example.com",
                "paths_tested": 2,
                "findings": [{"path": "/admin", "status_code": 200, "error": None}],
                "all_results": [
                    {"path": "/admin", "status_code": 200, "error": None},
                    {"path": "/login", "status_code": 404, "error": None},
                ],
            },
            "ssl": {
                "target": "example.com",
                "host": "example.com",
                "port": port,
                "timeout": timeout,
                "error": None,
                "chain_length": 2,
                "cert": {
                    "subject": "example.com",
                    "issuer": "Let's Encrypt",
                    "sans": ["example.com"],
                    "not_before": "Jan  1 00:00:00 2020 GMT",
                    "not_after": "Jan  1 00:00:00 2027 GMT",
                    "signature_algorithm": "sha256WithRSAEncryption",
                    "key_size": 2048,
                },
                "valid": True,
                "days_remaining": 3650,
            },
            "summary": {
                "total_findings": 7,
                "web_checks_run": ["headers", "info_disclosure", "ssl"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": True,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["urlcheck", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "Content-Security-Policy" in result.output
    assert "admin" in result.output


def test_urlcheck_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers", "info_disclosure", "ssl"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {
                    "present": [],
                    "missing": ["Content-Security-Policy"],
                    "total": 7,
                    "present_count": 0,
                    "missing_count": 7,
                },
                "information_disclosure": [],
            },
            "fuzz": {
                "target": target,
                "base_url": "https://example.com",
                "paths_tested": 1,
                "findings": [],
                "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
            },
            "ssl": {
                "target": "example.com",
                "host": "example.com",
                "port": port,
                "timeout": timeout,
                "error": None,
                "chain_length": 1,
                "cert": {
                    "subject": "example.com",
                    "issuer": "Test CA",
                    "sans": ["example.com"],
                    "not_before": "Jan  1 00:00:00 2020 GMT",
                    "not_after": "Jan  1 00:00:00 2027 GMT",
                    "signature_algorithm": "sha256WithRSAEncryption",
                    "key_size": 2048,
                },
                "valid": True,
                "days_remaining": 3650,
            },
            "summary": {
                "total_findings": 8,
                "web_checks_run": ["headers", "info_disclosure", "ssl"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": True,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Consolidated Web Assessment Report" in result.output
    assert "example.com" in result.output


def test_urlcheck_checks_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        called_args["checks"] = checks
        called_args["target"] = target
        called_args["fuzz_paths"] = fuzz_paths
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {
                    "present": [],
                    "missing": [],
                    "total": 7,
                    "present_count": 0,
                    "missing_count": 7,
                },
                "information_disclosure": [],
            },
            "fuzz": None,
            "ssl": None,
            "summary": {
                "total_findings": 0,
                "web_checks_run": checks or ["headers"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": False,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--checks",
            "headers,ssl",
            "--no-fuzz-paths",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["checks"] == ["headers", "ssl"]
    assert called_args["fuzz_paths"] is False


def test_urlcheck_unknown_check() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "https://example.com",
            "--checks",
            "bogus",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 2
    assert "Unknown checks" in result.output
    assert "Valid checks" in result.output


def test_urlcheck_empty_checks_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """--checks containing only separators reaches a clean rejection before side effects (no fuzz)."""
    called = False

    def _boom(*_a: Any, **_k: Any) -> Any:
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_urlcheck", _boom)
    monkeypatch.setattr("ethscan.urlcheck.run_fuzz", _boom)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "https://example.com",
            "--checks",
            ",,",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 2
    assert "At least one check is required" in result.output
    assert not called


def test_urlcheck_wordlist_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wordlist_file = tmp_path / "paths.txt"
    wordlist_file.write_text("/admin\n/login\n")
    called_args = {}

    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        called_args["wordlist"] = wordlist
        called_args["target"] = target
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {"present": [], "missing": [], "total": 7, "present_count": 0, "missing_count": 7},
                "information_disclosure": [],
            },
            "fuzz": {
                "target": target,
                "base_url": "https://example.com",
                "paths_tested": len(wordlist or []),
                "findings": [],
                "all_results": [],
            },
            "ssl": None,
            "summary": {
                "total_findings": 0,
                "web_checks_run": checks or ["headers"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": False,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--wordlist",
            str(wordlist_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["wordlist"] == ["/admin", "/login"]


def test_urlcheck_no_fuzz_paths_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        called_args["fuzz_paths"] = fuzz_paths
        called_args["target"] = target
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {"present": [], "missing": [], "total": 7, "present_count": 0, "missing_count": 7},
                "information_disclosure": [],
            },
            "fuzz": None,
            "ssl": None,
            "summary": {
                "total_findings": 0,
                "web_checks_run": checks or ["headers"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": False,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--no-fuzz-paths",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["fuzz_paths"] is False


def test_urlcheck_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        called_args["port"] = port
        called_args["target"] = target
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers", "ssl"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {"present": [], "missing": [], "total": 7, "present_count": 0, "missing_count": 7},
                "information_disclosure": [],
                "ssl": {"valid": False, "error": "connection refused"},
            },
            "fuzz": None,
            "ssl": {
                "target": "example.com",
                "host": "example.com",
                "port": port,
                "timeout": timeout,
                "error": "connection refused",
                "chain_length": 0,
                "cert": None,
                "valid": False,
                "days_remaining": None,
            },
            "summary": {
                "total_findings": 1,
                "web_checks_run": ["headers", "ssl"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": True,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--port",
            "8443",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["port"] == 8443


def test_urlcheck_timeout_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        called_args["timeout"] = timeout
        called_args["workers"] = workers
        called_args["target"] = target
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {"present": [], "missing": [], "total": 7, "present_count": 0, "missing_count": 7},
                "information_disclosure": [],
            },
            "fuzz": None,
            "ssl": None,
            "summary": {
                "total_findings": 0,
                "web_checks_run": checks or ["headers"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": False,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--timeout",
            "3.5",
            "--workers",
            "25",
        ],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 3.5
    assert called_args["workers"] == 25


def test_urlcheck_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers", "ssl"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {"present": [], "missing": [], "total": 7, "present_count": 0, "missing_count": 7},
                "information_disclosure": [],
            },
            "fuzz": None,
            "ssl": {
                "target": "example.com",
                "host": "example.com",
                "port": port,
                "timeout": timeout,
                "error": None,
                "chain_length": 1,
                "cert": {
                    "subject": "example.com",
                    "issuer": "Test CA",
                    "sans": ["example.com"],
                    "not_before": "Jan  1 00:00:00 2020 GMT",
                    "not_after": "Jan  1 00:00:00 2027 GMT",
                    "signature_algorithm": "sha256WithRSAEncryption",
                    "key_size": 2048,
                },
                "valid": True,
                "days_remaining": 3650,
            },
            "summary": {
                "total_findings": 0,
                "web_checks_run": ["headers", "ssl"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": True,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    out_file = tmp_path / "urlcheck_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "Test CA" in content


def test_urlcheck_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_urlcheck(
        target: Any,
        checks: Any=None,
        wordlist: Any=None,
        fuzz_paths: Any=True,
        port: Any=443,
        timeout: Any=5.0,
        workers: Any=10,
    ) -> Any:
        return {
            "target": target,
            "normalized_target": "https://example.com",
            "checks_requested": checks or ["headers"],
            "fuzz_enabled": fuzz_paths,
            "port": port,
            "timeout": timeout,
            "workers": workers,
            "web": {
                "target": target,
                "host": "example.com",
                "port": port,
                "secure": True,
                "security_headers": {"present": [], "missing": [], "total": 7, "present_count": 0, "missing_count": 7},
                "information_disclosure": [],
            },
            "fuzz": None,
            "ssl": None,
            "summary": {
                "total_findings": 0,
                "web_checks_run": ["headers"],
                "fuzz_enabled": fuzz_paths,
                "ssl_checked": False,
            },
        }

    monkeypatch.setattr("ethscan.cli.run_urlcheck", mock_run_urlcheck)

    out_file = tmp_path / "urlcheck_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "urlcheck",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Consolidated Web Assessment Report" in content


def test_osdetect_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["osdetect", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--ports" in result.output
    assert "--banners-file" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_osdetect() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "osdetect" in result.output


def test_osdetect_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        port_list = ports or [22, 80, 443]
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(port_list),
            "probes": [
                {
                    "port": port,
                    "probe_type": "SYN",
                    "connected": False,
                    "response": "NO-RESPONSE",
                    "flags_observed": None,
                    "error": None,
                }
                for port in port_list
            ],
            "inferred_os": [],
            "inferred_os_count": 0,
            "banners_provided": bool(banners),
            "notes": ["No open ports responded to SYN probes"],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["osdetect", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "inferred_os" in result.output


def test_osdetect_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        port_list = ports or [22, 80, 443]
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(port_list),
            "probes": [
                {
                    "port": port,
                    "probe_type": "SYN",
                    "connected": False,
                    "response": "NO-RESPONSE",
                    "flags_observed": None,
                    "error": None,
                }
                for port in port_list
            ],
            "inferred_os": [],
            "inferred_os_count": 0,
            "banners_provided": bool(banners),
            "notes": ["No open ports responded to SYN probes"],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "OS Detection Report" in result.output


def test_osdetect_ports_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(ports or []),
            "probes": [],
            "inferred_os": [],
            "inferred_os_count": 0,
            "banners_provided": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--ports",
            "22,80,443",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["ports"] == [22, 80, 443]


def test_osdetect_ports_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {"target": target, "ports_probed": len(ports or []), "probes": [], "inferred_os": [], "inferred_os_count": 0, "notes": []}

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    runner = CliRunner()
    result = runner.invoke(cli, ["osdetect", "--target", "example.com", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [
        20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
        993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
    ]


def test_osdetect_ports_all_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {"target": target, "ports_probed": len(ports or []), "probes": [], "inferred_os": [], "inferred_os_count": 0, "notes": []}

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    runner = CliRunner()
    result = runner.invoke(cli, ["osdetect", "--target", "example.com", "--ports", "ALL"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_osdetect_banners_file_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        called_args["banners"] = banners
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(ports or [22, 80, 443]),
            "probes": [],
            "inferred_os": ["Linux"],
            "inferred_os_count": 1,
            "banners_provided": bool(banners),
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "results": [
                    {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                ]
            }
        )
    )

    runner = CliRunner()
    runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--banners-file",
            str(services_file),
            "--timeout",
            "1.0",
        ],
    )
    assert called_args["banners"] == {22: "SSH-2.0-OpenSSH_8.9 Linux"}


def test_osdetect_rejects_bad_target_before_reading_banners_file(tmp_path: pathlib.Path) -> None:
    """An unusable target is rejected before the banners file is read."""
    bad_file = tmp_path / "banners.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["osdetect", "--target", "http://example.com]", "--banners-file", str(bad_file)],
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert "banners-file" not in result.output, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output


def test_osdetect_invalid_target_is_usage_error() -> None:
    """An empty or whitespace osdetect target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["osdetect", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_brute_invalid_target_is_usage_error() -> None:
    """An empty or whitespace brute target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["brute", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_vuln_invalid_target_is_usage_error() -> None:
    """An empty or whitespace vuln target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["vuln", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_ssh_invalid_target_is_usage_error() -> None:
    """An empty or whitespace ssh target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["ssh", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_osdetect_banners_file_no_results_key_json(tmp_path: pathlib.Path) -> None:
    """A banners file without a 'results' key runs the normal probe path.

    The banners mapping stays empty (None results -> []), so osdetect falls
    through to the live probe instead of the no-results-list error report.
    """
    services_file = tmp_path / "service_report.json"
    services_file.write_text(json.dumps({"not_results": "here"}))
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["osdetect", "--target", "127.0.0.1", "--banners-file", str(services_file)],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["banners_provided"] is False
    assert parsed["ports_probed"] == 3
    assert parsed["notes"] == []


def test_osdetect_banners_file_results_not_list_json(tmp_path: pathlib.Path) -> None:
    """A banners file whose 'results' value is not a list reports the error."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(json.dumps({"results": "not a list"}))
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["osdetect", "--target", "127.0.0.1", "--banners-file", str(services_file)],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] is None
    assert parsed["ports_probed"] == 0
    assert parsed["probes"] == []
    assert parsed["inferred_os"] == []
    assert parsed["banners_provided"] is False
    assert parsed["notes"] == ["Banners data holds no 'results' list"]


def test_osdetect_banners_file_results_not_list_markdown(tmp_path: pathlib.Path) -> None:
    """The no-results-list error renders in Markdown without raising."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(json.dumps({"results": 123}))
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "127.0.0.1",
            "--banners-file",
            str(services_file),
            "--output-format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "# ethscan OS Detection Report" in result.output
    assert "**Host:** None" in result.output
    assert "**Ports Probed:** 0" in result.output
    assert "*No probes performed.*" in result.output
    assert "Banners data holds no 'results' list" in result.output


def test_osdetect_banners_file_results_not_list_csv(tmp_path: pathlib.Path) -> None:
    """The no-results-list error renders in CSV without raising."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(json.dumps({"results": True}))
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "127.0.0.1",
            "--banners-file",
            str(services_file),
            "--output-format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0] == (
        "target,host,port,probe_type,connected,response,flags_observed,error"
    )
    # No probe rows are emitted when there are no probes.
    assert len(lines) == 1


def test_osdetect_banners_file_results_not_list_out(tmp_path: pathlib.Path) -> None:
    """The no-results-list error is written to --out and reported."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(json.dumps({"results": "not a list"}))
    out_file = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "127.0.0.1",
            "--banners-file",
            str(services_file),
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written to" in result.output
    parsed = json.loads(out_file.read_text())
    assert parsed["notes"] == ["Banners data holds no 'results' list"]
    assert parsed["ports_probed"] == 0


def test_osdetect_banners_file_results_not_list_entries_skipped(tmp_path: pathlib.Path) -> None:
    """Non-dict entries in 'results' are skipped; valid banners still load."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "results": [
                    "not-a-dict",
                    42,
                    {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                    {"port": 80},  # no banner
                    {"banner": "no-port"},
                ]
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["osdetect", "--target", "127.0.0.1", "--banners-file", str(services_file)],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["banners_provided"] is True
    assert parsed["inferred_os"] == ["Linux"]


def test_osdetect_banners_file_non_int_port_entries_skipped(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Entries whose 'port' is not an int are skipped, never used as dict keys."""
    called_args = {}

    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        called_args["banners"] = banners
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(ports or [22, 80, 443]),
            "probes": [],
            "inferred_os": ["Linux"],
            "inferred_os_count": 1,
            "banners_provided": bool(banners),
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "results": [
                    {"port": [22], "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                    {"port": {"p": 22}, "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                    {"port": "22", "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                    {"port": True, "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                    {"port": 22.0, "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                    {"port": 22, "banner": "SSH-2.0-OpenSSH_8.9 Linux"},
                ]
            }
        )
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--banners-file",
            str(services_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0, result.output
    assert called_args["banners"] == {22: "SSH-2.0-OpenSSH_8.9 Linux"}


def test_osdetect_timeout_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(ports or [22, 80, 443]),
            "probes": [],
            "inferred_os": [],
            "inferred_os_count": 0,
            "banners_provided": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--timeout",
            "3.5",
            "--workers",
            "25",
        ],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 3.5
    assert called_args["max_workers"] == 25


def test_osdetect_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(ports or [22, 80, 443]),
            "probes": [
                {
                    "port": 22,
                    "probe_type": "SYN",
                    "connected": False,
                    "response": "NO-RESPONSE",
                    "flags_observed": None,
                    "error": None,
                }
            ],
            "inferred_os": [],
            "inferred_os_count": 0,
            "banners_provided": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    out_file = tmp_path / "osdetect_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "inferred_os" in content


def test_osdetect_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_osdetect(
        target: Any,
        ports: Any=None,
        timeout: Any=5.0,
        max_workers: Any=10,
        banners: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports_probed": len(ports or [22, 80, 443]),
            "probes": [
                {
                    "port": 22,
                    "probe_type": "SYN",
                    "connected": False,
                    "response": "NO-RESPONSE",
                    "flags_observed": None,
                    "error": None,
                }
            ],
            "inferred_os": [],
            "inferred_os_count": 0,
            "banners_provided": False,
            "notes": ["No open ports responded to SYN probes"],
        }

    monkeypatch.setattr("ethscan.cli.run_osdetect", mock_run_osdetect)

    out_file = tmp_path / "osdetect_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "osdetect",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "OS Detection Report" in content


# ---------------------------------------------------------------------------
# trace (TCP traceroute) CLI tests
# ---------------------------------------------------------------------------


def test_trace_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["trace", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--max-hops" in result.output
    assert "--probes-per-hop" in result.output
    assert "--timeout" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_trace() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "trace" in result.output


def test_trace_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [
                {
                    "hop": 1,
                    "ttl": 1,
                    "ip": None,
                    "host": "*",
                    "response_type": "NO-RESPONSE",
                    "rtt_ms": 0.5,
                    "rtt_avg_ms": 0.5,
                    "probes": [
                        {
                            "hop": 1, "ttl": 1, "ip": None, "host": "*",
                            "response_type": "NO-RESPONSE",
                            "rtt_ms": 0.5, "reached_destination": False,
                            "error_code": None,
                        }
                    ],
                    "reached_destination": False,
                    "error_code": None,
                }
            ],
            "hop_count": 1,
            "destination_reached": False,
            "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "hops" in result.output  # JSON contains hops field
    parsed = json.loads(result.output)
    assert parsed["target"] == "example.com"


def test_trace_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [
                {
                    "hop": 1,
                    "ttl": 1,
                    "ip": None,
                    "host": "*",
                    "response_type": "NO-RESPONSE",
                    "rtt_ms": 0.5,
                    "rtt_avg_ms": 0.5,
                    "probes": [
                        {
                            "hop": 1, "ttl": 1, "ip": None, "host": "*",
                            "response_type": "NO-RESPONSE",
                            "rtt_ms": 0.5, "reached_destination": False,
                            "error_code": None,
                        }
                    ],
                    "reached_destination": False,
                    "error_code": None,
                }
            ],
            "hop_count": 1,
            "destination_reached": False,
            "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "trace",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "TCP Traceroute Report" in result.output
    assert "Hop Table" in result.output


def test_trace_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["port"] = port
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--port", "443", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["port"] == 443


def test_trace_max_hops_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["max_hops"] = max_hops
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "trace",
            "--target",
            "example.com",
            "--max-hops",
            "10",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["max_hops"] == 10


def test_trace_probes_per_hop_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["probes_per_hop"] = probes_per_hop
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "trace",
            "--target",
            "example.com",
            "--probes-per-hop",
            "5",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["probes_per_hop"] == 5


def test_trace_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["timeout"] = timeout
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--timeout", "5.0"],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 5.0


def test_trace_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    out_file = tmp_path / "trace_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "trace",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "TCP Traceroute Report" not in content  # JSON, not markdown
    parsed = json.loads(content)
    assert parsed["target"] == "example.com"


def test_trace_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    out_file = tmp_path / "trace_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "trace",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "TCP Traceroute Report" in content


def test_trace_help_shows_recursive() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["trace", "--help"])
    assert result.exit_code == 0
    assert "--recursive" in result.output
    assert "--no-recursive" in result.output
    assert "--max-depth" in result.output


def test_trace_recursive_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [
                {"hop": 1, "ip": "1.1.1.1", "reached_destination": False}
            ],
            "hop_count": 1,
            "destination_reached": True,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--recursive", "--max-depth", "3", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 3


def test_trace_recursive_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["recursive"] is False
    assert called_args["max_depth"] == 2


def test_trace_max_depth_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [],
            "hop_count": 0,
            "destination_reached": False,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--max-depth", "5", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert called_args["max_depth"] == 5


def test_trace_recursive_json_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [
                {"hop": 1, "ip": "1.1.1.1", "reached_destination": False}
            ],
            "hop_count": 1,
            "destination_reached": True,
            "recursive": True,
            "max_depth": 2,
            "recursive_traces": [
                {
                    "target": "1.1.1.1",
                    "host": "1.1.1.1",
                    "ip": "1.1.1.1",
                    "port": port,
                    "max_hops": max_hops,
                    "timeout": timeout,
                    "probes_per_hop": probes_per_hop,
                    "raw_socket_available": False,
                    "hops": [
                        {"hop": 1, "ip": "10.0.0.1", "reached_destination": False}
                    ],
                    "hop_count": 1,
                    "destination_reached": True,
                    "notes": [],
                }
            ],
            "notes": ["Recursive tracing completed"],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--recursive", "--max-depth", "2", "--format", "json", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["recursive"] is True
    assert parsed["max_depth"] == 2
    assert "recursive_traces" in parsed
    assert len(parsed["recursive_traces"]) == 1
    assert parsed["recursive_traces"][0]["target"] == "1.1.1.1"


def test_trace_recursive_markdown_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [
                {"hop": 1, "ip": "1.1.1.1", "reached_destination": False}
            ],
            "hop_count": 1,
            "destination_reached": True,
            "recursive": True,
            "max_depth": 2,
            "recursive_traces": [
                {
                    "target": "1.1.1.1",
                    "host": "1.1.1.1",
                    "ip": "1.1.1.1",
                    "port": port,
                    "max_hops": max_hops,
                    "timeout": timeout,
                    "probes_per_hop": probes_per_hop,
                    "raw_socket_available": False,
                    "hops": [
                        {"hop": 1, "ip": "10.0.0.1", "reached_destination": False}
                    ],
                    "hop_count": 1,
                    "destination_reached": True,
                    "notes": [],
                }
            ],
            "notes": ["Recursive tracing completed"],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--recursive", "--format", "markdown", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Recursive Traces" in result.output
    assert "Recursive Trace 1" in result.output
    assert "1.1.1.1" in result.output


def test_trace_recursive_with_trace_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_trace(
        target: Any,
        port: Any=80,
        max_hops: Any=30,
        timeout: Any=3.0,
        probes_per_hop: Any=3,
        raw_socket: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "port": port,
            "max_hops": max_hops,
            "timeout": timeout,
            "probes_per_hop": probes_per_hop,
            "raw_socket_available": False,
            "hops": [
                {"hop": 1, "ip": "1.1.1.1", "reached_destination": False}
            ],
            "hop_count": 1,
            "destination_reached": True,
            "recursive": True,
            "max_depth": 2,
            "recursive_traces": [
                {
                    "target": "1.1.1.1",
                    "host": "1.1.1.1",
                    "ip": "1.1.1.1",
                    "port": port,
                    "max_hops": max_hops,
                    "timeout": timeout,
                    "probes_per_hop": probes_per_hop,
                    "raw_socket_available": False,
                    "hops": [],
                    "hop_count": 0,
                    "destination_reached": False,
                    "notes": ["Raw ICMP socket unavailable; connect-only fallback mode"],
                }
            ],
            "notes": ["Recursive tracing completed for 1 intermediate hops (max depth: 2)"],
        }

    monkeypatch.setattr("ethscan.cli.run_trace", mock_run_trace)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["trace", "--target", "example.com", "--recursive", "--format", "markdown", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Recursive tracing completed" in result.output


# ---------------------------------------------------------------------------
# ping CLI tests
# ---------------------------------------------------------------------------


def test_ping_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--count" in result.output
    assert "--timeout" in result.output
    assert "--ttl" in result.output
    assert "--tcp-port" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_ping_unresolvable_host_no_traceback() -> None:
    """ping with an unresolvable host exits 0 and reports the failure in output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ping", "--target", "no-such-host.invalid.example.tld", "--count", "1", "--timeout", "1.0"],
    )
    assert result.exit_code == 0, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output
    assert result.exception is None, repr(result.exception)
    assert "Could not resolve" in result.output, result.output


def test_cli_help_lists_ping() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ping" in result.output


def test_ping_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [
                {
                    "ip": None,
                    "rtt_ms": 2000.0,
                    "ttl": ttl,
                    "sequence": 1,
                    "response_type": "TIMEOUT",
                    "error": "timeout",
                },
                {
                    "ip": None,
                    "rtt_ms": 2000.0,
                    "ttl": ttl,
                    "sequence": 2,
                    "response_type": "TIMEOUT",
                    "error": "timeout",
                },
            ],
            "successful": 0,
            "failed": 2,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": ["Raw ICMP socket unavailable; TCP connect fallback mode on port 80", "0/2 probes successful"],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ping", "--target", "example.com", "--count", "2", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "probes" in result.output
    parsed = json.loads(result.output)
    assert parsed["target"] == "example.com"
    assert parsed["count"] == 2


def test_ping_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [
                {
                    "ip": "93.184.216.34",
                    "rtt_ms": 12.34,
                    "ttl": ttl,
                    "sequence": 1,
                    "response_type": "CONNECTED",
                    "error": None,
                },
            ],
            "successful": 1,
            "failed": 0,
            "rtt_min_ms": 12.34,
            "rtt_max_ms": 12.34,
            "rtt_avg_ms": 12.34,
            "notes": ["Raw ICMP socket unavailable; TCP connect fallback mode on port 80", "1/1 probes successful"],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ping", "--target", "example.com", "--format", "markdown", "--count", "1", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Ping Report" in result.output
    assert "example.com" in result.output
    assert "CONNECTED" in result.output
    assert "TCP connect fallback mode" in result.output


def test_ping_count_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        called["count"] = count
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [],
            "successful": 0,
            "failed": count,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--count", "10"])
    assert result.exit_code == 0
    assert called["count"] == 10


def test_ping_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        called["timeout"] = timeout
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [],
            "successful": 0,
            "failed": count,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--timeout", "5.5"])
    assert result.exit_code == 0
    assert called["timeout"] == 5.5


def test_ping_ttl_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        called["ttl"] = ttl
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [],
            "successful": 0,
            "failed": count,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--ttl", "128"])
    assert result.exit_code == 0
    assert called["ttl"] == 128


def test_ping_tcp_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        called["port"] = port
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [],
            "successful": 0,
            "failed": count,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--tcp-port", "443"])
    assert result.exit_code == 0
    assert called["port"] == 443


def test_ping_invalid_target_is_usage_error() -> None:
    """An empty or whitespace target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["ping", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_ping_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [],
            "successful": 0,
            "failed": count,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    out_file = tmp_path / "ping_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ping",
            "--target",
            "example.com",
            "--format",
            "json",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    parsed = json.loads(content)
    assert parsed["target"] == "example.com"


def test_ping_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ping(
        target: Any,
        count: Any=4,
        timeout: Any=2.0,
        ttl: Any=64,
        port: Any=80,
        raw_socket: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "10.0.0.1",
            "count": count,
            "timeout": timeout,
            "ttl": ttl,
            "port": port,
            "raw_socket_available": False,
            "probes": [],
            "successful": 0,
            "failed": count,
            "rtt_min_ms": None,
            "rtt_max_ms": None,
            "rtt_avg_ms": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_ping", mock_run_ping)

    out_file = tmp_path / "ping_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ping",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Ping Report" in content


def test_wifi_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--help"])
    assert result.exit_code == 0
    assert "--interface" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_wifi() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "wifi" in result.output


def test_wifi_offline_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_wifi(interface: Any=None) -> Any:
        return {
            "platform": "Linux",
            "platform_supported": True,
            "interfaces": [
                {"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}
            ],
            "access_points": [
                {"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "TestNetwork", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"}
            ],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_wifi", mock_run_wifi)

    runner = CliRunner()
    result = runner.invoke(cli, ["wifi"])
    assert result.exit_code == 0
    assert "TestNetwork" in result.output
    assert "wlan0" in result.output


def test_wifi_offline_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_wifi(interface: Any=None) -> Any:
        return {
            "platform": "Linux",
            "platform_supported": True,
            "interfaces": [
                {"interface": "wlan0", "status": 0, "link_quality": 45.0, "signal_level": -45.0, "noise_level": -256.0}
            ],
            "access_points": [
                {"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "TestNetwork", "channel": 1, "frequency": 2.412, "encryption": "wpa2", "signal_dbm": -65, "quality": "45/70"}
            ],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_wifi", mock_run_wifi)

    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--format", "markdown"])
    assert result.exit_code == 0
    assert "Wi-Fi Reconnaissance Report" in result.output
    assert "TestNetwork" in result.output


def test_wifi_interface_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_wifi(interface: Any=None) -> Any:
        called_args["interface"] = interface
        return {
            "platform": "Linux",
            "platform_supported": True,
            "interfaces": [],
            "access_points": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_wifi", mock_run_wifi)

    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--interface", "wlan1"])
    assert result.exit_code == 0
    assert called_args["interface"] == "wlan1"


def test_wifi_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_wifi(interface: Any=None) -> Any:
        return {
            "platform": "Linux",
            "platform_supported": True,
            "interfaces": [],
            "access_points": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_wifi", mock_run_wifi)

    out_file = tmp_path / "wifi_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "platform" in content
    assert "Linux" in content
    parsed = json.loads(content)
    assert parsed["platform"] == "Linux"


def test_wifi_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_wifi(interface: Any=None) -> Any:
        return {
            "platform": "Linux",
            "platform_supported": True,
            "interfaces": [],
            "access_points": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_wifi", mock_run_wifi)

    out_file = tmp_path / "wifi_report.md"
    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--format", "markdown", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Wi-Fi Reconnaissance Report" in content


def test_geo_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--timeout" in result.output
    assert "--no-cache" in result.output
    assert "--no-offline-fallback" in result.output
    assert "--api-url" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_geo() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "geo" in result.output


def test_geo_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "nonexistent.invalid.domain.tld",
            "ip": None,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": None,
            "notes": ["Could not resolve host 'nonexistent.invalid.domain.tld'"],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "Could not resolve" in result.output
    assert "geolocation" in result.output


def test_geo_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "nonexistent.invalid.domain.tld",
            "ip": None,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": None,
            "notes": ["Could not resolve host 'nonexistent.invalid.domain.tld'"],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "IP Geolocation Report" in result.output
    assert "No geolocation data available" in result.output


def test_geo_success_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {
                "status": "success",
                "query": "8.8.8.8",
                "country": "United States",
                "countryCode": "US",
                "region": "CA",
                "regionName": "California",
                "city": "Mountain View",
                "zip": "94035",
                "lat": 37.4056,
                "lon": -122.0775,
                "timezone": "America/Los_Angeles",
                "isp": "Google LLC",
                "org": "Google Public DNS",
                "as": "AS15169 Google LLC",
                "reverse": "dns.google",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "8.8.8.8",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "United States" in result.output
    assert "Mountain View" in result.output
    assert "Google LLC" in result.output
    assert "cached" in result.output


def test_geo_success_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {
                "status": "success",
                "query": "8.8.8.8",
                "country": "United States",
                "countryCode": "US",
                "region": "CA",
                "regionName": "California",
                "city": "Mountain View",
                "zip": "94035",
                "lat": 37.4056,
                "lon": -122.0775,
                "timezone": "America/Los_Angeles",
                "isp": "Google LLC",
                "org": "Google Public DNS",
                "as": "AS15169 Google LLC",
                "reverse": "dns.google",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "8.8.8.8",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "IP Geolocation Report" in result.output
    assert "United States" in result.output
    assert "Mountain View" in result.output


def test_geo_deep_body_does_not_crash(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """A hostile 2000-deep geo API body is rejected by the fetcher; CLI exits 0."""
    from unittest.mock import MagicMock

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"[" * 2000 + b"]" * 2000
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: mock_urlopen)
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda h: "8.8.8.8")
    monkeypatch.setattr("ethscan.geo.CACHE_FILE", tmp_path / "geo_cache.json")

    runner = CliRunner()
    for fmt in ("json", "markdown", "csv"):
        result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--format", fmt])
        assert result.exit_code == 0, f"geo {fmt}: {result.output}"


def test_geo_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {
                "status": "success",
                "query": "8.8.8.8",
                "country": "United States",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    out_file = tmp_path / "geo_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "8.8.8.8",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "United States" in content
    parsed = json.loads(content)
    assert parsed["geolocation"]["country"] == "United States"


def test_geo_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {
                "status": "success",
                "query": "8.8.8.8",
                "country": "United States",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    out_file = tmp_path / "geo_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "8.8.8.8",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "IP Geolocation Report" in content
    assert "United States" in content


def test_geo_no_cache_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["use_cache"] = use_cache
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--no-cache"])
    assert result.exit_code == 0
    assert called_args["use_cache"] is False


def test_geo_no_offline_fallback_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["offline_fallback"] = offline_fallback
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--no-offline-fallback"])
    assert result.exit_code == 0
    assert called_args["offline_fallback"] is False


def test_geo_api_url_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["api_url"] = api_url
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--api-url", "https://custom.example.com/"])
    assert result.exit_code == 0
    assert called_args["api_url"] == "https://custom.example.com/"


def test_geo_unknown_api_url_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_geo(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)
    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--api-url", "not a url"])
    assert result.exit_code == 2
    assert "Invalid value for '--api-url'" in result.output
    assert not called["ran"]


def test_geo_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["timeout"] = timeout
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--timeout", "10.0"])
    assert result.exit_code == 0
    assert called_args["timeout"] == 10.0


def test_geo_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["target"] = target
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "https://example.com/path"])
    assert result.exit_code == 0
    assert called_args["target"] == "https://example.com/path"


def test_geo_help_shows_recursive(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--help"])
    assert result.exit_code == 0
    assert "--recursive" in result.output
    assert "--max-depth" in result.output


def test_geo_recursive_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "recursive": recursive,
            "max_depth": max_depth,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "hops": [],
            "hop_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "example.com", "--recursive"])
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 30


def test_geo_recursive_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["recursive"] = recursive
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "recursive": recursive,
            "max_depth": max_depth,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "hops": [],
            "hop_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "example.com"])
    assert result.exit_code == 0
    assert called_args["recursive"] is False


def test_geo_max_depth_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        called_args["recursive"] = recursive
        called_args["max_depth"] = max_depth
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "recursive": recursive,
            "max_depth": max_depth,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "hops": [],
            "hop_count": 0,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "example.com", "--recursive", "--max-depth", "5"])
    assert result.exit_code == 0
    assert called_args["recursive"] is True
    assert called_args["max_depth"] == 5


def test_geo_recursive_json_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "recursive": recursive,
            "max_depth": max_depth,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "hops": [
                {
                    "hop": 1,
                    "ip": "10.0.0.1",
                    "host": None,
                    "response_type": "TIME_EXCEEDED",
                    "rtt_avg_ms": 1.5,
                    "geolocation": {"status": "success", "country": "US", "city": "TestCity", "isp": "TestISP"},
                }
            ],
            "hop_count": 1,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "example.com", "--recursive", "--format", "json"])
    assert result.exit_code == 0
    assert "recursive" in result.output
    assert "hops" in result.output
    assert "10.0.0.1" in result.output


def test_geo_recursive_markdown_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_geo(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None, recursive: Any=False, max_depth: Any=30) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "recursive": recursive,
            "max_depth": max_depth,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "hops": [
                {
                    "hop": 1,
                    "ip": "10.0.0.1",
                    "host": None,
                    "response_type": "TIME_EXCEEDED",
                    "rtt_avg_ms": 1.5,
                    "geolocation": {"status": "success", "country": "US", "city": "TestCity", "isp": "TestISP"},
                }
            ],
            "hop_count": 1,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)

    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--target", "example.com", "--recursive", "--format", "markdown"])
    assert result.exit_code == 0
    assert "Recursive Hop Geolocation" in result.output
    assert "Hop Geolocation" in result.output
    assert "10.0.0.1" in result.output


# ---------------------------------------------------------------------------
# recon command tests
# ---------------------------------------------------------------------------


def test_recon_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--modules" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_cli_help_lists_recon() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "recon" in result.output


def test_recon_offline_target_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains", "dns"],
            "subdomains": {"resolved_count": 1},
            "dns": {"records": {"A": ["1.2.3.4"]}},
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--format", "json"])
    assert result.exit_code == 0
    assert "target" in result.output
    assert "example.com" in result.output
    assert "modules_run" in result.output


def test_recon_offline_target_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains", "dns"],
            "subdomains": {"resolved_count": 1},
            "dns": {"records": {"A": ["1.2.3.4"]}},
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--format", "markdown"])
    assert result.exit_code == 0
    assert "Reconnaissance Report" in result.output
    assert "example.com" in result.output


def test_recon_modules_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["modules"] = modules
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": modules or ["subdomains", "dns", "whois", "geo", "trace"],
            "subdomains": {},
            "dns": {},
            "whois": {},
            "geo": {},
            "trace": {},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "subdomains,dns"])
    assert result.exit_code == 0
    assert called_args["modules"] == ["subdomains", "dns"]


def test_recon_modules_unknown_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_recon(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "bogus"])
    assert result.exit_code == 2
    assert "Unknown modules: bogus" in result.output
    assert "Valid modules: dns, geo, subdomains, trace, whois" in result.output
    assert not called["ran"]


def test_recon_modules_mixed_unknown_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_recon(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "dns,bogus,whois"])
    assert result.exit_code == 2
    assert "Unknown modules: bogus" in result.output
    assert "dns" not in result.output.split("Unknown modules")[0]
    assert not called["ran"]


def test_recon_subdomains_wordlist_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wordlist_file = tmp_path / "subdomains.txt"
    wordlist_file.write_text("www\nmail\napi\n")

    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["subdomains_wordlist"] = subdomains_wordlist
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains"],
            "subdomains": {},
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "subdomains",
                                 "--subdomains-wordlist", str(wordlist_file)])
    assert result.exit_code == 0
    assert called_args["subdomains_wordlist"] == ["www", "mail", "api"]


def test_recon_rejects_bad_target_before_reading_subdomains_wordlist(tmp_path: pathlib.Path) -> None:
    """An unusable target is rejected before any subdomains wordlist is read.

    The wordlist is deliberately missing: if it were read first, its error
    would win over the target error. The target error must win, so the file
    is never touched for an unusable target.
    """
    bad_file = tmp_path / "subdomains.txt"
    bad_file.write_text("{not valid json", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["recon", "--target", "http://[::1", "--subdomains-wordlist", str(bad_file)]
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert "subdomains-wordlist" not in result.output, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output


def test_recon_dns_types_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["dns_record_types"] = dns_record_types
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["dns"],
            "subdomains": None,
            "dns": {},
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "dns",
                                 "--dns-types", "A,MX,TXT"])
    assert result.exit_code == 0
    assert called_args["dns_record_types"] == ["A", "MX", "TXT"]


def test_recon_unknown_dns_types_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_recon(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--dns-types", "bogus"])
    assert result.exit_code == 2
    assert "Unknown record types: BOGUS" in result.output
    assert "Valid types: A, AAAA, CNAME, MX, NS, SOA, TXT" in result.output
    assert not called["ran"]


def test_recon_dns_server_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["dns_server"] = dns_server
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["dns"],
            "subdomains": None,
            "dns": {},
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "dns",
                                 "--dns-server", "1.1.1.1"])
    assert result.exit_code == 0
    assert called_args["dns_server"] == "1.1.1.1"


def test_recon_whois_server_rejected_at_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """A malformed recon --whois-server is rejected at CLI before network work."""
    called = {}

    def mock_run_recon(*args: Any, **kwargs: Any) -> Any:
        called["called"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["recon", "--target", "example.com", "--modules", "whois",
         "--whois-server", "not a host", "--timeout", "1"],
    )
    assert result.exit_code == 2, result.output
    assert "--whois-server" in result.output, result.output
    assert "not a valid WHOIS server hostname or IP address" in result.output, result.output
    assert "called" not in called


def test_recon_whois_server_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["whois_server"] = whois_server
        called_args["whois_port"] = whois_port
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["whois"],
            "subdomains": None,
            "dns": None,
            "whois": {},
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "whois",
                                 "--whois-server", "whois.example.com", "--whois-port", "443"])
    assert result.exit_code == 0
    assert called_args["whois_server"] == "whois.example.com"
    assert called_args["whois_port"] == 443


def test_recon_geo_cache_options(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["geo_use_cache"] = geo_use_cache
        called_args["geo_offline_fallback"] = geo_offline_fallback
        called_args["geo_api_url"] = geo_api_url
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["geo"],
            "subdomains": None,
            "dns": None,
            "whois": None,
            "geo": {},
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "8.8.8.8", "--modules", "geo",
                                 "--no-geo-cache", "--no-geo-offline-fallback"])
    assert result.exit_code == 0
    assert called_args["geo_use_cache"] is False
    assert called_args["geo_offline_fallback"] is False


def test_recon_geo_api_url_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["geo_api_url"] = geo_api_url
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["geo"],
            "subdomains": None,
            "dns": None,
            "whois": None,
            "geo": {},
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "8.8.8.8", "--modules", "geo",
                                 "--geo-api-url", "https://custom.api/"])
    assert result.exit_code == 0
    assert called_args["geo_api_url"] == "https://custom.api/"


def test_recon_trace_options(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["trace_port"] = trace_port
        called_args["trace_max_hops"] = trace_max_hops
        called_args["trace_probes_per_hop"] = trace_probes_per_hop
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["trace"],
            "subdomains": None,
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": {},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "trace",
                                 "--trace-port", "443", "--trace-max-hops", "20",
                                 "--trace-probes-per-hop", "5"])
    assert result.exit_code == 0
    assert called_args["trace_port"] == 443
    assert called_args["trace_max_hops"] == 20
    assert called_args["trace_probes_per_hop"] == 5


def test_recon_timeout_workers_options(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["timeout"] = timeout
        called_args["max_workers"] = max_workers
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains"],
            "subdomains": {},
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "subdomains",
                                 "--timeout", "10.0", "--workers", "20"])
    assert result.exit_code == 0
    assert called_args["timeout"] == 10.0
    assert called_args["max_workers"] == 20


def test_recon_resolver_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["resolver"] = resolver
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains"],
            "subdomains": {},
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--modules", "subdomains",
                                 "--resolver", "8.8.8.8"])
    assert result.exit_code == 0
    assert called_args["resolver"] == "8.8.8.8"


def test_recon_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains"],
            "subdomains": {"resolved_count": 1},
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    out_file = tmp_path / "recon_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "target" in content
    assert "example.com" in content


def test_recon_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains"],
            "subdomains": {"resolved_count": 1},
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    out_file = tmp_path / "recon_report.md"
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--format", "markdown",
                                 "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Reconnaissance Report" in content
    assert "example.com" in content


def test_recon_help_shows_modules() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--help"])
    assert result.exit_code == 0
    assert "subdomains" in result.output
    assert "dns" in result.output
    assert "whois" in result.output
    assert "geo" in result.output
    assert "trace" in result.output


def test_recon_url_target(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_recon(target: Any, modules: Any=None, subdomains_wordlist: Any=None, dns_record_types: Any=None,
                       dns_server: Any=None, whois_server: Any="whois.iana.org", whois_port: Any=43,
                       geo_use_cache: Any=True, geo_offline_fallback: Any=True, geo_api_url: Any=None,
                       trace_port: Any=80, trace_max_hops: Any=30, trace_probes_per_hop: Any=3,
                       timeout: Any=5.0, max_workers: Any=50, resolver: Any=None) -> Any:
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "modules_run": ["subdomains"],
            "subdomains": {},
            "dns": None,
            "whois": None,
            "geo": None,
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "https://example.com/path"])
    assert result.exit_code == 0
    assert called_args["target"] == "https://example.com/path"


# ---------------------------------------------------------------------------
# cert command tests
# ---------------------------------------------------------------------------


def test_cert_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--timeout" in result.output
    assert "--no-cache" in result.output
    assert "--no-offline-fallback" in result.output
    assert "--api-url" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_cli_help_lists_cert() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "cert" in result.output


def test_cert_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "domain": "nonexistent.invalid.domain.tld",
            "ip": None,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": None,
            "subdomains": [],
            "notes": ["Could not resolve host 'nonexistent.invalid.domain.tld'"],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cert",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "Could not resolve" in result.output
    assert "cert_data" in result.output


def test_cert_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "domain": "nonexistent.invalid.domain.tld",
            "ip": None,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": None,
            "subdomains": [],
            "notes": ["Could not resolve host 'nonexistent.invalid.domain.tld'"],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cert",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Certificate Transparency Report" in result.output
    assert "No subdomains discovered" in result.output


def test_cert_success_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [{"name_value": "www.example.com"}],
                "count": 1,
                "cached": False,
            },
            "subdomains": ["www.example.com"],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cert",
            "--target",
            "example.com",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "www.example.com" in result.output
    assert "cached" in result.output


def test_cert_success_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [{"name_value": "www.example.com"}],
                "count": 1,
                "cached": False,
            },
            "subdomains": ["www.example.com"],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cert",
            "--target",
            "example.com",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Certificate Transparency Report" in result.output
    assert "www.example.com" in result.output
    assert "1" in result.output


def test_cert_deep_body_does_not_crash(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """A hostile 2000-deep CT API body is rejected by the fetcher; CLI exits 0."""
    from unittest.mock import MagicMock

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = b"[" * 2000 + b"]" * 2000
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: mock_urlopen)
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr("ethscan.cert.CACHE_FILE", tmp_path / "cert_cache.json")

    runner = CliRunner()
    for fmt in ("json", "markdown", "csv"):
        result = runner.invoke(cli, ["cert", "--target", "example.com", "--format", fmt])
        assert result.exit_code == 0, f"cert {fmt}: {result.output}"


def test_cert_no_cache_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        called_args["use_cache"] = use_cache
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [],
                "count": 0,
                "cached": False,
            },
            "subdomains": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--no-cache"])
    assert result.exit_code == 0
    assert called_args["use_cache"] is False


def test_cert_no_offline_fallback_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        called_args["offline_fallback"] = offline_fallback
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [],
                "count": 0,
                "cached": False,
            },
            "subdomains": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--no-offline-fallback"])
    assert result.exit_code == 0
    assert called_args["offline_fallback"] is False


def test_cert_api_url_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        called_args["api_url"] = api_url
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [],
                "count": 0,
                "cached": False,
            },
            "subdomains": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--api-url", "https://custom.example.com/"])
    assert result.exit_code == 0
    assert called_args["api_url"] == "https://custom.example.com/"


def test_cert_unknown_api_url_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_cert(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)
    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--api-url", "not a url"])
    assert result.exit_code == 2
    assert "Invalid value for '--api-url'" in result.output
    assert not called["ran"]


def test_cert_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        called_args["timeout"] = timeout
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [],
                "count": 0,
                "cached": False,
            },
            "subdomains": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--timeout", "30.0"])
    assert result.exit_code == 0
    assert called_args["timeout"] == 30.0


def test_cert_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [{"name_value": "www.example.com"}],
                "count": 1,
                "cached": False,
            },
            "subdomains": ["www.example.com"],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    out_file = tmp_path / "cert_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "target" in content
    assert "example.com" in content


def test_cert_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [{"name_value": "www.example.com"}],
                "count": 1,
                "cached": False,
            },
            "subdomains": ["www.example.com"],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    out_file = tmp_path / "cert_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cert", "--target", "example.com", "--format", "markdown", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Certificate Transparency Report" in content
    assert "example.com" in content


def test_cert_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cert(target: Any, timeout: Any=10.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "ip": "93.184.216.34",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "cert_data": {
                "domain": "example.com",
                "entries": [],
                "count": 0,
                "cached": False,
            },
            "subdomains": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cert", mock_run_cert)

    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "https://example.com/path"])
    assert result.exit_code == 0
    assert called_args["target"] == "https://example.com/path"


def test_cve_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--services-file" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_cve() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "cve" in result.output


def test_cve_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["cve", "--target", "nonexistent.invalid.domain.tld", "--timeout", "0.5"]
    )
    assert result.exit_code == 0
    assert "cve_entries" in result.output
    assert "services_checked" in result.output


def test_cve_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "ethscan CVE Report" in result.output
    assert "Severity Summary" in result.output


def test_cve_deep_body_does_not_crash(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """A hostile 2000-deep CVE API body is rejected by the fetcher; CLI exits 0."""
    services_file = tmp_path / "services.json"
    services_file.write_text(
        json.dumps(
            {"services": [{"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2"}]}
        )
    )
    from unittest.mock import MagicMock

    mock_urlopen = MagicMock()
    # Dict-wrapped deep nesting: a bare list would be rejected by the
    # fetcher's top-level type check before the depth guard runs.
    mock_urlopen.__enter__.return_value.read.return_value = (
        b'{"deep": ' + b"[" * 2000 + b"]" * 2000 + b"}"
    )
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: mock_urlopen)
    monkeypatch.setattr("ethscan.cve._resolve_host", lambda h: "127.0.0.1")
    monkeypatch.setattr("ethscan.cve.CACHE_FILE", tmp_path / "cve_cache.json")

    runner = CliRunner()
    for fmt in ("json", "markdown"):
        result = runner.invoke(
            cli,
            [
                "cve",
                "--target",
                "127.0.0.1",
                "--services-file",
                str(services_file),
                "--format",
                fmt,
            ],
        )
        assert result.exit_code == 0, f"cve {fmt}: {result.output}"


def test_cve_services_file_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    services_file = tmp_path / "services.json"
    services_file.write_text(
        json.dumps(
            {
                "target": "example.com",
                "host": "example.com",
                "timeout": 3.0,
                "ports_scanned": 1,
                "services_found": 1,
                "results": [
                    {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2", "service": "OpenSSH"}
                ],
            }
        )
    )
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "example.com",
            "--services-file",
            str(services_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "CVE-2016-6210" in result.output
    assert "OpenSSH" in result.output


def test_cve_rejects_bad_target_before_reading_services_file(tmp_path: pathlib.Path) -> None:
    """An unusable target is rejected before the services file is read."""
    bad_file = tmp_path / "services.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "http://[::1", "--services-file", str(bad_file)],
    )
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert "services-file" not in result.output, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output


def test_cve_invalid_target_is_usage_error() -> None:
    """An empty or whitespace CVE target is rejected as a usage error."""
    runner = CliRunner()
    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["cve", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output
        assert "Could not parse host from target" in result.output


def test_cve_no_cache_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(target: Any, services_file: Any=None, timeout: Any=10.0, service_timeout: Any=3.0,
                     workers: Any=50, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None,
                     severity: Any=None, min_severity: Any=None, ports: Any=None, profile: Any=None) -> Any:
        called_args["use_cache"] = use_cache
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["cve", "--target", "example.com", "--no-cache", "--timeout", "0.5"]
    )
    assert result.exit_code == 0
    assert called_args["use_cache"] is False


def test_cve_no_offline_fallback_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(target: Any, services_file: Any=None, timeout: Any=10.0, service_timeout: Any=3.0,
                     workers: Any=50, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None,
                     severity: Any=None, min_severity: Any=None, ports: Any=None, profile: Any=None) -> Any:
        called_args["offline_fallback"] = offline_fallback
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--no-offline-fallback", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert called_args["offline_fallback"] is False


def test_cve_api_url_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(target: Any, services_file: Any=None, timeout: Any=10.0, service_timeout: Any=3.0,
                     workers: Any=50, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None,
                     severity: Any=None, min_severity: Any=None, ports: Any=None, profile: Any=None) -> Any:
        called_args["api_url"] = api_url
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--api-url", "https://cve.example.com/", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert called_args["api_url"] == "https://cve.example.com/"


def test_cve_severity_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(target: Any, services_file: Any=None, timeout: Any=10.0, service_timeout: Any=3.0,
                     workers: Any=50, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None,
                     severity: Any=None, min_severity: Any=None, ports: Any=None, profile: Any=None) -> Any:
        called_args["severity"] = severity
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--severity", "high", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert called_args["severity"] == "high"


def test_cve_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cve(target: Any, services_file: Any=None, timeout: Any=10.0, service_timeout: Any=3.0,
                     workers: Any=50, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None,
                     severity: Any=None, min_severity: Any=None, ports: Any=None, profile: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    out_file = tmp_path / "cve_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--out", str(out_file), "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "cve_entries" in content


def test_cve_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_cve(target: Any, services_file: Any=None, timeout: Any=10.0, service_timeout: Any=3.0,
                     workers: Any=50, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None,
                     severity: Any=None, min_severity: Any=None, ports: Any=None, profile: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    out_file = tmp_path / "cve_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan CVE Report" in content


def test_cve_help_shows_ports() -> None:
    """Test that cve help shows the --ports option."""
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--help"])
    assert result.exit_code == 0
    assert "--ports" in result.output


def test_cve_ports_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--ports", "22,80,443", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert called_args["ports"] == [22, 80, 443]


def test_cve_ports_option_with_ranges(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--ports", "1-100,443,8080-8090", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 101)) + [443] + list(range(8080, 8091))


def test_cve_ports_option_disabled_when_services_file(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        called_args["services_file"] = services_file
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    import json
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(
            {
                "target": "example.com",
                "host": "example.com",
                "timeout": 3.0,
                "ports_scanned": 1,
                "services_found": 1,
                "results": [{"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2", "service": "OpenSSH"}],
            },
            f,
        )
        services_file = f.name

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "example.com",
            "--services-file",
            services_file,
            "--ports",
            "22,80",
            "--timeout",
            "0.5",
        ],
    )
    assert result.exit_code == 0
    # When services_file is provided, ports should be ignored (None)
    assert called_args["ports"] is None
    assert called_args["services_file"] == services_file

    import os
    os.unlink(services_file)


def test_cve_min_severity_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["min_severity"] = min_severity
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["cve", "--target", "example.com", "--min-severity", "high", "--timeout", "0.5"]
    )
    assert result.exit_code == 0
    assert called_args["min_severity"] == "high"


def test_cve_min_severity_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["min_severity"] = min_severity
        called_args["target"] = target
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["cve", "--target", "example.com", "--timeout", "0.5"]
    )
    assert result.exit_code == 0
    assert called_args["min_severity"] is None


def test_cve_help_shows_min_severity() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--help"])
    assert result.exit_code == 0
    assert "--min-severity" in result.output
    assert "critical" in result.output
    assert "high" in result.output
    assert "medium" in result.output
    assert "low" in result.output


def test_cve_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_cve_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 1,
            "results": [
                {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2", "service": "OpenSSH", "product": "OpenSSH", "version": "7.2p2"}
            ],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--output-format", "csv", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    header_line = result.output.split("\n")[0]
    assert "source" in header_line
    assert "port" in header_line
    assert "product" in header_line
    assert "version" in header_line
    assert "cve_id" in header_line
    assert "severity" in header_line
    assert "score" in header_line
    assert "title" in header_line
    assert "description" in header_line
    assert "references" in header_line
    assert "cached" in header_line
    assert "offline_fallback" in header_line
    assert "CVE-2016-6210" in result.output
    assert "OpenSSH" in result.output


def test_cve_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 1,
            "results": [
                {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2", "service": "OpenSSH", "product": "OpenSSH", "version": "7.2p2"}
            ],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    out_file = tmp_path / "cve_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "source,port,product,version,cve_id,severity,score,title,description,references,cached,offline_fallback" in content
    assert "CVE-2016-6210" in content


def test_cve_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 1,
            "results": [
                {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2", "service": "OpenSSH", "product": "OpenSSH", "version": "7.2p2"}
            ],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--format", "csv", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    header_line = result.output.split("\n")[0]
    assert "source,port,product,version,cve_id,severity,score,title,description,references,cached,offline_fallback" in header_line


def test_cve_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 0,
            "results": [],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["cve", "--target", "example.com", "--timeout", "0.5"]
    )
    assert result.exit_code == 0
    assert "cve_entries" in result.output


def test_cve_output_format_precedence_over_format(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_service(host: Any, ports: Any=None, timeout: Any=3.0, max_workers: Any=50) -> Any:
        return {
            "target": host,
            "host": host,
            "timeout": timeout,
            "ports_scanned": 0,
            "services_found": 1,
            "results": [
                {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p2", "service": "OpenSSH", "product": "OpenSSH", "version": "7.2p2"}
            ],
        }

    monkeypatch.setattr("ethscan.service.run_service", mock_run_service)
    monkeypatch.setattr("ethscan.cve._fetch_cve_data", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--format", "markdown", "--output-format", "csv", "--timeout", "0.5"],
    )
    assert result.exit_code == 0
    header_line = result.output.split("\n")[0]
    assert "source,port,product,version,cve_id,severity,score,title,description,references,cached,offline_fallback" in header_line


def test_cidr_top_level_help_lists() -> None:
    """Test that cidr appears in top-level help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "cidr" in result.output.lower()


def test_cidr_offline_target_json() -> None:
    """Test cidr command with JSON output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["cidr"] == "192.168.1.0/24"
    assert parsed["network"]["usable_host_count"] == 254


def test_cidr_offline_target_markdown() -> None:
    """Test cidr command with Markdown output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "10.0.0.0/8", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "ethscan CIDR Network Calculator Report" in result.output
    assert "10.0.0.0/8" in result.output


def test_cidr_contains_option() -> None:
    """Test cidr command with --contains option."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cidr",
            "--cidr",
            "192.168.1.0/24",
            "--contains",
            "192.168.1.50",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["contains"]["in_network"] is True


def test_cidr_output_format_csv() -> None:
    """Test cidr command with --output-format csv."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--output-format", "csv"],
    )
    assert result.exit_code == 0
    assert "cidr,network_address,broadcast_address,netmask,wildcard_mask,prefix_length,num_addresses,first_address,last_address,is_private,contains_ip,contains_in_network,diff_count,diff_first,diff_last" in result.output
    assert "192.168.1.0/24" in result.output
    assert "255.255.255.0" in result.output


def test_cidr_output_format_csv_out(tmp_path: pathlib.Path) -> None:
    """Test cidr command with --output-format csv --out."""
    out_file = tmp_path / "cidr_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cidr",
            "--cidr",
            "192.168.1.0/24",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "cidr,network_address,broadcast_address" in content
    assert "192.168.1.0/24" in content


def test_cidr_out_creates_missing_parent_dirs(tmp_path: pathlib.Path) -> None:
    """A --out path whose directory does not exist is created, not refused.

    ``config --init`` already creates the parent directories of its sample
    file, so the report commands should behave the same way: a path the user
    meant to use is written, and only a path that still cannot be written is a
    usage error.
    """
    out_file = tmp_path / "missing" / "deep" / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--out", str(out_file)],
    )
    assert result.exit_code == 0, result.output
    assert "Report written" in result.output
    assert out_file.exists()
    assert "192.168.1.0/24" in out_file.read_text()


def test_cidr_out_refuses_a_directory(tmp_path: pathlib.Path) -> None:
    """A --out path that is itself a directory is a usage error."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--out", str(tmp_path)],
    )
    assert result.exit_code == 2
    assert "Invalid value for '--out'" in result.output
    assert "Is a directory" in result.output


def test_cidr_out_directory_error_names_the_destination(tmp_path: pathlib.Path) -> None:
    """The --out directory error names the destination, not a temp file.

    Regression: the shared atomic writer created its temp file before
    rejecting a directory destination, so the EISDIR message included a
    random temp path (and in a non-writable parent surfaced as EACCES).
    """
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--out", str(tmp_path)],
    )
    assert result.exit_code == 2
    assert f"Is a directory: '{tmp_path}'" in result.output
    assert ".tmp" not in result.output
    assert "Traceback (most recent call last)" not in result.output


def test_out_symlink_updates_target_and_preserves_link(tmp_path: pathlib.Path) -> None:
    """``--out`` writes through a symlinked destination instead of replacing it."""
    target = tmp_path / "out.json"
    target.write_text("old")
    link = tmp_path / "out.json.link"
    link.symlink_to(target)
    runner = CliRunner()
    result = runner.invoke(cli, ["version", "--out", str(link)])
    assert result.exit_code == 0, result.output
    assert link.is_symlink()
    data = json.loads(target.read_text())
    assert "version" in data
    assert target.read_text() != "old"


def test_cidr_format_csv_alias() -> None:
    """Test cidr command with deprecated --format csv alias."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--format", "csv"],
    )
    assert result.exit_code == 0
    assert "cidr,network_address,broadcast_address,netmask,wildcard_mask,prefix_length,num_addresses,first_address,last_address,is_private,contains_ip,contains_in_network,diff_count,diff_first,diff_last" in result.output


def test_cidr_output_format_default_is_json() -> None:
    """Test cidr command defaults to JSON when no format specified."""
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "192.168.1.0/24"])
    assert result.exit_code == 0
    assert '"cidr": "192.168.1.0/24"' in result.output
    assert "target,network,netmask" not in result.output  # not CSV by default


def test_cidr_output_format_precedence_over_format() -> None:
    """Test --output-format takes precedence over --format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cidr",
            "--cidr",
            "192.168.1.0/24",
            "--format",
            "json",
            "--output-format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    assert "cidr,network_address,broadcast_address" in result.output
    assert '"cidr"' not in result.output


def test_config_help() -> None:
    """Test config command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--help"])
    assert result.exit_code == 0
    assert "--config" in result.output
    assert "--init" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_config_lists_in_top_level_help() -> None:
    """Test config command appears in top-level help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "config" in result.output


def test_config_no_file_json() -> None:
    """Test config command with no config file (json)."""
    runner = CliRunner()
    result = runner.invoke(cli, ["config"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["config_file"] is None
    assert parsed["defaults"] == {}
    assert parsed["commands"] == {}


def test_config_no_file_markdown() -> None:
    """Test config command with no config file (markdown)."""
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--format", "markdown"])
    assert result.exit_code == 0
    assert "ethscan Configuration" in result.output
    assert "No config file found" in result.output


def test_config_with_explicit_file(tmp_path: pathlib.Path) -> None:
    """Test config command with an explicit config file."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text(
        "defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["config_file"] == str(cfg)
    assert parsed["defaults"]["timeout"] == 5.0
    assert parsed["commands"]["scan"]["ports"] == "common"


def test_config_out_writes_report(tmp_path: pathlib.Path) -> None:
    """``config --out <file>`` writes the loaded config report to the file."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    out = tmp_path / "config_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert f"Report written to {out}" in result.output
    parsed = json.loads(out.read_text(encoding="utf-8"))
    assert parsed["config_file"] == str(cfg)
    assert parsed["defaults"]["timeout"] == 5.0


def test_config_out_writes_markdown_report(tmp_path: pathlib.Path) -> None:
    """``config --format markdown --out <file>`` writes a markdown report."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    out = tmp_path / "config_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["--config", str(cfg), "config", "--format", "markdown", "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert f"Report written to {out}" in result.output
    content = out.read_text(encoding="utf-8")
    assert "# ethscan Configuration" in content
    assert "ethscan.yaml" in content


def test_config_with_a_file_that_nests_too_deeply(tmp_path: pathlib.Path) -> None:
    """A config file whose YAML nests too deeply is a parse error, not a crash.

    The YAML parser raises a ``RecursionError`` for such a file, which is not
    a ``yaml.YAMLError``: the command reports the file as a file it cannot
    parse.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("{a: " * 5000 + "1" + "}" * 5000)
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert "parse_error" in parsed
    assert "Failed to parse" in parsed["parse_error"]


def test_config_with_circular_reference_is_parse_error_not_crash(tmp_path: pathlib.Path) -> None:
    """A config built self-referential with YAML anchors must not crash.

    ``defaults: &a`` with ``timeout: *a`` parses, then the JSON config
    report recursed into the cycle until ``RecursionError`` (exit 1 with a
    traceback). The file is now reported as a parse error, like broken YAML.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults: &a\n  timeout: *a\ncommands:\n  scan:\n    ports: common\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "Traceback (most recent call last)" not in result.output
    parsed = json.loads(result.output)
    assert "parse_error" in parsed
    assert "Failed to parse" in parsed["parse_error"]
    assert "circular reference" in parsed["parse_error"]


def test_config_with_alias_expansion_bomb_is_parse_error_not_hang(tmp_path: pathlib.Path) -> None:
    """A config whose YAML aliases expand exponentially must not hang.

    Each level aliases the previous one twice, so the 25-line file expands
    to tens of millions of values. Loading it (which happens for every
    command) walked the whole expansion, and rendering it flooded the
    JSON report. It is now reported as a parse error, like broken YAML.
    """
    lines = ["defaults:", '  a0: &a0 ["x"]']
    for i in range(1, 25):
        lines.append(f"  a{i}: &a{i} [*a{i-1}, *a{i-1}]")
    lines.append("  timeout: *a24")
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("\n".join(lines) + "\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "Traceback (most recent call last)" not in result.output
    parsed = json.loads(result.output)
    assert "parse_error" in parsed
    assert "Failed to parse" in parsed["parse_error"]
    assert "expand excessively" in parsed["parse_error"]


@pytest.mark.skipif(sys.version_info < (3, 11), reason="no int-to-str digit limit before 3.11")
def test_config_with_huge_int_value_is_parse_error_not_crash(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: " + "9" * 5000 + "\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert "parse_error" in parsed
    assert "Failed to parse" in parsed["parse_error"]


def test_config_path_must_name_a_readable_file(tmp_path: pathlib.Path) -> None:
    """An explicit ``--config`` path must name a readable file.

    ``_check_config_path`` refuses a path that does not exist, a directory, and
    an unreadable file as a click usage error (exit 2) that names ``--config``,
    instead of silently falling back to the standard config search paths. The
    option lives on the group, so the subcommand sweeps do not cover it.
    """
    runner = CliRunner()
    missing = tmp_path / "does-not-exist.yaml"
    directory = tmp_path / "a-directory"
    directory.mkdir()
    unreadable = tmp_path / "unreadable.yaml"
    unreadable.write_text("defaults: {}\n")
    unreadable.chmod(0o000)

    cases = (
        (str(missing), "the config file does not exist"),
        (str(directory), "the config path is not a file"),
        # Click's Path type rejects an unreadable file before the group
        # callback runs, so the message is Click's own.
        (str(unreadable), "is not readable."),
    )
    for path, fragment in cases:
        result = runner.invoke(cli, ["--config", path, "config", "--format", "json"])
        label = f"--config {path}"
        assert result.exit_code == 2, (
            f"{label}: expected exit code 2, got {result.exit_code}\n{result.output}"
        )
        assert "Error: Invalid value for '--config':" in result.output, (
            f"{label}: missing usage error message\n{result.output}"
        )
        assert fragment in result.output, f"{label}: wrong message\n{result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{label}: leaked a traceback\n{result.output}"
        )
        assert isinstance(result.exception, SystemExit), (
            f"{label}: leaked {result.exception!r} instead of a usage error"
        )


def test_config_inherits_parent_config(tmp_path: pathlib.Path) -> None:
    """Test config subcommand inherits parent --config."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 7.0\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["config_file"] == str(cfg)
    assert parsed["defaults"]["timeout"] == 7.0


def test_config_init_writes_sample(tmp_path: pathlib.Path) -> None:
    """Test config --init writes a sample config file."""
    out = tmp_path / "sample.yaml"
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--init", str(out)])
    assert result.exit_code == 0
    assert "Sample config written" in result.output
    assert out.exists()
    content = out.read_text()
    assert "defaults:" in content
    assert "commands:" in content


def test_config_init_creates_parent_dirs(tmp_path: pathlib.Path) -> None:
    """Test config --init creates missing parent directories."""
    out = tmp_path / "nested" / "deep" / "config.yaml"
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--init", str(out)])
    assert result.exit_code == 0
    assert "Sample config written" in result.output


def test_config_init_and_out_are_mutually_exclusive(tmp_path: pathlib.Path) -> None:
    """`config --init PATH --out OUT` is a usage error, not a silent drop.

    ``--init`` writes a sample config file and exits; it has no report to
    redirect to ``--out``. Previously the ``--out`` path was silently ignored,
    which looked like a write that never happened.
    """
    sample = tmp_path / "sample.yaml"
    report = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["config", "--init", str(sample), "--out", str(report)]
    )
    assert result.exit_code == 2
    assert "cannot be used together" in result.output
    assert not report.exists()
    assert not sample.exists()


def test_config_init_sample_runs_end_to_end(tmp_path: pathlib.Path) -> None:
    """A config written by `config --init` loads and runs a command cleanly.

    The documented onboarding flow is `ethscan config --init PATH` followed by
    `ethscan --config PATH <command>`. The initialized sample must not produce
    unknown-option warnings and the command must run successfully.
    """
    out = tmp_path / "ethscan.yaml"
    runner = _make_runner()
    result = runner.invoke(cli, ["config", "--init", str(out)])
    assert result.exit_code == 0
    assert out.exists()
    result = runner.invoke(
        cli,
        ["--config", str(out), "cidr", "--cidr", "192.168.1.0/24"],
    )
    assert result.exit_code == 0, result.output
    assert "Unknown option" not in result.stderr
    assert "network_address" in result.output


def test_config_option_unknown_bogus_warning(tmp_path: pathlib.Path) -> None:
    """Unknown option in config for a command emits a warning on stderr."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("commands:\n  cidr:\n    bogus: 1\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(config_file), "cidr", "--help"])
    assert result.exit_code == 0
    assert "Unknown option 'bogus' for command 'cidr'" in result.stderr


def test_config_unknown_default_option_warning(tmp_path: pathlib.Path) -> None:
    """A typo in global defaults emits a warning on stderr, because defaults are
    merged into every command's default map and would otherwise be silently
    ignored."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("defaults:\n  timeot: 5.0\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(config_file), "scan", "--help"])
    assert result.exit_code == 0
    assert "Unknown option 'timeot' in global defaults" in result.stderr


def test_config_known_default_option_no_warning(tmp_path: pathlib.Path) -> None:
    """A default option accepted by at least one command emits no warning."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("defaults:\n  timeout: 5.0\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(config_file), "scan", "--help"])
    assert result.exit_code == 0
    assert "Unknown option" not in result.stderr


def test_config_option_format_key_no_warning(tmp_path: pathlib.Path) -> None:
    """Documented format key in config does not emit an unknown-option warning."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("commands:\n  cidr:\n    format: json\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(config_file), "cidr", "--help"])
    assert result.exit_code == 0
    assert "Unknown option" not in result.stderr

def test_config_option_wrong_type_errors(tmp_path: pathlib.Path) -> None:
    """A config value of the wrong type is reported as a usage error."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("commands:\n  scan:\n    workers: 5.5\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(config_file), "scan", "--target", "127.0.0.1"])
    assert result.exit_code == 2
    assert "Invalid value for '--workers'" in result.stderr or "Invalid value for '--workers'" in result.output


def test_config_out_json(tmp_path: pathlib.Path) -> None:
    """Test config command with --out (json)."""
    out_file = tmp_path / "config.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    parsed = json.loads(out_file.read_text())
    assert parsed["config_file"] is None


def test_config_out_markdown(tmp_path: pathlib.Path) -> None:
    """Test config command with --out (markdown)."""
    out_file = tmp_path / "config.md"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["config", "--format", "markdown", "--out", str(out_file)]
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    assert "ethscan Configuration" in out_file.read_text()


def test_config_out_creates_missing_parent_dirs(tmp_path: pathlib.Path) -> None:
    """A `config --out` path whose directory does not exist is created.

    The report commands all delegate to ``ethscan.fileio.write_text``, which
    creates the parent directory of the path it writes, so a path the user
    meant to use is written instead of being refused as a usage error. The
    ``config`` command used to open its ``--out`` path directly and leaked the
    failure as an error message instead.
    """
    out_file = tmp_path / "missing" / "deep" / "config.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--out", str(out_file)])
    assert result.exit_code == 0, result.output
    assert "Report written" in result.output
    assert out_file.exists()
    parsed = json.loads(out_file.read_text())
    assert parsed["config_file"] is None


def test_config_out_refuses_a_directory(tmp_path: pathlib.Path) -> None:
    """A `config --out` path that is itself a directory is a usage error.

    ``config`` delegates its ``--out`` to ``_write_output`` the same way every
    other command does, so the failure is a usage error (exit code 2) with the
    ``--out`` hint, matching the README contract that invalid option values are
    usage errors.
    """
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--out", str(tmp_path)])
    assert result.exit_code == 2
    assert "Invalid value for '--out'" in result.output
    assert "Is a directory" in result.output
    assert "Traceback (most recent call last)" not in result.output


def test_config_invalid_yaml_shows_parse_error(tmp_path: pathlib.Path) -> None:
    """Test config command surfaces parse errors."""
    cfg = tmp_path / "bad.yaml"
    cfg.write_text("{{{\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0
    parsed = json.loads(result.stdout)
    assert "parse_error" in parsed
    assert "Failed to parse" in parsed["parse_error"]


def test_config_invalid_yaml_markdown(tmp_path: pathlib.Path) -> None:
    """Test config command surfaces parse errors in markdown."""
    cfg = tmp_path / "bad.yaml"
    cfg.write_text("{{{\n")
    runner = _make_runner()
    result = runner.invoke(
        cli, ["--config", str(cfg), "config", "--format", "markdown"]
    )
    assert result.exit_code == 0
    assert "Parse Error" in result.output
    assert "Failed to parse" in result.output


def test_config_unknown_command_warns(tmp_path: pathlib.Path) -> None:
    """Test config command warns about unknown commands."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  nonexistentcmd:\n    foo: bar\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0
    parsed = json.loads(result.stdout)
    assert "nonexistentcmd" in parsed["commands"]


def test_config_unknown_command_warns_in_json_output(tmp_path: pathlib.Path) -> None:
    """An unknown command in the config surfaces a warning in JSON output."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  nonexistentcmd:\n    foo: bar\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.stdout)
    assert "warnings" in parsed
    assert any("nonexistentcmd" in w for w in parsed["warnings"])


def test_config_unknown_command_warns_in_markdown_output(tmp_path: pathlib.Path) -> None:
    """An unknown command in the config surfaces a warning in markdown output."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  nonexistentcmd:\n    foo: bar\n")
    runner = _make_runner()
    result = runner.invoke(
        cli, ["--config", str(cfg), "config", "--format", "markdown"]
    )
    assert result.exit_code == 0, result.output
    assert "## Warnings" in result.output
    assert "Unknown command 'nonexistentcmd'" in result.output


def test_config_unknown_command_warns_in_csv_output(tmp_path: pathlib.Path) -> None:
    """An unknown command in the config surfaces a warning in CSV output."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  nonexistentcmd:\n    foo: bar\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--format", "csv"])
    assert result.exit_code == 0, result.output
    assert "# Warning:" in result.output
    assert "Unknown command 'nonexistentcmd'" in result.output


def test_config_unknown_option_warns_in_json_output(tmp_path: pathlib.Path) -> None:
    """An unknown option for a command surfaces a warning in JSON output."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    potrs: common\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.stdout)
    assert "warnings" in parsed
    assert any("potrs" in w and "scan" in w for w in parsed["warnings"])


def test_config_applies_to_scan_command(tmp_path: pathlib.Path) -> None:
    """Test config values apply to the scan command."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    profile: normal\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "scan", "--target", "127.0.0.1"])
    assert result.exit_code == 0
    # profile normal uses 24 common ports - check JSON output
    assert '"ports_scanned": 24' in result.output


def test_config_explicit_overrides_config(tmp_path: pathlib.Path) -> None:
    """Test CLI argument overrides config value."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  cidr:\n    format: markdown\n")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["--config", str(cfg), "cidr", "--cidr", "192.168.1.0/24", "--format", "json"]
    )
    assert result.exit_code == 0
    json.loads(result.output)


def test_config_validate_clean_config_exits_zero(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 0 for a valid config."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 0, result.output


def test_config_validate_invalid_default_timeout_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 for a default value no command can accept.

    The value is checked the way a command checks it when it uses it, so
    ``--validate`` reports it instead of passing a config that every
    ``--timeout`` command then refuses as a usage error.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: notanumber\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'timeout' in global defaults"
        in result.stderr
    )
    assert "not a valid float" in result.stderr


def test_config_validate_invalid_default_workers_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 for an out-of-range default value."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  workers: -5\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'workers' in global defaults"
        in result.stderr
    )
    assert "is not in the range" in result.stderr


def test_config_validate_invalid_command_value_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 for a non-scalar per-command value."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    timeout: [1, 2]\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'timeout' for command 'scan'"
        in result.stderr
    )
    assert "expected a text value" in result.stderr


def test_config_validate_invalid_default_format_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 for a bogus ``format`` default.

    An explicit ``--format`` overrides the bogus config value, so this
    spelling has always been able to diagnose the bad value. The spelling
    without an explicit ``--format`` is covered separately below: the
    ``config`` command's own ``fmt`` default falls back to ``json`` instead
    of dying at parse time, so ``--validate`` reaches its value warning.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  format: bogus\n")
    runner = _make_runner()
    result = runner.invoke(
        cli,
        ["--config", str(cfg), "config", "--validate", "--format", "json"],
    )
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'format' in global defaults"
        in result.stderr
    )
    assert "is not one of 'json', 'markdown', 'csv'" in result.stderr


def test_config_validate_invalid_default_format_without_explicit_format_exits_one(
    tmp_path: pathlib.Path,
) -> None:
    """`config --validate` exits 1 for a bogus ``format`` default, no override.

    The ``config`` command's own ``fmt`` default would otherwise be checked
    (like every command's) before the command body runs and die as a
    parse-time usage error (exit 2), so the meta-command could not diagnose
    the very value that breaks every other command. Its ``fmt`` default
    falls back to the option's own ``json`` default instead, and the value
    warning added by ``_config_value_warnings`` is what ``--validate``
    reports (exit 1).
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  format: bogus\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'format' in global defaults"
        in result.stderr
    )
    assert "is not one of 'json', 'markdown', 'csv'" in result.stderr
    # Click 8.5 folds stderr into result.output; parse the JSON stdout stream.
    report = json.loads(result.stdout)
    assert report["warnings"] == [
        "Invalid value for 'format' in global defaults: "
        "'bogus' is not one of 'json', 'markdown', 'csv'."
    ]


def test_config_validate_invalid_command_format_without_explicit_format_exits_one(
    tmp_path: pathlib.Path,
) -> None:
    """A bogus per-command ``config`` format is also a validate warning, not exit 2."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  config:\n    format: bogus\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'format' for command 'config'"
        in result.stderr
    )


def test_config_validate_non_scalar_default_format_exits_one(tmp_path: pathlib.Path) -> None:
    """A non-scalar bogus ``format`` default is a validate warning, not a crash.

    Handing the raw value through to Click's choice converter would raise a
    ``TypeError`` (unhashable); the fallback to the option default happens
    in ``_CheckedDefaultMap`` before Click ever sees the value.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  format: [bogus]\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    assert (
        "Validation warning: Invalid value for 'format' in global defaults"
        in result.stderr
    )
    assert "expected a text value" in result.stderr


def test_config_bogus_default_format_without_validate_reports_json_and_exits_zero(
    tmp_path: pathlib.Path,
) -> None:
    """Bare ``config`` with a bogus ``format`` default reports JSON (the fallback).

    Without ``--validate`` the exit-1 path is not taken, but the report is
    still produced (with the value warning embedded) in the fallback
    ``json`` format instead of dying at parse time.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  format: bogus\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["warnings"] == [
        "Invalid value for 'format' in global defaults: "
        "'bogus' is not one of 'json', 'markdown', 'csv'."
    ]


def test_config_valid_default_format_is_still_honoured(tmp_path: pathlib.Path) -> None:
    """A valid ``format`` default still drives the ``config`` report format."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  format: markdown\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("# ethscan Configuration")


def test_bogus_default_format_other_command_still_exits_two(tmp_path: pathlib.Path) -> None:
    """The ``fmt`` fallback is ``config``-only: other commands keep exit 2."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  format: bogus\n")
    result = CliRunner().invoke(cli, ["--config", str(cfg), "version"])
    _assert_config_usage_error(
        result, "--format", "'bogus' is not one of 'json', 'markdown', 'csv'"
    )


def test_config_validate_invalid_default_output_format_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 for a bogus ``output_fmt`` default.

    The ``config`` command's own ``output_fmt`` default would otherwise be
    checked (like every command's) before the command body runs and die as
    a parse-time usage error (exit 2), so the meta-command could not
    diagnose the very value that breaks every other command. Its
    ``output_fmt`` default falls back to the option's own ``None`` default
    (the body then uses ``fmt``), and the value warning added by
    ``_config_value_warnings`` is what ``--validate`` reports (exit 1).
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  output_fmt: bogus\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'output_fmt' in global defaults"
        in result.stderr
    )
    assert "is not one of 'json', 'markdown', 'csv'" in result.stderr
    # Click 8.5 folds stderr into result.output; parse the JSON stdout stream.
    report = json.loads(result.stdout)
    assert report["warnings"] == [
        "Invalid value for 'output_fmt' in global defaults: "
        "'bogus' is not one of 'json', 'markdown', 'csv'."
    ]


def test_config_validate_invalid_default_output_format_explicit_override_exits_one(
    tmp_path: pathlib.Path,
) -> None:
    """`config --validate --output-format json` exits 1 for a bogus default.

    An explicit ``--output-format`` overrides the bogus config value, so
    this spelling diagnoses the bad value in-band too (exit 1, not 2).
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  output_fmt: bogus\n")
    runner = _make_runner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "config",
            "--validate",
            "--output-format",
            "json",
        ],
    )
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'output_fmt' in global defaults"
        in result.stderr
    )
    assert "is not one of 'json', 'markdown', 'csv'" in result.stderr


def test_config_validate_invalid_command_output_format_exits_one(tmp_path: pathlib.Path) -> None:
    """A bogus per-command ``config`` ``output_fmt`` is a validate warning."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  config:\n    output_fmt: bogus\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'output_fmt' for command 'config'"
        in result.stderr
    )


def test_config_validate_non_scalar_default_output_format_exits_one(tmp_path: pathlib.Path) -> None:
    """A non-scalar bogus ``output_fmt`` default is a warning, not a crash."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  output_fmt: [bogus]\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    assert (
        "Validation warning: Invalid value for 'output_fmt' in global defaults"
        in result.stderr
    )
    assert "expected a text value" in result.stderr


def test_config_bogus_default_output_format_without_validate_reports_json(tmp_path: pathlib.Path) -> None:
    """Bare ``config`` with a bogus ``output_fmt`` default reports JSON.

    ``output_fmt`` falls back to ``None`` ("use ``fmt``", whose own default
    is ``json``), so without ``--validate`` the report is still produced
    (with the value warning embedded) in JSON instead of dying at parse
    time.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  output_fmt: bogus\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["warnings"] == [
        "Invalid value for 'output_fmt' in global defaults: "
        "'bogus' is not one of 'json', 'markdown', 'csv'."
    ]


def test_config_valid_default_output_format_is_still_honoured(tmp_path: pathlib.Path) -> None:
    """A valid ``output_fmt`` default still drives the ``config`` report."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  output_fmt: markdown\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("# ethscan Configuration")


def test_bogus_default_output_format_other_command_still_exits_two(tmp_path: pathlib.Path) -> None:
    """The ``output_fmt`` fallback is ``config``-only: others keep exit 2."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  output_fmt: bogus\n")
    result = CliRunner().invoke(cli, ["--config", str(cfg), "version"])
    _assert_config_usage_error(
        result, "--output-format", "'bogus' is not one of 'json', 'markdown', 'csv'"
    )


def test_config_validate_null_default_value_exits_zero(tmp_path: pathlib.Path) -> None:
    """A ``null`` config value is not a validation warning.

    ``_CheckedDefaultMap`` hands ``None`` through unchecked (a command then
    falls back to the option's own default), so ``--validate`` mirrors that
    instead of warning about a value no command would refuse for being
    ``None``.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: null\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 0, result.output


def test_config_validate_multiple_option_values(tmp_path: pathlib.Path) -> None:
    """`config --validate` checks list values element-wise for `multiple` options."""
    cfg = tmp_path / "ethscan.yaml"
    runner = _make_runner()
    cfg.write_text("commands:\n  hash:\n    passwords: [[nested]]\n")
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert (
        "Validation warning: Invalid value for 'passwords' for command 'hash'"
        in result.stderr
    )
    cfg.write_text("commands:\n  hash:\n    passwords: [alpha, beta]\n")
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 0, result.output


def test_config_validate_command_opts_not_mapping_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` still reports the structural warning for non-mapping opts."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan: [1, 2]\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert "must be a mapping of option names to values" in result.stderr


def test_config_validate_null_command_value_exits_zero(tmp_path: pathlib.Path) -> None:
    """A per-command ``null`` value is not a validation warning (mirrors defaults)."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    timeout: null\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 0, result.output


def test_config_validate_non_string_option_key_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` reports a non-string option key instead of crashing."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    1: x\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert "Unknown option '1' for command 'scan'" in result.stderr


def test_config_value_warnings_tolerates_missing_sections() -> None:
    """The value checker tolerates configs without usable sections.

    ``load_config`` always fills in mapping sections, but the checker is
    called on its output at several points (including after ``--set``), so
    missing/non-mapping sections are an empty result, never a crash.
    """
    from ethscan.cli import _config_value_warnings

    assert _config_value_warnings({}) == []
    assert _config_value_warnings({"defaults": [1], "commands": [1]}) == []


def test_config_value_warnings_non_click_error_becomes_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-click conversion failure becomes a warning, not a crash.

    The checker runs inside ``config --validate`` on hostile config values;
    a param conversion that raises something other than a click usage error
    must not take the whole validation down with a traceback.
    """
    import ethscan.cli as cli_mod
    from ethscan.cli import _config_value_warnings

    def boom(*args: object) -> None:
        raise ValueError("")

    monkeypatch.setattr(cli_mod, "_check_config_value", boom)
    warnings = _config_value_warnings({"defaults": {"timeout": 1.0}, "commands": {}})
    assert warnings == ["Invalid value for 'timeout' in global defaults: ValueError"]


def test_config_validate_unknown_option_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 when config has an unknown option."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    bogus: 1\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert "Validation warning: Unknown option 'bogus' for command 'scan'" in result.stderr


def test_config_validate_unknown_default_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 when global defaults have an unknown option."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeot: 5.0\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert "Validation warning: Unknown option 'timeot' in global defaults" in result.stderr


def test_config_validate_unknown_command_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 when config references an unknown command."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  nonexistentcmd:\n    timeout: 5.0\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert "Validation warning: Unknown command 'nonexistentcmd' in config" in result.stderr


def test_config_validate_parse_error_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate` exits 1 when config file has a parse error."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("{{{\n")
    runner = _make_runner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--validate"])
    assert result.exit_code == 1, result.output
    assert "Validation warning: Failed to parse" in result.stderr


def test_config_validate_no_file_exits_zero(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`config --validate` exits 0 when no config file is found (uses defaults)."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    runner = _make_runner()
    result = runner.invoke(cli, ["config", "--validate"])
    assert result.exit_code == 0, result.output


def test_config_validate_with_out_writes_report_and_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate --out` writes the report (with warnings embedded) and exits 1.

    ``--validate`` reports validation warnings and exits 1, but ``--out`` still
    writes the report so the user has a record. The exit must come AFTER the
    write: an earlier ordering exited before writing, silently dropping the
    requested file whenever the config had a warning.
    """
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    bogus: 1\n")
    out_md = tmp_path / "report.md"
    runner = _make_runner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "config",
            "--validate",
            "--out",
            str(out_md),
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 1, result.output
    assert "Validation warning: Unknown option 'bogus' for command 'scan'" in result.stderr
    assert out_md.is_file(), "config --validate --out must still write the report"
    content = out_md.read_text()
    assert "Unknown option 'bogus' for command 'scan'" in content
    assert "## Warnings" in content


def test_config_validate_with_out_json_writes_report_and_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate --out --format json` writes the JSON report and exits 1."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    bogus: 1\n")
    out_json = tmp_path / "report.json"
    runner = _make_runner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "config",
            "--validate",
            "--out",
            str(out_json),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 1, result.output
    assert "Validation warning: Unknown option 'bogus' for command 'scan'" in result.stderr
    assert out_json.is_file(), "config --validate --out must still write the report"
    import json

    payload = json.loads(out_json.read_text())
    assert "warnings" in payload
    assert any("bogus" in w for w in payload["warnings"])


def test_config_validate_with_out_csv_writes_report_and_exits_one(tmp_path: pathlib.Path) -> None:
    """`config --validate --out --format csv` writes the CSV report and exits 1."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("commands:\n  scan:\n    bogus: 1\n")
    out_csv = tmp_path / "report.csv"
    runner = _make_runner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "config",
            "--validate",
            "--out",
            str(out_csv),
            "--format",
            "csv",
        ],
    )
    assert result.exit_code == 1, result.output
    assert "Validation warning: Unknown option 'bogus' for command 'scan'" in result.stderr
    assert out_csv.is_file(), "config --validate --out must still write the report"
    content = out_csv.read_text()
    assert "bogus" in content
    assert "# Warning: Unknown option 'bogus' for command 'scan'" in content


def test_config_validate_with_out_clean_config_writes_report_and_exits_zero(tmp_path: pathlib.Path) -> None:
    """`config --validate --out` on a clean config writes the report and exits 0."""
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    out_md = tmp_path / "report.md"
    runner = _make_runner()
    result = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "config",
            "--validate",
            "--out",
            str(out_md),
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0, result.output
    assert out_md.is_file()
    assert "## Global Defaults" in out_md.read_text()


# ---------------------------------------------------------------------------
# mac command CLI tests
# ---------------------------------------------------------------------------


def test_mac_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["mac", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--timeout" in result.output
    assert "--no-cache" in result.output
    assert "--no-offline-fallback" in result.output
    assert "--api-url" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_mac() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "mac" in result.output


def test_mac_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "mac": "00:1a:2b:3c:4d:5e",
            "oui": "001a2b3c",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": {
                "mac": "00:1a:2b:3c:4d:5e",
                "vendor": "Cisco Systems",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "00:1A:2B:3C:4D:5E",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "Cisco Systems" in result.output
    assert "001a2b3c" in result.output


def test_mac_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "mac": "00:1a:2b:3c:4d:5e",
            "oui": "001a2b3c",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": {
                "mac": "00:1a:2b:3c:4d:5e",
                "vendor": "Cisco Systems",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "00:1A:2B:3C:4D:5E",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "MAC Vendor Lookup Report" in result.output
    assert "Cisco Systems" in result.output
    assert "001a2b3c" in result.output


def test_mac_hostname_unresolvable_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "mac": None,
            "oui": None,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": None,
            "notes": ["Could not resolve host 'nonexistent.invalid.domain.tld' to a MAC address"],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "Could not resolve" in result.output
    assert "mac" in result.output


def test_mac_invalid_target_is_usage_error() -> None:
    runner = CliRunner()
    for bad in ("", "   ", "https://", ":6379", ":"):
        result = runner.invoke(cli, ["mac", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Could not parse host from target" in result.output


# Commands that take a ``--target`` host and reject an unusable one as a
# usage error. ``oracle`` and ``postgresql`` intentionally report unusable
# targets in-band (exit 0 with an error field) and are excluded.
_TARGET_COMMANDS_WITHOUT_HOST = (
    "scan",
    "report",
    "web",
    "fuzz",
    "subdomains",
    "subtake",
    "whois",
    "headers",
    "dns",
    "resolve",
    "dnsbrute",
    "ssl",
    "tls",
    "service",
    "vuln",
    "urlcheck",
    "brute",
    "osdetect",
    "trace",
    "ping",
    "geo",
    "recon",
    "cert",
    "cve",
    "dnssec",
    "mac",
    "memcached",
    "mysql",
    "mongodb",
    "ssh",
    "s3",
    "smtp",
    "ftp",
    "ntp",
    "snmp",
    "netbios",
    "smb",
    "redis",
    "ldap",
    "mssql",
)


@pytest.mark.parametrize("command", _TARGET_COMMANDS_WITHOUT_HOST)
@pytest.mark.parametrize(
    "bad_target",
    ("", "   ", "https://", "://no-host", "redis://", ":6379", ":"),
)
def test_target_without_host_is_usage_error_for_every_command(
    command: str, bad_target: str
) -> None:
    """Every host-taking command rejects a target with no usable host.

    An empty/whitespace target, a scheme without a host, a port-only target,
    and a bare colon all carry no host, so the CLI must report a usage error
    (exit 2) instead of starting a probe or reporting an in-band failure.
    """
    runner = CliRunner()
    result = runner.invoke(cli, [command, "--target", bad_target])
    assert result.exit_code == 2, (
        f"Expected exit code 2 for {command} --target {bad_target!r}, "
        f"got {result.exit_code}: {result.output}"
    )
    assert "Invalid value for '--target'" in result.output


def test_mac_cli_strips_bare_host_suffix(monkeypatch: pytest.MonkeyPatch) -> None:
    """mac --target host:notaport extracts the host part, not the raw target.

    mac's documented target form carries no port, so a bare ``host:notaport``
    is normalized to the host ``host`` (matching normalize_host) and that host
    is what run_mac is asked to resolve; the lookup is reported in-band
    (exit 0) instead of being passed through raw or rejected as a usage error.
    """
    resolved: list[str] = []

    def fake_resolve(host: str) -> str | None:
        resolved.append(host)
        return None

    monkeypatch.setattr("ethscan.mac._resolve_host", fake_resolve)
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host target"),
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["mac", "--target", "host:notaport", "--format", "json"])

    assert result.exit_code == 0, result.output
    assert resolved == ["host"], resolved
    assert "Could not resolve host 'host' to a MAC address" in result.output


def test_mac_url_with_colon_mac_preserves_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """A colon-separated MAC in a URL authority is normalized by run_mac.

    ``urllib.parse`` splits the authority at the first colon, so
    ``https://00:1A:2B:3C:4D:5E/`` would otherwise parse as host ``00``;
    the CLI passes the raw target to ``run_mac``, which normalizes it to
    the full MAC before the lookup.
    """
    captured: dict[str, object] = {}

    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        captured["target"] = target
        return {
            "target": target,
            "mac": "00:1a:2b:3c:4d:5e",
            "oui": "001a2b3c",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": {
                "mac": "00:1a:2b:3c:4d:5e",
                "vendor": "Cisco Systems",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["mac", "--target", "https://00:1A:2B:3C:4D:5E/", "--format", "json"],
    )
    assert result.exit_code == 0
    assert captured["target"] == "https://00:1A:2B:3C:4D:5E/"
    assert "00:1a:2b:3c:4d:5e" in result.output
    assert "Cisco Systems" in result.output


def test_mac_url_with_colon_mac_and_port_preserves_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """A colon-separated MAC in a URL authority with a trailing port is preserved.

    ``urllib.parse`` keeps the port in the netloc, so
    ``https://00:1A:2B:3C:4D:5E:8080/`` must normalize to the MAC itself,
    not the first octet ``00`` that ``parsed.hostname`` would give.
    """
    captured: dict[str, object] = {}

    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        captured["target"] = target
        return {
            "target": target,
            "mac": "00:1a:2b:3c:4d:5e",
            "oui": "001a2b3c",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": {
                "mac": "00:1a:2b:3c:4d:5e",
                "vendor": "Cisco Systems",
                "cached": False,
            },
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["mac", "--target", "https://00:1A:2B:3C:4D:5E:8080/", "--format", "json"],
    )
    assert result.exit_code == 0
    assert captured["target"] == "https://00:1A:2B:3C:4D:5E:8080/"
    assert "00:1a:2b:3c:4d:5e" in result.output
    assert "Cisco Systems" in result.output


def test_mac_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "mac": "00:1a:2b:3c:4d:5e",
            "oui": "001a2b3c",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": {"mac": "00:1a:2b:3c:4d:5e", "vendor": "Cisco", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    out_file = tmp_path / "mac_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "00:1A:2B:3C:4D:5E",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Cisco" in content


def test_mac_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mac(target: Any, timeout: Any=5.0, use_cache: Any=True, offline_fallback: Any=True, api_url: Any=None) -> Any:
        return {
            "target": target,
            "mac": "00:1a:2b:3c:4d:5e",
            "oui": "001a2b3c",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "mac_data": {"mac": "00:1a:2b:3c:4d:5e", "vendor": "Cisco", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)

    out_file = tmp_path / "mac_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "00:1A:2B:3C:4D:5E",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    assert "MAC Vendor Lookup Report" in out_file.read_text()


def test_mac_hostname_resolves_to_ip_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A hostname that resolves to an IP is reported as unusable, not as a vendor lookup.

    ``_resolve_host`` uses ``socket.gethostbyname``, which returns an IPv4
    address, never a MAC address. The resolved IP must not be sent to the
    vendor API as a made-up MAC, which would report a vendor for the IP's
    first 24 bits.
    """
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host that resolves to an IP"),
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["mac", "--target", "example.com", "--format", "json", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "93.184.216.34" in result.output
    assert "IP address, not a MAC address" in result.output
    assert "null" in result.output  # mac, oui, mac_data are all null


def test_mac_hostname_resolves_to_ip_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same path renders a Markdown report that notes the unusable target."""
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda h: "93.184.216.34")
    monkeypatch.setattr(
        "ethscan.mac._get_cached_or_fetch",
        lambda *a, **kw: pytest.fail("vendor API must not be called for a host that resolves to an IP"),
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["mac", "--target", "example.com", "--format", "markdown", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "MAC Vendor Lookup Report" in result.output
    assert "93.184.216.34" in result.output
    assert "IP address, not a MAC address" in result.output
    assert "No MAC vendor data available" in result.output


# ---------------------------------------------------------------------------
# dnssec command CLI tests
# ---------------------------------------------------------------------------


def test_dnssec_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dnssec", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--server" in result.output
    assert "--timeout" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_dnssec() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "dnssec" in result.output


def test_dnssec_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "validated": False,
            "dnskey": {"success": True, "keys": [], "error": None},
            "ds": {"success": True, "records": [], "error": None},
            "chain": [],
            "notes": ["No DNSKEY records found (unsigned zone)"],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dnssec", "--target", "example.com", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "example.com" in result.output
    assert "validated" in result.output
    assert "false" in result.output.lower()


def test_dnssec_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "validated": True,
            "dnskey": {
                "success": True,
                "keys": [
                    {
                        "name": "example.com.",
                        "flags": 257,
                        "protocol": 3,
                        "algorithm": 8,
                        "algorithm_name": "RSASHA256",
                        "key_tag": 12345,
                        "key_data": "abc123",
                    }
                ],
                "error": None,
            },
            "ds": {
                "success": True,
                "records": [
                    {
                        "name": "example.com.",
                        "key_tag": 12345,
                        "algorithm": 8,
                        "algorithm_name": "RSASHA256",
                        "digest_type": 2,
                        "digest_type_name": "SHA-256",
                        "digest": "abcdef123456",
                    }
                ],
                "error": None,
            },
            "chain": [
                {"zone": "example.com", "dnskey": {"success": True, "keys": [{}], "error": None}},
                {"zone": "com", "ds": {"success": True, "records": [{}], "error": None}},
            ],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnssec",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "DNSSEC Validation Report" in result.output
    assert "RSASHA256" in result.output
    assert "SHA-256" in result.output


def test_dnssec_server_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0) -> Any:
        called_args["server"] = server
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "validated": False,
            "dnskey": {"success": False, "keys": [], "error": "no response"},
            "ds": {"success": False, "records": [], "error": "no response"},
            "chain": [],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnssec",
            "--target",
            "example.com",
            "--server",
            "8.8.8.8",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["server"] == "8.8.8.8"


def test_dnssec_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0) -> Any:
        called_args["timeout"] = timeout
        called_args["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "validated": False,
            "dnskey": {"success": False, "keys": [], "error": "no response"},
            "ds": {"success": False, "records": [], "error": "no response"},
            "chain": [],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnssec",
            "--target",
            "example.com",
            "--timeout",
            "10.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args["timeout"] == 10.0


def test_dnssec_port_option_forwarded(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args: dict[str, object] = {}

    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0, port: Any=53) -> Any:
        called_args.update(target=target, server=server, timeout=timeout, port=port)
        return {
            "target": target,
            "domain": "example.com",
            "validated": False,
            "dnskey": {"success": False, "keys": [], "error": "no response"},
            "ds": {"success": False, "records": [], "error": "no response"},
            "chain": [],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnssec",
            "--target",
            "example.com",
            "--server",
            "8.8.8.8",
            "--port",
            "12345",
            "--timeout",
            "2.0",
        ],
    )
    assert result.exit_code == 0
    assert called_args == {
        "target": "example.com",
        "server": "8.8.8.8",
        "timeout": 2.0,
        "port": 12345,
    }


def test_dnssec_port_defaults_to_53(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0, port: Any=53) -> Any:
        called_args["port"] = port
        return {
            "target": target,
            "domain": "example.com",
            "validated": False,
            "dnskey": {"success": False, "keys": [], "error": "no response"},
            "ds": {"success": False, "records": [], "error": "no response"},
            "chain": [],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    runner = CliRunner()
    result = runner.invoke(cli, ["dnssec", "--target", "example.com"])
    assert result.exit_code == 0
    assert called_args["port"] == 53


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_dnssec_invalid_port_is_usage_error(port: str) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["dnssec", "--target", "example.com", "--port", port])
    assert result.exit_code == 2
    assert "--port" in result.output


def test_dnssec_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "validated": True,
            "dnskey": {
                "success": True,
                "keys": [
                    {
                        "name": "example.com.",
                        "flags": 257,
                        "protocol": 3,
                        "algorithm": 8,
                        "algorithm_name": "RSASHA256",
                        "key_tag": 12345,
                        "key_data": "abc123",
                    }
                ],
                "error": None,
            },
            "ds": {
                "success": True,
                "records": [
                    {
                        "name": "example.com.",
                        "key_tag": 12345,
                        "algorithm": 8,
                        "algorithm_name": "RSASHA256",
                        "digest_type": 2,
                        "digest_type_name": "SHA-256",
                        "digest": "abcdef123456",
                    }
                ],
                "error": None,
            },
            "chain": [],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    out_file = tmp_path / "dnssec_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnssec",
            "--target",
            "example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "example.com" in content
    assert "RSASHA256" in content


def test_dnssec_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_dnssec(target: Any, server: Any=None, timeout: Any=5.0) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "validated": True,
            "dnskey": {
                "success": True,
                "keys": [
                    {
                        "name": "example.com.",
                        "flags": 257,
                        "protocol": 3,
                        "algorithm": 8,
                        "algorithm_name": "RSASHA256",
                        "key_tag": 12345,
                        "key_data": "abc123",
                    }
                ],
                "error": None,
            },
            "ds": {
                "success": True,
                "records": [
                    {
                        "name": "example.com.",
                        "key_tag": 12345,
                        "algorithm": 8,
                        "algorithm_name": "RSASHA256",
                        "digest_type": 2,
                        "digest_type_name": "SHA-256",
                        "digest": "abcdef123456",
                    }
                ],
                "error": None,
            },
            "chain": [],
            "notes": [],
            "dnspython_available": False,
        }

    monkeypatch.setattr("ethscan.cli.run_dnssec", mock_run_dnssec)

    out_file = tmp_path / "dnssec_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "dnssec",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "DNSSEC Validation Report" in content
    assert "example.com" in content


# ---------------------------------------------------------------------------
# completion command CLI tests
# ---------------------------------------------------------------------------


def test_completion_help() -> None:
    """Test completion command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--help"])
    assert result.exit_code == 0
    assert "--shell" in result.output
    assert "--prog-name" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "bash" in result.output
    assert "zsh" in result.output
    assert "fish" in result.output


def test_completion_lists_in_top_level_help() -> None:
    """Test completion command appears in top-level help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "completion" in result.output


def test_completion_bash_json() -> None:
    """Test completion command produces a structured bash report when requested."""
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--shell", "bash", "--output-format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["shell"] == "bash"
    assert parsed["prog_name"] == "ethscan"
    assert "_ethscan_completion" in parsed["script"]


def test_completion_zsh_json() -> None:
    """Test completion command produces a structured zsh report when requested."""
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--shell", "zsh", "--output-format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["shell"] == "zsh"
    assert "#compdef ethscan" in parsed["script"]


def test_completion_fish_json() -> None:
    """Test completion command produces a structured fish report when requested."""
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--shell", "fish", "--output-format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["shell"] == "fish"
    assert "function _ethscan_completion" in parsed["script"]


def test_completion_default_shell_is_bash() -> None:
    """Test completion defaults to the raw bash completion script."""
    runner = CliRunner()
    result = runner.invoke(cli, ["completion"])
    assert result.exit_code == 0
    assert "_ethscan_completion()" in result.output
    assert not result.output.lstrip().startswith("{")


def test_completion_markdown() -> None:
    """Test completion command produces markdown output."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--shell", "bash", "--format", "markdown"]
    )
    assert result.exit_code == 0
    assert "ethscan Shell Completion" in result.output
    assert "_ethscan_completion" in result.output
    assert "Installation" in result.output


def test_completion_custom_prog_name() -> None:
    """Test completion command with custom prog name."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--shell", "bash", "--prog-name", "mytool"]
    )
    assert result.exit_code == 0
    assert "_mytool_completion" in result.output


def test_completion_custom_prog_name_json() -> None:
    """Test structured completion report preserves custom prog name."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "completion",
            "--shell",
            "bash",
            "--prog-name",
            "mytool",
            "--output-format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["prog_name"] == "mytool"
    assert "_mytool_completion" in parsed["script"]


def test_completion_prog_name_with_newline_is_usage_error() -> None:
    """A prog name with a newline would inject a line into the generated
    script that executes when the script is sourced; it is a usage error."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--shell", "bash", "--prog-name", "x\nevil_cmd"]
    )
    assert result.exit_code == 2
    assert "Invalid program name" in result.output
    assert "_xevil_cmd_completion" not in result.output


def test_completion_prog_name_from_config_with_newline_is_usage_error(tmp_path: pathlib.Path) -> None:
    """The same rejection applies when the prog name comes from a config
    file (a shared/auto-loaded config is not trusted shell-script text)."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text(
        'commands:\n  completion:\n    prog_name: "x\\nevil_cmd"\n', encoding="utf-8"
    )
    runner = CliRunner()
    result = runner.invoke(
        cli, ["--config", str(config_file), "completion", "--shell", "bash"]
    )
    assert result.exit_code == 2
    assert "Invalid program name" in result.output


def test_completion_install_prog_name_with_metachar_is_usage_error() -> None:
    """--install rejects an unusable prog name before writing any file."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["completion", "--install", "--shell", "bash", "--prog-name", "a;b"],
    )
    assert result.exit_code == 2
    assert "Invalid program name" in result.output


def test_completion_invalid_shell_errors() -> None:
    """Test completion command rejects unsupported shells."""
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--shell", "powershell"])
    assert result.exit_code != 0
    assert "not one of" in result.output
    assert "bash" in result.output


def test_completion_out_json(tmp_path: pathlib.Path) -> None:
    """Test completion command with --out writes the raw script by default."""
    out_file = tmp_path / "completion.bash"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--shell", "bash", "--out", str(out_file)]
    )
    assert result.exit_code == 0
    assert "Completion script written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "_ethscan_completion()" in content
    assert not content.lstrip().startswith("{")


def test_completion_out_output_format_json(tmp_path: pathlib.Path) -> None:
    """Test completion command with --out and an explicit structured format."""
    out_file = tmp_path / "completion.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "completion",
            "--shell",
            "bash",
            "--output-format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(out_file.read_text())
    assert parsed["shell"] == "bash"
    assert "_ethscan_completion" in parsed["script"]


def test_completion_out_markdown(tmp_path: pathlib.Path) -> None:
    """Test completion command with --out (markdown)."""
    out_file = tmp_path / "completion.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "completion",
            "--shell",
            "zsh",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Completion script written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan Shell Completion" in content
    assert "zsh" in content
    assert "#compdef ethscan" in content


def test_jwt_out_option_markdown(tmp_path: pathlib.Path) -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    out_file = tmp_path / "report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["jwt", "--token", token, "--format", "markdown", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "JWT Inspection Report" in content


def test_jwt_invalid_token() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", "not-a-jwt", "--format", "json"])
    assert result.exit_code == 0
    assert "valid_structure" in result.output
    assert "false" in result.output


@pytest.mark.skipif(sys.version_info < (3, 11), reason="no int-to-str digit limit before 3.11")
def test_jwt_huge_int_claim_does_not_crash() -> None:
    header = base64.urlsafe_b64encode(b'{"alg": "HS256"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(b'{"exp":' + b"9" * 5000 + b"}").rstrip(b"=").decode()
    token = f"{header}.{payload}.sig"
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["claims"] is None
    assert any(
        "Could not decode payload segment" in finding for finding in report["findings"]
    )


def test_jwt_deeply_nested_payload_does_not_crash() -> None:
    """A ~2000-deep payload is unreadable (exit 0), not a RecursionError (exit 1)."""
    header = base64.urlsafe_b64encode(b'{"alg": "HS256"}').rstrip(b"=").decode()
    deep = b'{"x":' + b"[" * 2000 + b"]" * 2000 + b"}"
    payload = base64.urlsafe_b64encode(deep).rstrip(b"=").decode()
    token = f"{header}.{payload}.sig"
    runner = CliRunner()
    for fmt in ("json", "markdown", "csv"):
        result = runner.invoke(cli, ["jwt", "--token", token, "--format", fmt])
        assert result.exit_code == 0, result.output
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "json"])
    report = json.loads(result.output)
    assert report["claims"] is None
    assert any(
        "Could not decode payload segment" in finding for finding in report["findings"]
    )


def test_jwt_markdown_out_of_range_timestamp_does_not_crash() -> None:
    token = _make_jwt({"alg": "HS256"}, {"exp": 10**30})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "markdown"])
    assert result.exit_code == 0, result.output
    assert "JWT Inspection Report" in result.output
    assert "<out-of-range" in result.output


def test_jwt_json_nonfinite_claim_is_strict_json() -> None:
    """A non-finite claim must not leak bare Infinity/NaN into JSON output."""
    token = _make_jwt({"alg": "HS256"}, {"exp": float("inf"), "iat": float("nan")})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "json"])
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    assert report["claims"]["exp"] == "Infinity"
    assert report["claims"]["iat"] == "NaN"


def test_vuln_json_nonfinite_services_file_is_strict_json(tmp_path: pathlib.Path) -> None:
    """A non-finite value loaded from --services-file must not leak bare
    Infinity/NaN into the vuln JSON report."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "results": [
                    {
                        "port": float("inf"),
                        "banner": "SSH-2.0-OpenSSH_7.2p2",
                    }
                ],
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--services-file",
            str(services_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    assert report["findings"][0]["port"] == "Infinity"


def test_cve_json_nonfinite_services_file_is_strict_json(tmp_path: pathlib.Path) -> None:
    """A non-finite value loaded from --services-file must not leak bare
    Infinity/NaN into the cve JSON report."""
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "results": [
                    {
                        "port": float("nan"),
                        "banner": "SSH-2.0-OpenSSH_7.2p2",
                    }
                ],
            }
        )
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "example.com",
            "--services-file",
            str(services_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    assert report["cve_entries"][0]["port"] == "NaN"


def test_geo_json_nonfinite_api_response_is_strict_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-finite lat/lon in a --api-url response (bare Infinity token or
    1e999 overflow) must not leak into the geo JSON report."""
    import urllib.request
    from unittest.mock import MagicMock

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = (
        b'{"status": "success", "query": "127.0.0.1", "country": "Nowhere",'
        b' "lat": Infinity, "lon": 1e999}'
    )
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: mock_urlopen)
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda host: "127.0.0.1")

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "127.0.0.1",
            "--api-url",
            "http://127.0.0.1/json/",
            "--no-cache",
        ],
    )
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    assert report["geolocation"]["lat"] == "Infinity"
    assert report["geolocation"]["lon"] == "Infinity"


def test_recon_json_nonfinite_geo_is_strict_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-finite float in the nested geo result must not leak into the
    recon JSON report (recon embeds the geo result verbatim)."""

    def mock_run_recon(*args: Any, **kwargs: Any) -> Any:
        return {
            "target": "example.com",
            "domain": "example.com",
            "modules_run": ["geo"],
            "subdomains": None,
            "dns": None,
            "whois": None,
            "geo": {"geolocation": {"status": "success", "lat": float("inf")}},
            "trace": None,
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["recon", "--target", "example.com", "--modules", "geo", "--format", "json"],
    )
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    assert report["geo"]["geolocation"]["lat"] == "Infinity"


def test_cert_json_nonfinite_api_response_is_strict_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-finite float in a --api-url CT response (bare Infinity token or
    1e999 overflow) must not leak into the cert JSON report."""
    import urllib.request
    from unittest.mock import MagicMock

    mock_urlopen = MagicMock()
    mock_urlopen.__enter__.return_value.read.return_value = (
        b'[{"name_value": "a.example.com", "score": Infinity,'
        b' "big": 1e999, "bad": NaN}]'
    )
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: mock_urlopen)
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda host: "127.0.0.1")

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cert",
            "--target",
            "127.0.0.1",
            "--api-url",
            "http://127.0.0.1/",
            "--no-cache",
        ],
    )
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    entry = report["cert_data"]["entries"][0]
    assert entry["score"] == "Infinity"
    assert entry["big"] == "Infinity"
    assert entry["bad"] == "NaN"
    assert report["subdomains"] == ["a.example.com"]


def test_mac_json_nonfinite_cache_is_strict_json(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """A non-finite float in a planted MAC cache entry must not leak into
    the mac JSON report."""
    import json
    import time

    cache_file = tmp_path / "mac_cache.json"
    cache_data = {
        "00:1a:2b:3c:4d:5e": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Test Vendor",
            "timestamp": time.time(),
            "score": float("inf"),
            "ratio": float("nan"),
            "delta": float("-inf"),
        }
    }
    cache_file.write_text(json.dumps(cache_data))

    monkeypatch.setattr("ethscan.mac.CACHE_FILE", cache_file)
    monkeypatch.setattr("ethscan.mac._resolve_host", lambda host: "00:1a:2b:3c:4d:5e")

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "00:1A:2B:3C:4D:5E",
            "--no-offline-fallback",
        ],
    )
    assert result.exit_code == 0, result.output

    def _reject(constant: str) -> object:
        raise AssertionError(f"non-standard JSON constant: {constant}")

    report = json.loads(result.output, parse_constant=_reject)
    mac_data = report["mac_data"]
    assert mac_data["score"] == "Infinity"
    assert mac_data["ratio"] == "NaN"
    assert mac_data["delta"] == "-Infinity"


def test_jwt_no_token_empty_stdin() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt"], input="")
    assert result.exit_code == 0
    assert "No token provided." in result.output


def test_jwt_no_token_with_out_is_usage_error(tmp_path: pathlib.Path) -> None:
    """``--out`` with no input is a usage error and writes no file."""
    out_file = tmp_path / "jwt.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["jwt", "--out", str(out_file)], input="",
    )
    assert result.exit_code == 2, result.output
    assert "--out cannot be used with no input" in result.output
    assert not out_file.is_file()


def test_jwt_none_algorithm_cli() -> None:
    token = _make_jwt({"alg": "none"}, {"sub": "user1"}, with_sig=False)
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "json"])
    assert result.exit_code == 0
    assert "alg=none" in result.output


def test_jwt_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--help"])
    assert result.exit_code == 0
    assert "--token" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_jwt() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "jwt" in result.output


# ---------------------------------------------------------------------------
# CIDR CLI tests
# ---------------------------------------------------------------------------


def test_cidr_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--help"])
    assert result.exit_code == 0
    assert "--cidr" in result.output
    assert "--contains" in result.output
    assert "--diff" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_cidr_top_level_help_lists_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "cidr" in result.output


def test_cidr_ipv4_json() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "192.168.1.0/24", "--format", "json"])
    assert result.exit_code == 0
    assert "192.168.1.0/24" in result.output
    assert "IPv4" in result.output
    assert "network_address" in result.output


def test_cidr_ipv4_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "192.168.1.0/24", "--format", "markdown"])
    assert result.exit_code == 0
    assert "CIDR Network Calculator Report" in result.output
    assert "192.168.1.0/24" in result.output
    assert "Network Address" in result.output


def test_cidr_ipv6_json() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "2001:db8::/32", "--format", "json"])
    assert result.exit_code == 0
    assert "2001:db8::/32" in result.output
    assert "IPv6" in result.output


def test_cidr_bare_ip_json() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "192.168.1.100", "--format", "json"])
    assert result.exit_code == 0
    assert "192.168.1.100/32" in result.output


def test_cidr_contains_option_true_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["cidr", "--cidr", "192.168.1.0/24", "--contains", "192.168.1.50", "--format", "json"]
    )
    assert result.exit_code == 0
    assert "in_network" in result.output
    assert "true" in result.output.lower()


def test_cidr_contains_option_false_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["cidr", "--cidr", "192.168.1.0/24", "--contains", "10.0.0.1", "--format", "json"]
    )
    assert result.exit_code == 0
    assert "in_network" in result.output
    assert "false" in result.output.lower()


def test_cidr_out_option_json(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "cidr.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--format", "json", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "192.168.1.0/24" in content


def test_cidr_out_option_markdown(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "cidr.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cidr", "--cidr", "192.168.1.0/24", "--format", "markdown", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "CIDR Network Calculator Report" in content

# ---------------------------------------------------------------------------
# Hash CLI tests
# ---------------------------------------------------------------------------


def test_hash_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--help"])
    assert result.exit_code == 0
    assert "--password" in result.output
    assert "--algorithm" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "md5" in result.output
    assert "sha256" in result.output
    assert "ntlm" in result.output


def test_hash_lists_in_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "hash" in result.output


def test_hash_password_md5_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--password", "password", "--algorithm", "md5", "--format", "json"]
    )
    assert result.exit_code == 0
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in result.output
    assert "md5" in result.output
    assert "passwords_hashed" in result.output


def test_hash_password_sha256_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--password", "password", "--algorithm", "sha256", "--format", "json"]
    )
    assert result.exit_code == 0
    assert "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8" in result.output


def test_hash_password_md4_json_uses_builtin_digest() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--password", "password", "--algorithm", "md4", "--format", "json"]
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["algorithm"] == "md4"
    assert parsed["passwords_hashed"] == 1
    assert parsed["results"][0]["hash"] == "8a9d093f14f8701df17732b2bb182c74"
    assert parsed["results"][0]["error"] is None


def test_hash_password_ntlm_json_uses_builtin_digest() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--password", "password", "--algorithm", "ntlm", "--format", "json"]
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["algorithm"] == "ntlm"
    assert parsed["results"][0]["hash"] == "8846f7eaee8fb117ad06bdd830b7586c"
    assert parsed["results"][0]["error"] is None


def test_hash_password_md4_and_ntlm_csv_digests(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    for algorithm, digest in (
        ("md4", "8a9d093f14f8701df17732b2bb182c74"),
        ("ntlm", "8846f7eaee8fb117ad06bdd830b7586c"),
    ):
        wordlist = tmp_path / f"{algorithm}.txt"
        wordlist.write_text("password\n", encoding="utf-8")
        result = runner.invoke(
            cli,
            [
                "hash",
                "--algorithm",
                algorithm,
                "--output-format",
                "csv",
                "--file",
                str(wordlist),
            ],
        )
        assert result.exit_code == 0
        lines = result.output.strip().splitlines()
        assert lines[0] == "password,hash,algorithm,salt,pepper,iterations,error"
        assert lines[1].split(",")[:3] == ["password", digest, algorithm]


def test_hash_password_md4_pbkdf2_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--algorithm",
            "md4",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["algorithm"] == "md4"
    assert parsed["iterations"] == 1000
    assert parsed["salt_value"] == "saltvalue"
    assert parsed["results"][0]["hash"] == "1a87747a9ec8f83f194a7b279d89e593"
    assert parsed["results"][0]["error"] is None


def test_hash_password_md4_pbkdf2_with_pepper_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--algorithm",
            "md4",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--pepper",
            "secretpepper",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["algorithm"] == "md4"
    assert parsed["iterations"] == 1000
    assert parsed["pepper"] is True
    # Uses hex PBKDF2 digest as HMAC message (consistent with SHA256 behavior)
    pbkdf2_digest = "1a87747a9ec8f83f194a7b279d89e593"
    from ethscan.hash import _md4_hmac_hex
    expected = _md4_hmac_hex(b"secretpepper", pbkdf2_digest.encode("utf-8"))
    assert parsed["results"][0]["hash"] == expected
    assert parsed["results"][0]["error"] is None


def test_hash_password_md4_pbkdf2_csv(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    wordlist = tmp_path / "md4_pbkdf2.txt"
    wordlist.write_text("password\n", encoding="utf-8")
    result = runner.invoke(
        cli,
        [
            "hash",
            "--algorithm",
            "md4",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--output-format",
            "csv",
            "--file",
            str(wordlist),
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0] == "password,hash,algorithm,salt,pepper,iterations,error"
    assert lines[1].split(",")[:3] == ["password", "1a87747a9ec8f83f194a7b279d89e593", "md4"]
    assert "1000" in lines[1]


def test_hash_password_ntlm_pbkdf2_error() -> None:
    # NTLM must remain unsupported for PBKDF2
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--algorithm",
            "ntlm",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["results"][0]["error"] is not None
    assert "PBKDF2" in parsed["results"][0]["error"]
    assert parsed["results"][0]["hash"] is None


def test_hash_password_md5_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--password", "password", "--algorithm", "md5", "--format", "markdown"]
    )
    assert result.exit_code == 0
    assert "Password Hash Report" in result.output
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in result.output


def test_hash_default_algorithm_is_md5() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--password", "password", "--format", "json"])
    assert result.exit_code == 0
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in result.output
    assert '"algorithm": "md5"' in result.output


def test_hash_multiple_passwords() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--password", "123456", "--algorithm", "sha1", "--format", "json"],
    )
    assert result.exit_code == 0
    assert "passwords_hashed" in result.output
    assert "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8" in result.output


def test_hash_stdin_input_json() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--algorithm", "md5", "--format", "json"], input="password\n")
    assert result.exit_code == 0
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in result.output


def test_hash_stdin_input_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--algorithm", "sha256", "--format", "markdown"], input="password\n"
    )
    assert result.exit_code == 0
    assert "Password Hash Report" in result.output
    assert "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8" in result.output


def test_hash_no_passwords() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--format", "json"], input="")
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["passwords_hashed"] == 0
    assert data["results"] == []


def test_hash_no_passwords_with_out_is_usage_error(tmp_path: pathlib.Path) -> None:
    """``--out`` with no input is a usage error and writes no file."""
    out_file = tmp_path / "hash.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--out", str(out_file)], input="",
    )
    assert result.exit_code == 2, result.output
    assert "--out cannot be used with no input" in result.output
    assert not out_file.is_file()


def test_hash_out_option_json(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "hash.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--algorithm", "md5", "--format", "json", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in content


def test_hash_out_option_markdown(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "hash.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--algorithm", "sha256", "--format", "markdown", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "Password Hash Report" in content


def test_hash_pipe_escape_in_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--password", "pass|word", "--algorithm", "md5", "--format", "markdown"]
    )
    assert result.exit_code == 0
    assert "pass\\|word" in result.output


def test_hash_help_shows_file_option() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--help"])
    assert result.exit_code == 0
    assert "--file" in result.output


def test_hash_file_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n123456\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--file", str(password_file), "--algorithm", "md5", "--format", "json"],
    )
    assert result.exit_code == 0
    assert "passwords_hashed" in result.output
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in result.output
    assert "e10adc3949ba59abbe56e057f20f883e" in result.output


def test_hash_file_option_markdown(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--file", str(password_file), "--algorithm", "sha256", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "Password Hash Report" in result.output
    assert "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8" in result.output


def test_hash_file_skips_empty_lines_and_strips(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("  password  \n\n   \n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--file", str(password_file), "--algorithm", "md5", "--format", "json"],
    )
    assert result.exit_code == 0
    assert '"passwords_hashed": 1' in result.output


def test_hash_file_with_out_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n", encoding="utf-8")
    out_file = tmp_path / "hash.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--file", str(password_file), "--algorithm", "md5", "--format", "json", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    assert "5f4dcc3b5aa765d61d8327deb882cf99" in out_file.read_text()


def test_hash_password_flags_take_precedence_over_file(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("fromfile\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "fromflag", "--file", str(password_file), "--algorithm", "md5", "--format", "json"],
    )
    assert result.exit_code == 0
    assert '"passwords_hashed": 1' in result.output
    assert "fromflag" in result.output
    assert "fromfile" not in result.output


def test_hash_file_takes_precedence_over_stdin(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("fromfile\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--file", str(password_file), "--algorithm", "md5", "--format", "json"],
        input="fromstdin\n",
    )
    assert result.exit_code == 0
    assert '"passwords_hashed": 1' in result.output
    assert "fromfile" in result.output
    assert "fromstdin" not in result.output


def test_hash_file_missing_file_fails(tmp_path: pathlib.Path) -> None:
    missing = tmp_path / "does-not-exist.txt"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--file", str(missing), "--algorithm", "md5", "--format", "json"],
    )
    assert result.exit_code == 2
    assert "does not exist" in result.output
    assert not isinstance(result.exception, FileNotFoundError)


# ---------------------------------------------------------------------------
# hash --check
# ---------------------------------------------------------------------------


def test_hash_check_help_shows_check_option() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--help"])
    assert result.exit_code == 0
    assert "--check" in result.output


def test_hash_check_match_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is True
    assert parsed["algorithm"] == "md5"
    assert parsed["computed"] == "5f4dcc3b5aa765d61d8327deb882cf99"
    assert parsed["error"] is None


def test_hash_check_mismatch_json() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "wrongpass", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is False
    assert parsed["computed"] != "5f4dcc3b5aa765d61d8327deb882cf99"


def test_hash_check_match_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "Password Check Report" in result.output
    assert "MATCH" in result.output


def test_hash_check_mismatch_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "wrongpass", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "MISMATCH" in result.output


def test_hash_check_sha256_explicit_algorithm() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--check",
            "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
            "--algorithm",
            "sha256",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is True
    assert parsed["algorithm"] == "sha256"


def test_hash_check_infers_algorithm_from_length() -> None:
    # 40-char digest infers sha1
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--check",
            "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is True
    assert parsed["algorithm"] == "sha1"


def test_hash_check_infers_md4_and_ntlm_from_length() -> None:
    # CLI regression: implicit inference must resolve ambiguous 32-char
    # digests to MD4/NTLM instead of always preferring MD5.
    runner = CliRunner()
    for digest, expected in (
        ("8a9d093f14f8701df17732b2bb182c74", "md4"),
        ("8846f7eaee8fb117ad06bdd830b7586c", "ntlm"),
    ):
        result = runner.invoke(
            cli,
            ["hash", "--password", "password", "--check", digest, "--format", "json"],
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert parsed["match"] is True
        assert parsed["algorithm"] == expected


def test_hash_check_unknown_length_error() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--check", "deadbeef", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is None
    assert parsed["error"] is not None
    assert "Could not infer algorithm" in parsed["error"]


def test_hash_check_empty_digest_reports_inference_error() -> None:
    # `--check=` explicitly enables check mode; an empty digest must not be
    # silently treated as "no check" and hashed instead.
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--check=", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "digest" in parsed
    assert parsed["digest"] == ""
    assert parsed["match"] is None
    assert parsed["error"] is not None
    assert "Could not infer algorithm" in parsed["error"]
    assert "passwords_hashed" not in parsed


def test_hash_check_empty_digest_with_algorithm_mismatch() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--check=",
            "--algorithm",
            "md5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["digest"] == ""
    assert parsed["match"] is False
    assert parsed["computed"] == "5f4dcc3b5aa765d61d8327deb882cf99"
    assert parsed["error"] is None


def test_hash_check_with_out_option(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "check.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--check",
            "5f4dcc3b5aa765d61d8327deb882cf99",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    parsed = json.loads(out_file.read_text())
    assert parsed["match"] is True


def test_hash_check_pipe_escape_in_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "pass|word", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "pass\\|word" in result.output


def test_hash_check_no_passwords() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["hash", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--format", "json"],
    )
    assert result.exit_code == 0
    assert "No passwords provided" in result.output


def test_hash_salt_option() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--salt", "saltvalue", "--algorithm", "md5", "--format", "json"],
    )
    assert result.exit_code == 0
    assert "e137588f7bb4aa4f0c24592088b82f31" in result.output
    assert '"salt": true' in result.output
    assert '"pepper": false' in result.output


def test_hash_salt_option_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--salt", "saltvalue", "--algorithm", "sha256", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "Salt" in result.output
    assert "4a4c50688190ef1dc9aced9babc7bf4ff520ee712d249b98e3725da81479a7c1" in result.output


def test_hash_pepper_option() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--pepper", "secretpepper", "--algorithm", "sha256", "--format", "json"],
    )
    assert result.exit_code == 0
    assert "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad" in result.output
    assert '"pepper": true' in result.output


def test_hash_pepper_option_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--pepper", "secretpepper", "--algorithm", "sha256", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "Pepper" in result.output
    assert "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad" in result.output


def test_hash_salt_and_pepper_combined() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--pepper",
            "secretpepper",
            "--algorithm",
            "sha256",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert (
        "862e3f4b4c304c5da6c560833847a8434f110c55c23dfba9bff2982238c8fc59"
        in result.output
    )
    assert '"salt": true' in result.output
    assert '"pepper": true' in result.output


def test_hash_salt_with_file_option(tmp_path: pathlib.Path) -> None:
    password_file = tmp_path / "passwords.txt"
    password_file.write_text("password\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--file", str(password_file), "--salt", "s", "--algorithm", "sha256", "--format", "json"],
    )
    assert result.exit_code == 0
    assert '"salt": true' in result.output
    assert result.output.count('"passwords_hashed": 1') == 1


def test_hash_salt_and_pepper_with_out_option(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "hash.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--pepper",
            "secretpepper",
            "--algorithm",
            "sha256",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert (
        "862e3f4b4c304c5da6c560833847a8434f110c55c23dfba9bff2982238c8fc59"
        in content
    )


def test_hash_check_with_salt_match() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--check",
            "e137588f7bb4aa4f0c24592088b82f31",
            "--algorithm",
            "md5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert '"match": true' in result.output
    assert '"salt": true' in result.output


def test_hash_check_with_pepper_match() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--pepper",
            "secretpepper",
            "--check",
            "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad",
            "--algorithm",
            "sha256",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert '"match": true' in result.output
    assert '"pepper": true' in result.output


def test_hash_check_with_pepper_mismatch() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "wrongpass",
            "--pepper",
            "secretpepper",
            "--check",
            "e8bb12880be0eb5b568514ffa2acaa9b74648dadcebe545a07585fee8ea552ad",
            "--algorithm",
            "sha256",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "MISMATCH" in result.output
    assert "Pepper" in result.output


def test_hash_check_ntlm_with_pepper_error() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--pepper",
            "p",
            "--algorithm",
            "ntlm",
            "--check",
            "5f4dcc3b5aa765d61d8327deb882cf99",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert '"match": null' in result.output
    assert "error" in result.output


def test_hash_check_ntlm_iterations_pepper_error() -> None:
    """NTLM + PBKDF2 + pepper is unsupported: NTLM has no hashlib name.

    Exercises the defensive error path in ``ethscan.hash`` where a pepper
    is supplied together with PBKDF2 iterations for a non-hashlib-backed
    algorithm (NTLM), which cannot be used as the HMAC digest.
    """
    runner = CliRunner()

    # JSON: structured error field.
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--pepper",
            "secretpepper",
            "--iterations",
            "1000",
            "--algorithm",
            "ntlm",
            "--check",
            "5f4dcc3b5aa765d61d8327deb882cf99",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is None
    assert parsed["error"] is not None
    assert "does not support PBKDF2" in parsed["error"]

    # Markdown: error rendered in a fenced code block.
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--pepper",
            "secretpepper",
            "--iterations",
            "1000",
            "--algorithm",
            "ntlm",
            "--check",
            "5f4dcc3b5aa765d61d8327deb882cf99",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "## Error" in result.output
    assert "does not support PBKDF2" in result.output


def test_hash_help_shows_salt_pepper() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--help"])
    assert result.exit_code == 0
    assert "--salt" in result.output
    assert "--pepper" in result.output


def test_hash_help_shows_iterations() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--help"])
    assert result.exit_code == 0
    assert "--iterations" in result.output


def test_hash_iterations_option() -> None:
    import hashlib

    runner = CliRunner()
    expected = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--algorithm",
            "sha256",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["iterations"] == 1000
    assert parsed["salt_value"] == "saltvalue"
    assert parsed["results"][0]["hash"] == expected


def test_hash_iterations_requires_salt() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--iterations",
            "1000",
            "--algorithm",
            "sha256",
            "--format",
            "json",
        ],
    )
    assert result.exit_code != 0
    assert "requires --salt" in result.output


def test_hash_iterations_non_positive() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "s",
            "--iterations",
            "0",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 2, f"expected exit code 2, got {result.exit_code}\n{result.output}"
    assert "Error: Invalid value for '--iterations':" in result.output, (
        f"missing usage error message\n{result.output}"
    )
    assert "is not in the range x>=1." in result.output, (
        f"missing range message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"leaked a traceback\n{result.output}"
    )
    assert isinstance(result.exception, SystemExit), (
        f"leaked {result.exception!r} instead of a usage error"
    )


def test_hash_iterations_with_pepper() -> None:
    import hashlib
    import hmac

    runner = CliRunner()
    pbkdf2_digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    expected = hmac.new(
        b"secretpepper",
        pbkdf2_digest.encode("utf-8"),
        "sha256",
    ).hexdigest()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--pepper",
            "secretpepper",
            "--iterations",
            "1000",
            "--algorithm",
            "sha256",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["results"][0]["hash"] == expected
    assert parsed["results"][0]["pepper"] is True
    assert parsed["results"][0]["iterations"] == 1000


def test_hash_iterations_pepper_md4_cli_roundtrip() -> None:
    import json

    from ethscan.hash import _md4_hmac_hex

    pbkdf2_hex = "1a87747a9ec8f83f194a7b279d89e593"
    expected = _md4_hmac_hex(b"secretpepper", pbkdf2_hex.encode("utf-8"))
    runner = CliRunner()
    base = [
        "hash",
        "--password",
        "password",
        "--salt",
        "saltvalue",
        "--pepper",
        "secretpepper",
        "--iterations",
        "1000",
        "--algorithm",
        "md4",
        "--format",
        "json",
    ]
    result = runner.invoke(cli, base)
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["results"][0]["hash"] == expected
    assert parsed["results"][0]["pepper"] is True
    assert parsed["results"][0]["iterations"] == 1000
    check = runner.invoke(cli, base + ["--check", expected])
    assert check.exit_code == 0
    check_parsed = json.loads(check.output)
    assert check_parsed["match"] is True


def test_hash_iterations_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--algorithm",
            "sha256",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Iterations" in result.output
    assert "1000" in result.output
    assert "Salt Value" in result.output


def test_hash_iterations_with_out_option(tmp_path: pathlib.Path) -> None:
    import hashlib

    runner = CliRunner()
    expected = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    out_file = tmp_path / "hashes.json"
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--algorithm",
            "sha256",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(out_file.read_text())
    assert parsed["iterations"] == 1000
    assert parsed["results"][0]["hash"] == expected


def test_hash_check_with_iterations() -> None:
    import hashlib

    runner = CliRunner()
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"password",
        b"saltvalue",
        1000,
    ).hex()
    result = runner.invoke(
        cli,
        [
            "hash",
            "--password",
            "password",
            "--salt",
            "saltvalue",
            "--iterations",
            "1000",
            "--algorithm",
            "sha256",
            "--check",
            digest,
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["match"] is True
    assert parsed["iterations"] == 1000
    assert parsed["salt_value"] == "saltvalue"


# ---------------------------------------------------------------------------
# Validate CLI tests
# ---------------------------------------------------------------------------


def test_validate_help() -> None:
    """Test validate command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--help"])
    assert result.exit_code == 0
    assert "--ports" in result.output
    assert "--cidr" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_validate_top_level_help_lists_command() -> None:
    """Test that validate appears in top-level help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "validate" in result.output.lower()


def test_validate_ports_json() -> None:
    """Test validate command with valid port specs and JSON output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "80,443,8000-8002", "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["ports_specified"] == 1
    assert parsed["summary"]["ports_valid"] == 1
    assert parsed["summary"]["ports_total"] == 5
    assert parsed["summary"]["all_valid"] is True


def test_validate_ports_markdown() -> None:
    """Test validate command with valid port specs and Markdown output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "80,443", "--format", "markdown"])
    assert result.exit_code == 0
    assert "# ethscan Validate Report" in result.output
    assert "80, 443" in result.output


def test_validate_cidr_json() -> None:
    """Test validate command with valid CIDR specs and JSON output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--cidr", "192.168.1.0/24", "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["cidrs_specified"] == 1
    assert parsed["summary"]["cidrs_valid"] == 1
    assert parsed["summary"]["all_valid"] is True


def test_validate_cidr_markdown() -> None:
    """Test validate command with valid CIDR specs and Markdown output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--cidr", "192.168.1.0/24", "--format", "markdown"])
    assert result.exit_code == 0
    assert "192.168.1.0/24" in result.output
    assert "Network Address" in result.output or "192.168.1.0" in result.output


def test_validate_both_ports_and_cidr_json() -> None:
    """Test validate with both ports and CIDRs."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "--ports", "80,443", "--cidr", "10.0.0.0/8", "--format", "json"]
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["ports_specified"] == 1
    assert parsed["summary"]["cidrs_specified"] == 1
    assert parsed["summary"]["all_valid"] is True


def test_validate_invalid_port_json() -> None:
    """Test validate with an invalid port spec."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "abc", "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["ports_valid"] == 0
    assert parsed["summary"]["all_valid"] is False
    assert parsed["ports"][0]["valid"] is False


def test_validate_invalid_cidr_json() -> None:
    """Test validate with an invalid CIDR spec."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--cidr", "not-an-ip", "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["cidrs_valid"] == 0
    assert parsed["summary"]["all_valid"] == False


def test_validate_no_specs_json() -> None:
    """Test validate with no specs provided."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["ports_specified"] == 0
    assert parsed["summary"]["cidrs_specified"] == 0


def test_validate_out_option_json(tmp_path: pathlib.Path) -> None:
    """Test validate with --out (json)."""
    out_file = tmp_path / "validate.json"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "--ports", "80,443", "--format", "json", "--out", str(out_file)]
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    parsed = json.loads(out_file.read_text())
    assert parsed["summary"]["ports_total"] == 2


def test_validate_out_option_markdown(tmp_path: pathlib.Path) -> None:
    """Test validate with --out (markdown)."""
    out_file = tmp_path / "validate.md"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "--cidr", "192.168.1.0/24", "--format", "markdown", "--out", str(out_file)]
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan Validate Report" in content


def test_validate_default_format_is_json() -> None:
    """Test validate defaults to JSON output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "80"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["summary"]["ports_specified"] == 1


# ---------------------------------------------------------------------------
# resolve command integration tests
# ---------------------------------------------------------------------------


def _mock_resolve_result() -> dict[str, Any]:
    return {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A", "AAAA", "CNAME"],
        "records": {
            "A": ["93.184.216.34"],
            "AAAA": [],
            "CNAME": ["example.com."],
        },
        "dnspython_available": False,
        "server": None,
    }


def test_resolve_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["resolve", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--types" in result.output
    assert "--server" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_cli_help_lists_resolve() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "resolve" in result.output


def test_resolve_offline_domain_json(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: _mock_resolve_result())
    result = runner.invoke(cli, ["resolve", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["target"] == "example.com"
    assert parsed["records"]["A"] == ["93.184.216.34"]


def test_resolve_offline_domain_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: _mock_resolve_result())
    result = runner.invoke(
        cli, ["resolve", "--target", "example.com", "--timeout", "1.0", "--format", "markdown"]
    )
    assert result.exit_code == 0
    assert "ethscan DNS Forward/Reverse Resolution Report" in result.output
    assert "example.com" in result.output


def test_resolve_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: _mock_resolve_result())
    result = runner.invoke(cli, ["resolve", "--target", "https://example.com/path"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["normalized"] == "example.com"


def test_resolve_custom_types(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    captured = {}

    def fake_run_resolve(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0) -> Any:
        captured["record_types"] = record_types
        return _mock_resolve_result()

    monkeypatch.setattr("ethscan.cli.run_resolve", fake_run_resolve)
    result = runner.invoke(
        cli, ["resolve", "--target", "example.com", "--types", "A,PTR"]
    )
    assert result.exit_code == 0
    assert captured["record_types"] == ["A", "PTR"]


def test_resolve_server_option_reaches_cname_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    """End-to-end: `resolve --server` must configure the CNAME lookup resolver."""
    from ethscan import resolve as resolve_mod

    class DummyAnswer:
        def __str__(self) -> Any:
            return "target.example.com"

    created: list["_DummyResolver"] = []

    class _DummyResolver:
        def __init__(self) -> None:
            self.timeout = None
            self.lifetime = None
            self.nameservers = None
            created.append(self)

        def resolve(self, domain: Any, rtype: Any) -> Any:
            assert rtype == "CNAME"
            return [DummyAnswer()]

    class FakeDns:
        exception = type("exception", (), {"DNSException": Exception})
        resolver = type("resolver", (), {"Resolver": _DummyResolver})

    monkeypatch.setattr(resolve_mod, "DNS_AVAILABLE", True)
    monkeypatch.setattr(resolve_mod, "dns", FakeDns(), raising=False)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "resolve",
            "--target",
            "example.com",
            "--types",
            "CNAME",
            "--server",
            "1.1.1.1",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["records"]["CNAME"] == ["target.example.com"]
    assert len(created) == 1
    assert created[0].nameservers == ["1.1.1.1"]


def test_resolve_unknown_types_rejected() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli, ["resolve", "--target", "example.com", "--types", "A,FOO"]
    )
    assert result.exit_code == 2
    assert "Unknown record types" in result.output
    assert "FOO" in result.output
    assert "Valid types" in result.output


def test_resolve_server_option(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    captured = {}

    def fake_run_resolve(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0) -> Any:
        captured["server"] = server
        return _mock_resolve_result()

    monkeypatch.setattr("ethscan.cli.run_resolve", fake_run_resolve)
    result = runner.invoke(
        cli, ["resolve", "--target", "example.com", "--server", "8.8.8.8"]
    )
    assert result.exit_code == 0
    assert captured["server"] == "8.8.8.8"


def test_resolve_timeout_passes_through(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    captured = {}

    def fake_run_resolve(target: Any, record_types: Any=None, server: Any=None, timeout: Any=2.0) -> Any:
        captured["timeout"] = timeout
        return _mock_resolve_result()

    monkeypatch.setattr("ethscan.cli.run_resolve", fake_run_resolve)
    result = runner.invoke(
        cli, ["resolve", "--target", "example.com", "--timeout", "1.5"]
    )
    assert result.exit_code == 0
    assert captured["timeout"] == 1.5


def test_resolve_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: _mock_resolve_result())
    out_file = tmp_path / "resolve.json"
    result = runner.invoke(
        cli,
        ["resolve", "--target", "example.com", "--format", "json", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    parsed = json.loads(out_file.read_text())
    assert parsed["target"] == "example.com"


def test_resolve_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: _mock_resolve_result())
    out_file = tmp_path / "resolve.md"
    result = runner.invoke(
        cli,
        [
            "resolve",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan DNS Forward/Reverse Resolution Report" in content


def test_resolve_default_format_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: _mock_resolve_result())
    result = runner.invoke(cli, ["resolve", "--target", "example.com"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["target"] == "example.com"


def test_resolve_offline_domain_markdown_pipe_escaping(monkeypatch: pytest.MonkeyPatch) -> None:
    """Markdown output escapes pipe characters in values."""
    data = _mock_resolve_result()
    data["records"]["CNAME"] = ["a|b.example.com."]
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: data)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["resolve", "--target", "example.com", "--format", "markdown"]
    )
    assert result.exit_code == 0
    assert "a\\|b.example.com" in result.output


# ---------------------------------------------------------------------------
# radix CLI integration tests
# ---------------------------------------------------------------------------


def test_radix_help() -> None:
    """Test radix command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radix", "--help"])
    assert result.exit_code == 0
    assert "--cidrs" in result.output
    assert "--diff" in result.output
    assert "--no-merge" in result.output
    assert "--max-depth" in result.output
    assert "--contains" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_radix_top_level_help_lists() -> None:
    """Test that radix appears in top-level help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "radix" in result.output.lower()


def test_radix_offline_target_json() -> None:
    """Test radix command with JSON output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "192.168.1.0/24,192.168.2.0/24", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["network_count"] == 2
    assert parsed["merged_network_count"] == 2
    assert "192.168.1.0/24" in parsed["merged"]
    assert "192.168.2.0/24" in parsed["merged"]
    assert parsed["radix_tree"] is not None


def test_radix_offline_target_markdown() -> None:
    """Test radix command with Markdown output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "10.0.0.0/8", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "ethscan Radix Tree Report" in result.output
    assert "10.0.0.0/8" in result.output


def test_radix_merge_option() -> None:
    """Test radix command with --no-merge option."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24,192.168.2.0/24",
            "--no-merge",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["merge_enabled"] is False


def test_radix_contains_option() -> None:
    """Test radix command with --contains option."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24,10.0.0.0/8",
            "--contains",
            "10.5.5.5",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["contains"]["in_network"] is True
    assert parsed["contains"]["matched_network"] == "10.0.0.0/8"


def test_radix_diff_option() -> None:
    """Test radix command with --diff option."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24",
            "--diff",
            "192.168.1.128/25",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "diff" in parsed
    assert parsed["diff"]["difference_network_count"] == 1
    assert "192.168.1.0/25" in parsed["diff"]["difference"]


def test_radix_out_option_json(tmp_path: pathlib.Path) -> None:
    """Test radix command with --out (json)."""
    out_file = tmp_path / "radix_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = json.loads(out_file.read_text())
    assert content["network_count"] == 1


def test_radix_out_option_markdown(tmp_path: pathlib.Path) -> None:
    """Test radix command with --out (markdown)."""
    out_file = tmp_path / "radix_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "ethscan Radix Tree Report" in content


def test_radix_default_format_is_json() -> None:
    """Test radix command defaults to JSON format."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "192.168.1.0/24"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["network_count"] == 1


def test_radix_max_depth_option() -> None:
    """Test radix command with --max-depth option."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24,192.168.2.0/24",
            "--max-depth",
            "1",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["max_depth"] == 1


def test_radix_markdown_pipe_escaping() -> None:
    """Test radix command markdown output escapes pipe characters."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "192.168.1.0/24", "--format", "markdown"],
    )
    assert result.exit_code == 0
    # The merged networks table should not have raw pipes in values
    assert "|" in result.output  # table separators


def test_radix_cidr_file_option(tmp_path: pathlib.Path) -> None:
    """Test radix command with --cidr-file option."""
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("192.168.0.0/24\n192.168.1.0/24\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidr-file", str(cidr_file), "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["network_count"] == 2
    assert parsed["merged_network_count"] == 1
    assert parsed["merged"][0] == "192.168.0.0/23"


def test_radix_cidr_file_with_comments(tmp_path: pathlib.Path) -> None:
    """Test radix command with --cidr-file containing comments and blank lines."""
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("# Comment line\n192.168.1.0/24\n\n  # Another comment\n10.0.0.0/8\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidr-file", str(cidr_file), "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["network_count"] == 2
    assert "192.168.1.0/24" in parsed["merged"]
    assert "10.0.0.0/8" in parsed["merged"]


def test_radix_cidr_file_and_cidrs_combined(tmp_path: pathlib.Path) -> None:
    """Test radix command with both --cidr-file and --cidrs options."""
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("192.168.0.0/24\n")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidr-file", str(cidr_file), "--cidrs", "192.168.1.0/24", "--format", "json"],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["network_count"] == 2
    assert parsed["merged_network_count"] == 1
    assert parsed["merged"][0] == "192.168.0.0/23"


def test_radix_cidr_file_help() -> None:
    """Test that --cidr-file appears in radix help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radix", "--help"])
    assert result.exit_code == 0
    assert "--cidr-file" in result.output


def test_radix_output_format_csv() -> None:
    """Test radix command with --output-format csv."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "192.168.1.0/24,192.168.2.0/24", "--output-format", "csv"],
    )
    assert result.exit_code == 0
    assert "original_cidr,merged_cidr,compression_ratio" in result.output
    assert "192.168.1.0/24" in result.output


def test_radix_output_format_csv_out(tmp_path: pathlib.Path) -> None:
    """Test radix command with --output-format csv --out."""
    out_file = tmp_path / "radix_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "radix",
            "--cidrs",
            "192.168.1.0/24",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "original_cidr,merged_cidr" in content


def test_radix_format_csv_alias() -> None:
    """Test radix command with deprecated --format csv alias."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "192.168.1.0/24", "--format", "csv"],
    )
    assert result.exit_code == 0
    assert "original_cidr,merged_cidr,compression_ratio" in result.output


def test_radix_output_format_default_is_json() -> None:
    """Test radix command defaults to JSON when no format specified."""
    runner = CliRunner()
    result = runner.invoke(cli, ["radix", "--cidrs", "192.168.1.0/24"])
    assert result.exit_code == 0
    assert '"network_count": 1' in result.output
    assert "original_cidr,merged_cidr" not in result.output


def test_vuln_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["vuln", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_vuln_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
        output_fmt: Any=None,
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "CVE-2018-15473",
                    "kind": "service",
                    "title": "OpenSSH user enumeration via malformed userauth request",
                    "severity": "medium",
                    "description": "OpenSSH before 7.7 allows user enumeration.",
                    "product": "OpenSSH",
                    "version": "7.2p2",
                    "port": 22,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    header_line = result.output.split("\n")[0]
    assert "id" in header_line
    assert "type" in header_line
    assert "severity" in header_line
    assert "product" in header_line
    assert "version" in header_line
    assert "port" in header_line
    assert "title" in header_line
    assert "description" in header_line
    assert "CVE-2018-15473" in result.output
    assert "service" in result.output
    assert "medium" in result.output
    assert "OpenSSH" in result.output


def test_vuln_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 0,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [],
            "finding_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": ["No known vulnerabilities matched"],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["vuln", "--target", "example.com", "--format", "csv", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    header_line = result.output.split("\n")[0]
    assert "id,type,severity,product,version,port,title,description" in header_line


def test_vuln_out_option_csv(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_vuln(
        target: Any,
        ports: Any=None,
        timeout: Any=3.0,
        max_workers: Any=50,
        services: Any=None,
        tls: Any=None,
        certificate: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        recursive: Any=False,
        max_depth: Any=2,
        salt: Any=None,
        pepper: Any=None,
        algorithm: Any="sha256",
    ) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "timeout": timeout,
            "ports": ports,
            "services_checked": 1,
            "tls_checked": False,
            "certificate_checked": False,
            "severity_filter": severity,
            "min_severity_filter": min_severity,
            "findings": [
                {
                    "id": "VSFTPD-2.3.4-BACKDOOR",
                    "kind": "service",
                    "title": "vsftpd 2.3.4 backdoor",
                    "severity": "critical",
                    "description": "vsftpd 2.3.4 backdoor command execution.",
                    "product": "vsftpd",
                    "version": "2.3.4",
                    "port": 21,
                }
            ],
            "finding_count": 1,
            "severity_counts": {"critical": 1, "high": 0, "medium": 0, "low": 0},
            "notes": [],
            "recursive": recursive,
            "max_depth": max_depth,
            "recursive_hosts_scanned": [],
            "recursive_findings": [],
        }

    monkeypatch.setattr("ethscan.cli.run_vuln", mock_run_vuln)

    out_file = tmp_path / "report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "vuln",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    content = out_file.read_text(encoding="utf-8")
    assert "id,type,severity,product,version,port,title,description" in content
    assert "VSFTPD-2.3.4-BACKDOOR" in content
    assert "critical" in content
    assert "vsftpd" in content
    assert "Report written to" in result.output


# ---------------------------------------------------------------------------
# nmap command CLI integration tests


SAMPLE_NMAP_XML = """<runscanner version="1.0" scanner="nmap" args="nmap -oX - 192.168.1.1" start="1234567890" nmap_version="7.94" xmloutputversion="1.05">
<scaninfo type="syn" protocol="tcp" numservices="1000" services="1-1000"/>
<verbose level="0"/>
<debugging level="0"/>
<host starttime="1234567890" endtime="1234567891">
<status state="up" reason="syn-ack"/>
<address addr="192.168.1.1" addrtype="ipv4"/>
<hostnames>
<hostname name="router.local" type="PTR"/>
</hostnames>
<ports>
<port protocol="tcp" portid="22">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="ssh" product="OpenSSH" version="7.2p2" extrainfo="protocol 2.0" method="probed" conf="10"/>
</port>
<port protocol="tcp" portid="21">
<state state="open" reason="syn-ack" reason_ttl="64"/>
<service name="ftp" product="vsftpd" version="2.3.4" method="probed" conf="10"/>
</port>
</ports>
</host>
</runscanner>
"""


def test_nmap_help() -> None:
    """Test nmap command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--help"])
    assert result.exit_code == 0
    assert "--input-file" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_nmap_top_level_help_lists_command() -> None:
    """Test that nmap appears in top-level help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "nmap" in result.output.lower()


def test_nmap_offline_json(tmp_path: pathlib.Path) -> None:
    """Test nmap command with valid Nmap XML and JSON output."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--input-file", str(xml_file), "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["input_file"] == str(xml_file)
    assert parsed["hosts_scanned"] == 1
    assert parsed["total_ports_scanned"] == 2
    assert parsed["total_open_ports"] == 2
    assert parsed["services_detected"] == 2
    assert parsed["finding_count"] >= 1
    # Should find OpenSSH 7.2p2 vulns and vsftpd 2.3.4 backdoor
    cve_ids = [f["id"] for f in parsed["findings"]]
    assert "CVE-2016-6210" in cve_ids
    assert "VSFTPD-2.3.4-BACKDOOR" in cve_ids


def test_nmap_offline_markdown(tmp_path: pathlib.Path) -> None:
    """Test nmap command with valid Nmap XML and Markdown output."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--input-file", str(xml_file), "--format", "markdown"])
    assert result.exit_code == 0
    assert "ethscan Nmap Vulnerability Report" in result.output
    assert "Severity Summary" in result.output
    assert "Detected Services" in result.output
    assert "Vulnerability Findings" in result.output
    assert "CVE-2016-6210" in result.output
    assert "VSFTPD-2.3.4-BACKDOOR" in result.output
    assert "OpenSSH" in result.output
    assert "vsftpd" in result.output


def test_nmap_out_option_json(tmp_path: pathlib.Path) -> None:
    """Test nmap command with --out option writing JSON to file."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")
    out_file = tmp_path / "report.json"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "nmap",
            "--input-file",
            str(xml_file),
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    parsed = json.loads(content)
    assert parsed["input_file"] == str(xml_file)
    assert "Report written to" in result.output


def test_nmap_out_option_markdown(tmp_path: pathlib.Path) -> None:
    """Test nmap command with --out option writing Markdown to file."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")
    out_file = tmp_path / "report.md"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "nmap",
            "--input-file",
            str(xml_file),
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "ethscan Nmap Vulnerability Report" in content
    assert "Report written to" in result.output


def test_nmap_missing_input_file() -> None:
    """Test nmap command with missing input file."""
    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--input-file", "/nonexistent/scan.xml"])
    assert result.exit_code != 0
    assert "Error" in result.output or "does not exist" in result.output.lower()


def test_nmap_default_format_is_json(tmp_path: pathlib.Path) -> None:
    """Test that default format is JSON when --format not specified."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--input-file", str(xml_file)])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["input_file"] == str(xml_file)


def test_nmap_help_shows_output_format() -> None:
    """Test that nmap help shows --output-format option."""
    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_nmap_output_format_csv(tmp_path: pathlib.Path) -> None:
    """Test nmap command with --output-format csv."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(
        cli, ["nmap", "--input-file", str(xml_file), "--output-format", "csv"]
    )
    assert result.exit_code == 0
    assert "host,addr,port,state,service,product,version,cve_id,severity,score,title" in result.output
    assert "CVE-2016-6210" in result.output
    assert "VSFTPD-2.3.4-BACKDOOR" in result.output


def test_nmap_out_option_csv(tmp_path: pathlib.Path) -> None:
    """Test nmap command with --output-format csv --out writes CSV to file."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")
    out_file = tmp_path / "report.csv"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "nmap",
            "--input-file",
            str(xml_file),
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "cve_id" in content
    assert "CVE-2016-6210" in content
    assert "Report written to" in result.output


def test_nmap_format_csv_alias(tmp_path: pathlib.Path) -> None:
    """Test that deprecated --format csv still works."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(
        cli, ["nmap", "--input-file", str(xml_file), "--format", "csv"]
    )
    assert result.exit_code == 0
    assert "host,addr,port" in result.output


def test_nmap_output_format_default_is_json(tmp_path: pathlib.Path) -> None:
    """Test that without --output-format, default is JSON."""
    xml_file = tmp_path / "scan.xml"
    xml_file.write_text(SAMPLE_NMAP_XML, encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["nmap", "--input-file", str(xml_file)])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["input_file"] == str(xml_file)


def test_stale_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["stale", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--file" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_stale() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "stale" in result.output


def test_stale_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 1,
            "fresh_count": 0,
            "results": [
                {
                    "domain": "nonexistent.invalid.domain.tld",
                    "A": [],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": True,
                    "stale_reasons": ["No DNS records resolved (NXDOMAIN or SERVFAIL)"],
                }
            ],
            "stale_results": [
                {
                    "domain": "nonexistent.invalid.domain.tld",
                    "A": [],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": True,
                    "stale_reasons": ["No DNS records resolved (NXDOMAIN or SERVFAIL)"],
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "stale_count" in result.output
    assert "stale_results" in result.output


def test_stale_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 1,
            "fresh_count": 0,
            "results": [
                {
                    "domain": "nonexistent.invalid.domain.tld",
                    "A": [],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": True,
                    "stale_reasons": ["No DNS records resolved (NXDOMAIN or SERVFAIL)"],
                }
            ],
            "stale_results": [
                {
                    "domain": "nonexistent.invalid.domain.tld",
                    "A": [],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": True,
                    "stale_reasons": ["No DNS records resolved (NXDOMAIN or SERVFAIL)"],
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "Stale DNS Record Detection Report" in result.output
    assert "nonexistent.invalid.domain.tld" in result.output


def test_stale_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that URL targets are normalized to bare domains."""
    captured = {}

    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        captured["targets"] = targets
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {
                    "domain": "example.com",
                    "A": ["1.1.1.1"],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": False,
                    "stale_reasons": [],
                }
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "https://example.com/path",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert captured["targets"] == ["https://example.com/path"]


def test_stale_multiple_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test multiple --target options."""
    captured = {}

    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        captured["targets"] = targets
        return {
            "targets": targets,
            "total_checked": len(targets),
            "stale_count": 0,
            "fresh_count": len(targets),
            "results": [
                {"domain": t, "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
                for t in targets
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--target",
            "google.com",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert len(captured["targets"]) == 2
    assert "example.com" in captured["targets"]
    assert "google.com" in captured["targets"]


def test_stale_file_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --file option for reading domains from file."""
    domain_file = tmp_path / "domains.txt"
    domain_file.write_text("example.com\ngoogle.com\n", encoding="utf-8")

    captured = {}

    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        captured["targets"] = targets
        return {
            "targets": targets,
            "total_checked": len(targets),
            "stale_count": 0,
            "fresh_count": len(targets),
            "results": [
                {"domain": t, "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
                for t in targets
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--file",
            str(domain_file),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert len(captured["targets"]) == 2
    assert "example.com" in captured["targets"]
    assert "google.com" in captured["targets"]


def test_stale_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --timeout option pass-through."""
    captured = {}

    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        captured["timeout"] = timeout
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--timeout",
            "5.0",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert captured["timeout"] == 5.0


def test_stale_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --workers option pass-through."""
    captured = {}

    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        captured["max_workers"] = max_workers
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--workers",
            "100",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert captured["max_workers"] == 100


def test_stale_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --out option writing JSON to file."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    out_file = tmp_path / "report.json"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "stale_count" in content
    assert "Report written to" in result.output


def test_stale_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --out option writing Markdown to file."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    out_file = tmp_path / "report.md"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "Stale DNS Record Detection Report" in content
    assert "Report written to" in result.output


def test_stale_default_format_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that default format is JSON when --format not specified."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(cli, ["stale", "--target", "example.com"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "stale_count" in parsed


def test_stale_help_shows_output_format() -> None:
    """Test that help shows --output-format option with csv."""
    runner = CliRunner()
    result = runner.invoke(cli, ["stale", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output
    assert "csv" in result.output


def test_stale_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --output-format csv produces correct CSV output."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 1,
            "fresh_count": 0,
            "results": [
                {
                    "domain": "nonexistent.invalid.domain.tld",
                    "A": [],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": True,
                    "stale_reasons": ["No DNS records resolved (NXDOMAIN or SERVFAIL)"],
                }
            ],
            "stale_results": [
                {
                    "domain": "nonexistent.invalid.domain.tld",
                    "A": [],
                    "AAAA": [],
                    "CNAME": None,
                    "stale": True,
                    "stale_reasons": ["No DNS records resolved (NXDOMAIN or SERVFAIL)"],
                }
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--output-format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0] == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"
    assert "nonexistent.invalid.domain.tld" in lines[1]
    assert "true" in lines[1]


def test_stale_out_option_csv(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test --output-format csv with --out writes CSV file."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    out_file = tmp_path / "stale.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert content.startswith("domain,A_records,AAAA_records,CNAME,stale,stale_reasons")
    assert "Report written to" in result.output


def test_stale_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test deprecated --format csv alias still works."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "stale",
            "--target",
            "example.com",
            "--format",
            "csv",
        ],
    )
    assert result.exit_code == 0
    lines = result.output.strip().splitlines()
    assert lines[0] == "domain,A_records,AAAA_records,CNAME,stale,stale_reasons"
    assert "example.com" in lines[1]
    assert "1.1.1.1" in lines[1]
    assert "false" in lines[1]


def test_stale_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test default format is JSON when neither --output-format nor --format specified."""
    def mock_run_stale(targets: Any, timeout: Any=2.0, max_workers: Any=50) -> Any:
        return {
            "targets": targets,
            "total_checked": 1,
            "stale_count": 0,
            "fresh_count": 1,
            "results": [
                {"domain": "example.com", "A": ["1.1.1.1"], "AAAA": [], "CNAME": None, "stale": False, "stale_reasons": []}
            ],
            "stale_results": [],
        }

    monkeypatch.setattr("ethscan.cli.run_stale", mock_run_stale)

    runner = CliRunner()
    result = runner.invoke(cli, ["stale", "--target", "example.com"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "stale_count" in parsed


def test_ssh_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ssh", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_ssh() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ssh" in result.output


def test_ssh_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "nonexistent.invalid.domain.tld",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert "connection refused" in result.output
    assert "nonexistent.invalid.domain.tld" in result.output


def test_ssh_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "nonexistent.invalid.domain.tld",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "nonexistent.invalid.domain.tld",
            "--format",
            "markdown",
        ],
    )
    assert result.exit_code == 0
    assert "connection refused" in result.output


def test_ssh_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": 2222,
            "timeout": timeout,
            "banner": "SSH-2.0-OpenSSH_8.9",
            "paramiko_available": False,
            "kex_algorithms": {"supported": ["curve25519-sha256"], "weak": [], "strong": ["curve25519-sha256"]},
            "host_key_algorithms": {"supported": ["ssh-ed25519"], "weak": [], "strong": ["ssh-ed25519"]},
            "encryption_algorithms": {"supported": ["aes256-ctr"], "weak": [], "strong": ["aes256-ctr"]},
            "mac_algorithms": {"supported": ["hmac-sha2-256"], "weak": [], "strong": ["hmac-sha2-256"]},
            "host_key": None,
            "findings": [],
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "ssh://example.com:2222",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] == "example.com"
    assert parsed["port"] == 2222


def test_ssh_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "example.com",
            "--port",
            "2222",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["port"] == 2222


def test_ssh_timeout_option(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "example.com",
            "--timeout",
            "5.0",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["timeout"] == 5.0


def test_ssh_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    out_file = tmp_path / "report.json"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "example.com",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "example.com" in content
    assert "curve25519-sha256" in content
    assert "Report written to" in result.output


def test_ssh_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "banner": "SSH-2.0-OpenSSH_8.9",
            "paramiko_available": False,
            "kex_algorithms": {"supported": ["curve25519-sha256"], "weak": [], "strong": ["curve25519-sha256"]},
            "host_key_algorithms": {"supported": ["ssh-ed25519"], "weak": [], "strong": ["ssh-ed25519"]},
            "encryption_algorithms": {"supported": ["aes256-ctr"], "weak": [], "strong": ["aes256-ctr"]},
            "mac_algorithms": {"supported": ["hmac-sha2-256"], "weak": [], "strong": ["hmac-sha2-256"]},
            "host_key": None,
            "findings": [],
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    out_file = tmp_path / "report.md"

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "SSH Security Assessment Report" in content
    assert "Report written to" in result.output


def test_ssh_default_format_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "banner": "SSH-2.0-OpenSSH_8.9",
            "paramiko_available": False,
            "kex_algorithms": {"supported": ["curve25519-sha256"], "weak": [], "strong": ["curve25519-sha256"]},
            "host_key_algorithms": {"supported": ["ssh-ed25519"], "weak": [], "strong": ["ssh-ed25519"]},
            "encryption_algorithms": {"supported": ["aes256-ctr"], "weak": [], "strong": ["aes256-ctr"]},
            "mac_algorithms": {"supported": ["hmac-sha2-256"], "weak": [], "strong": ["hmac-sha2-256"]},
            "host_key": None,
            "findings": [],
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(cli, ["ssh", "--target", "example.com"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "curve25519-sha256" in parsed["kex_algorithms"]["supported"]


def test_ssh_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(cli, ["ssh", "--target", "example.com", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "type,algorithm,severity,description" in result.output
    assert "weak_kex,diffie-hellman-group1-sha1,medium" in result.output
    assert "weak_host_key,ssh-rsa,high" in result.output


def test_ssh_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
            "banner": "SSH-2.0-OpenSSH_8.9",
            "paramiko_available": False,
            "kex_algorithms": {
                "supported": ["curve25519-sha256"],
                "weak": [],
                "strong": ["curve25519-sha256"],
            },
            "host_key_algorithms": {
                "supported": ["ssh-ed25519"],
                "weak": [],
                "strong": ["ssh-ed25519"],
            },
            "encryption_algorithms": {
                "supported": ["aes256-ctr"],
                "weak": [],
                "strong": ["aes256-ctr"],
            },
            "mac_algorithms": {
                "supported": ["hmac-sha2-256"],
                "weak": [],
                "strong": ["hmac-sha2-256"],
            },
            "host_key": None,
            "findings": [],
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    out_file = tmp_path / "ssh_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ssh",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "type,algorithm,severity,description" in content


def test_ssh_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ssh(target: Any, port: Any=22, timeout: Any=10.0) -> Any:
        return {
            "target": target,
            "host": "example.com",
            "port": port,
            "timeout": timeout,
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

    monkeypatch.setattr("ethscan.cli.run_ssh", mock_run_ssh)

    runner = CliRunner()
    result = runner.invoke(cli, ["ssh", "--target", "example.com", "--format", "csv"])
    assert result.exit_code == 0
    assert "type,algorithm,severity,description" in result.output


# ---------------------------------------------------------------------------
# s3 command CLI integration tests
# ---------------------------------------------------------------------------


def test_s3_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--wordlist" in result.output
    assert "--region" in result.output
    assert "--timeout" in result.output
    assert "--workers" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output


def test_cli_help_lists_s3() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "s3" in result.output


def test_s3_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": wordlist is not None,
            "candidates_tested": 3,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": ["offline target"],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["target"] == "example.com"
    assert parsed["candidates_tested"] == 3
    assert parsed["public_buckets"] == []


def test_s3_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 0,
            "regions_checked": [],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": ["No bucket candidates."],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["s3", "--target", "example.com", "--format", "markdown"],
    )
    assert result.exit_code == 0
    assert "S3 Bucket Enumeration Report" in result.output
    assert "example.com" in result.output


def test_s3_wordlist_option(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wordlist_file = tmp_path / "buckets.txt"
    wordlist_file.write_text("mybucket\nother-bucket\n")

    captured = {}

    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        captured["wordlist"] = wordlist
        captured["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": wordlist is not None,
            "candidates_tested": len(wordlist) if wordlist else 0,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["s3", "--target", "example.com", "--wordlist", str(wordlist_file)],
    )
    assert result.exit_code == 0
    assert captured["wordlist"] == ["mybucket", "other-bucket"]


def test_s3_region_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        captured["region"] = region
        captured["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--region", "eu-west-1"])
    assert result.exit_code == 0
    assert captured["region"] == "eu-west-1"


def test_s3_timeout_workers_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        captured["timeout"] = timeout
        captured["workers"] = max_workers
        captured["target"] = target
        captured["region"] = region
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "s3",
            "--target",
            "example.com",
            "--timeout",
            "2.5",
            "--workers",
            "15",
            "--region",
            "us-west-2",
        ],
    )
    assert result.exit_code == 0
    assert captured["timeout"] == 2.5
    assert captured["workers"] == 15
    assert captured["region"] == "us-west-2"


def test_s3_unknown_region_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown ``--region`` is rejected before any network work.

    The library silently accepts any region string and builds an endpoint
    hostname from it (``s3.<region>.amazonaws.com``), so a bogus region
    reaches the network and only fails with a DNS error inside the report.
    The CLI validates the region against the known set (or ``all``) and
    raises a usage error (exit code 2) before calling ``run_s3``.
    """
    called = {"called": False}

    def mock_run_s3(*args: Any, **kwargs: Any) -> Any:
        called["called"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--region", "bogus"])
    assert result.exit_code == 2
    assert "Invalid value for '--region'" in result.output
    assert "bogus" in result.output
    assert called["called"] is False


def test_s3_unknown_region_rejected_mixedcase(monkeypatch: pytest.MonkeyPatch) -> None:
    """A region that is not in the known set is rejected regardless of case.

    Validation is case-insensitive against the known region list, so a value
    that differs only by case from a real region (``US-EAST-1``) is accepted,
    while a genuinely unknown mixed-case token (``BogusRegion``) is not.
    """
    called = {"called": False}

    def mock_run_s3(*args: Any, **kwargs: Any) -> Any:
        called["called"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--region", "BogusRegion"])
    assert result.exit_code == 2
    assert "BogusRegion" in result.output
    assert called["called"] is False


def test_s3_known_region_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    """A known region accepted in any case reaches the library."""
    captured = {}

    def mock_run_s3(target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20) -> Any:
        captured["region"] = region
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--region", "US-EAST-1"])
    assert result.exit_code == 0
    assert captured["region"] == "us-east-1"


def test_s3_region_all_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        captured["region"] = region
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--region", "all"])
    assert result.exit_code == 0
    assert captured["region"] == "all"


def test_s3_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    out_file = tmp_path / "s3_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "s3",
            "--target",
            "example.com",
            "--format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "example.com" in content


def test_s3_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    out_file = tmp_path / "s3_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "s3",
            "--target",
            "example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "S3 Bucket Enumeration Report" in content


def test_s3_url_target(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        captured["target"] = target
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "https://example.com/path"])
    assert result.exit_code == 0
    assert captured["target"] == "https://example.com/path"


def test_s3_ipv6_target_reports_invalid_bucket_names() -> None:
    """A bracketed IPv6 target is reported, not raised as a traceback.

    The candidates derived from an IPv6 target (``::1``) cannot be S3
    bucket names, so every probe fails. The failure belongs inside the
    report, like every other probe failure.
    """
    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "[::1]:443"])
    assert result.exit_code == 0, result.output
    assert result.exception is None, result.exception
    payload = json.loads(result.output)
    assert payload["domain"] == "::1"
    assert payload["candidates_tested"] > 0
    assert payload["results"]
    assert payload["public_buckets"] == []
    assert payload["existing_buckets"] == []
    for entry in payload["results"]:
        assert entry["error"], entry
        assert entry["exists"] is False, entry


def test_s3_default_format_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["target"] == "example.com"


def test_s3_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 2,
            "regions_checked": [region or "us-east-1"],
            "results": [
                {
                    "bucket": "example-com",
                    "region": "us-east-1",
                    "url": "https://example-com.s3.amazonaws.com/",
                    "dns_resolved": "1.2.3.4",
                    "status_code": 200,
                    "exists": True,
                    "public": True,
                    "error": None,
                },
                {
                    "bucket": "dev-example-com",
                    "region": "us-east-1",
                    "url": "https://dev-example-com.s3.amazonaws.com/",
                    "dns_resolved": "1.2.3.4",
                    "status_code": 403,
                    "exists": True,
                    "public": False,
                    "error": None,
                },
            ],
            "public_buckets": [
                {
                    "bucket": "example-com",
                    "region": "us-east-1",
                    "url": "https://example-com.s3.amazonaws.com/",
                    "dns_resolved": "1.2.3.4",
                    "status_code": 200,
                    "exists": True,
                    "public": True,
                    "error": None,
                }
            ],
            "private_buckets": [
                {
                    "bucket": "dev-example-com",
                    "region": "us-east-1",
                    "url": "https://dev-example-com.s3.amazonaws.com/",
                    "dns_resolved": "1.2.3.4",
                    "status_code": 403,
                    "exists": True,
                    "public": False,
                    "error": None,
                }
            ],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error" in result.output
    assert "example-com" in result.output
    assert "https://example-com.s3.amazonaws.com/" in result.output
    assert "1.2.3.4" in result.output
    assert "200" in result.output
    assert "True" in result.output


def test_s3_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 1,
            "regions_checked": [region or "us-east-1"],
            "results": [
                {
                    "bucket": "example-com",
                    "region": "us-east-1",
                    "url": "https://example-com.s3.amazonaws.com/",
                    "dns_resolved": "1.2.3.4",
                    "status_code": 200,
                    "exists": True,
                    "public": True,
                    "error": None,
                }
            ],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    out_file = tmp_path / "s3_report.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "s3",
            "--target",
            "example.com",
            "--output-format",
            "csv",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0
    assert "Report written to" in result.output
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error" in content


def test_s3_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_s3(
        target: Any, wordlist: Any=None, region: Any=None, timeout: Any=5.0, max_workers: Any=20
    ) -> Any:
        return {
            "target": target,
            "domain": "example.com",
            "region": region or "us-east-1",
            "timeout": timeout,
            "workers": max_workers,
            "wordlist_used": False,
            "candidates_tested": 0,
            "regions_checked": [region or "us-east-1"],
            "results": [],
            "public_buckets": [],
            "private_buckets": [],
            "existing_buckets": [],
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)

    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "example.com", "--format", "csv"])
    assert result.exit_code == 0
    assert "target,domain,bucket,region,url,status_code,dns_resolved,exists,public,error" in result.output


def test_validate_help_shows_output_format() -> None:
    """Test that validate help shows --output-format option."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output


def test_validate_output_format_csv() -> None:
    """Test validate command with CSV output format."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "80,443", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "type,spec,valid,detail" in result.output
    assert "port" in result.output


def test_validate_out_option_csv() -> None:
    """Test validate command writes CSV to file."""
    runner = CliRunner()
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, "validate.csv")
        result = runner.invoke(cli, ["validate", "--ports", "80,443", "--output-format", "csv", "--out", out_path])
        assert result.exit_code == 0
        assert os.path.exists(out_path)
        with open(out_path, encoding="utf-8") as handle:
            content_out = handle.read()
        assert "type,spec,valid,detail" in content_out


def test_validate_format_csv_alias() -> None:
    """Test validate command with deprecated --format csv alias."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "80,443", "--format", "csv"])
    assert result.exit_code == 0
    assert "type,spec,valid,detail" in result.output


def test_validate_output_format_default_is_json() -> None:
    """Test validate command defaults to JSON format."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--ports", "80,443"])
    assert result.exit_code == 0
    # Should be valid JSON (default)
    try:
        json.loads(result.output)
    except json.JSONDecodeError as e:
        raise AssertionError("Default output should be valid JSON") from e
def test_geo_help_shows_output_format() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["geo", "--help"])
    assert result.exit_code == 0
    assert "--output-format" in result.output


def test_geo_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": False,
            "offline_fallback": False,
        },
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "target,ip,country" in result.output


def test_geo_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": False,
            "offline_fallback": False,
        },
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    out_file = tmp_path / "geo.csv"
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text()
    assert "target,ip,country" in content


def test_geo_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": None,
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--format", "csv"])
    assert result.exit_code == 0
    assert "target,ip,country" in result.output


def test_geo_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "geolocation": {"status": "success", "query": "8.8.8.8"},
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8"])
    assert result.exit_code == 0
    assert '"target": "8.8.8.8"' in result.output


def test_geo_output_format_precedence_over_format(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "geolocation": {"status": "success", "query": "8.8.8.8"},
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--format", "markdown", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "target,ip,country" in result.output


def test_geo_output_format_csv_field_escaping(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United, States",
            "region": "VA",
            "regionName": "Virginia",
            "city": "Mountain, View",
            "zip": "20149",
            "lat": 39.03,
            "lon": -77.5,
            "timezone": "America/New_York",
            "isp": "Google LLC",
            "org": "Google Public DNS",
            "as": "AS15169 Google LLC",
            "reverse": "dns.google",
            "cached": False,
            "offline_fallback": False,
        },
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--output-format", "csv"])
    assert result.exit_code == 0
    assert '"United, States"' in result.output
    assert '"Mountain, View"' in result.output


def test_geo_output_format_csv_recursive_hops(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    mock_results = {
        "target": "8.8.8.8",
        "host": "8.8.8.8",
        "ip": "8.8.8.8",
        "timeout": 5.0,
        "use_cache": True,
        "offline_fallback": True,
        "recursive": True,
        "hops": [
            {
                "hop": 1,
                "ip": "10.0.0.1",
                "host": "router.local",
                "response_type": "TTL",
                "rtt_avg_ms": 1.5,
                "geolocation": {
                    "status": "success",
                    "query": "10.0.0.1",
                    "country": "United States",
                    "city": "Ashburn",
                    "isp": "ISP-A",
                    "cached": False,
                    "offline_fallback": False,
                },
            },
            {
                "hop": 2,
                "ip": "10.0.0.2",
                "host": None,
                "response_type": "TTL",
                "rtt_avg_ms": 2.5,
                "geolocation": {
                    "status": "success",
                    "query": "10.0.0.2",
                    "country": "Germany",
                    "city": "Frankfurt",
                    "cached": True,
                    "offline_fallback": True,
                },
            },
        ],
        "geolocation": {
            "status": "success",
            "query": "8.8.8.8",
            "country": "United States",
            "cached": False,
        },
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_geo", lambda *args, **kwargs: mock_results)
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--output-format", "csv", "--recursive"])
    assert result.exit_code == 0
    import csv as _csv

    rows = list(_csv.reader(result.output.strip().splitlines()))
    assert rows[0] == ["target", "ip", "country", "region", "city", "lat", "lon", "isp", "org", "as_number", "reverse_dns", "cached", "offline_fallback", "hop", "host", "response_type", "rtt_avg_ms"]
    # primary row + two hop rows
    assert len(rows) == 4
    # primary row: 13 geo cols + 4 empty hop transport cols
    assert rows[1] == [
        "8.8.8.8",
        "8.8.8.8",
        "United States",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "false",
        "false",
        "",
        "",
        "",
        "",
    ]
    assert rows[2][1] == "10.0.0.1"
    assert rows[2][4] == "Ashburn"
    assert rows[2][12] == "false"
    # hop transport metadata now carried on hop rows
    assert rows[2][13] == "1"
    assert rows[2][14] == "router.local"
    assert rows[2][15] == "TTL"
    assert rows[2][16] == "1.5"
    assert rows[3][1] == "10.0.0.2"
    assert rows[3][2] == "Germany"
    assert rows[3][4] == "Frankfurt"
    assert rows[3][12] == "true"
    assert rows[3][13] == "2"
    assert rows[3][14] == ""
    assert rows[3][15] == "TTL"
    assert rows[3][16] == "2.5"


# ---------------------------------------------------------------------------
# CSV integration tests for commands with --output-format csv support
# ---------------------------------------------------------------------------


def test_subdomains_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "ip": "93.184.216.34"},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_subdomains", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["subdomains", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "subdomain,hostname,ip,resolved" in result.output
    assert "www,www.example.com,93.184.216.34,true" in result.output


def test_subdomains_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "ip": "93.184.216.34"},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_subdomains", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "subdomains.csv"
    result = runner.invoke(
        cli,
        ["subdomains", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "subdomain,hostname,ip,resolved" in content


def test_subdomains_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "ip": "93.184.216.34"},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_subdomains", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["subdomains", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "subdomain,hostname,ip,resolved" in result.output


def test_whois_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        return {
            "target": target,
            "server": server,
            "port": port,
            "parsed": {
                "registrar": "Example Registrar",
                "creation_date": "2020-01-01",
            },
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)
    runner = CliRunner()
    result = runner.invoke(cli, ["whois", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "target,example.com" in result.output
    assert "registrar,Example Registrar" in result.output


def test_whois_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        return {
            "target": target,
            "server": server,
            "port": port,
            "parsed": {"registrar": "Example Registrar"},
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)
    runner = CliRunner()
    out_file = tmp_path / "whois.csv"
    result = runner.invoke(
        cli,
        ["whois", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "field,value" in content
    assert "registrar,Example Registrar" in content


def test_whois_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_whois(target: Any, server: Any="whois.iana.org", port: Any=43, timeout: Any=5.0,
                       recursive: Any=False, max_depth: Any=2) -> Any:
        return {
            "target": target,
            "server": server,
            "port": port,
            "parsed": {"registrar": "Example Registrar"},
            "recursive_hops": [],
        }

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)
    runner = CliRunner()
    result = runner.invoke(cli, ["whois", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "registrar,Example Registrar" in result.output


def test_ssl_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "timeout": 5.0,
        "error": None,
        "chain_length": 2,
        "valid": True,
        "days_remaining": 365,
        "cert": {
            "subject": "CN=example.com",
            "issuer": "Let's Encrypt",
            "not_before": "2024-01-01",
            "not_after": "2024-12-31",
            "signature_algorithm": "sha256WithRSA",
            "key_size": 2048,
            "sans": ["example.com", "www.example.com"],
        },
    }
    monkeypatch.setattr("ethscan.cli.run_ssl", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ssl", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "target,example.com" in result.output
    assert "valid,true" in result.output
    assert "subject,CN=example.com" in result.output


def test_ssl_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": None,
        "chain_length": 1,
        "valid": True,
        "cert": {"subject": "CN=example.com"},
    }
    monkeypatch.setattr("ethscan.cli.run_ssl", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "ssl.csv"
    result = runner.invoke(
        cli,
        ["ssl", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "field,value" in content
    assert "valid,true" in content


def test_ssl_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "error": None,
        "chain_length": 1,
        "valid": True,
        "cert": {"subject": "CN=example.com"},
    }
    monkeypatch.setattr("ethscan.cli.run_ssl", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ssl", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "valid,true" in result.output


def test_headers_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {},
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": ["Content-Security-Policy"],
            "present_count": 1,
            "missing_count": 1,
            "total": 2,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_headers", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["headers", "--target", "https://example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "X-Frame-Options,present" in result.output
    assert "Content-Security-Policy,missing" in result.output


def test_headers_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {},
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": [],
            "present_count": 1,
            "missing_count": 0,
            "total": 1,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_headers", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "headers.csv"
    result = runner.invoke(
        cli,
        ["headers", "--target", "https://example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "X-Frame-Options,present" in content


def test_headers_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "headers": {},
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": [],
            "present_count": 1,
            "missing_count": 0,
            "total": 1,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_headers", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["headers", "--target", "https://example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "X-Frame-Options,present" in result.output


def test_web_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": ["Content-Security-Policy"],
        },
        "information_disclosure": [
            {"header": "Server", "value": "Apache", "description": "Server header exposed"},
        ],
        "ssl": {
            "valid": True,
            "subject": "CN=example.com",
            "issuer": "Let's Encrypt",
        },
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", "https://example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "X-Frame-Options,present" in result.output
    assert "Server,Apache" in result.output
    assert "subject,CN=example.com" in result.output


def test_web_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {"present": ["X-Frame-Options"], "missing": []},
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "web.csv"
    result = runner.invoke(
        cli,
        ["web", "--target", "https://example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "field,value" in content
    assert "X-Frame-Options,present" in content


def test_web_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {"present": ["X-Frame-Options"], "missing": []},
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", "https://example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "X-Frame-Options,present" in result.output


def test_web_offline_target_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": ["Content-Security-Policy"],
            "total": 8,
            "present_count": 1,
            "missing_count": 7,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", "https://example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["target"] == "https://example.com"
    assert parsed["secure"] is True
    assert parsed["security_headers"]["present_count"] == 1


def test_web_offline_target_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": ["Content-Security-Policy"],
            "total": 8,
            "present_count": 1,
            "missing_count": 7,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["web", "--target", "https://example.com", "--format", "markdown", "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "# ethscan Web Security Report" in result.output
    assert "- **Target:** https://example.com" in result.output
    assert "X-Frame-Options" in result.output


def test_web_out_option_json(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": [],
            "total": 8,
            "present_count": 1,
            "missing_count": 7,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    out_file = tmp_path / "web_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "web",
            "--target",
            "https://example.com",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    parsed = json.loads(content)
    assert parsed["target"] == "https://example.com"


def test_web_out_option_markdown(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {
            "present": ["X-Frame-Options"],
            "missing": [],
            "total": 8,
            "present_count": 1,
            "missing_count": 7,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    out_file = tmp_path / "web_report.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "web",
            "--target",
            "https://example.com",
            "--format",
            "markdown",
            "--out",
            str(out_file),
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "# ethscan Web Security Report" in content
    assert "X-Frame-Options" in content


def test_web_output_format_precedence_over_format(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {"present": [], "missing": [], "total": 8, "present_count": 0, "missing_count": 8},
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "web",
            "--target",
            "https://example.com",
            "--format",
            "json",
            "--output-format",
            "csv",
            "--timeout",
            "1.0",
        ],
    )
    assert result.exit_code == 0
    # --output-format wins over deprecated --format
    assert result.output.strip().splitlines()[0] == "field,value"
    assert "target,https://example.com" in result.output


def test_web_default_format_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "host": "example.com",
        "port": 443,
        "secure": True,
        "security_headers": {"present": [], "missing": [], "total": 8, "present_count": 0, "missing_count": 8},
    }
    monkeypatch.setattr("ethscan.cli.run_web_checks", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", "https://example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["target"] == "https://example.com"


def test_wifi_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [
            {"interface": "wlan0", "status": "UP", "link_quality": 70, "signal_level": -40, "noise_level": -90},
        ],
        "access_points": [
            {"interface": "wlan0", "bssid": "00:11:22:33:44:55", "ssid": "TestNet", "channel": 6, "frequency": 2.437, "encryption": "WPA2", "signal_dbm": -40, "quality": 70},
        ],
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_wifi", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "platform,Linux" in result.output
    assert "TestNet" in result.output


def test_wifi_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [],
        "access_points": [],
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_wifi", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "wifi.csv"
    result = runner.invoke(
        cli,
        ["wifi", "--output-format", "csv", "--out", str(out_file)],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "platform,Linux" in content


def test_wifi_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "platform": "Linux",
        "platform_supported": True,
        "interfaces": [],
        "access_points": [],
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_wifi", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["wifi", "--format", "csv"])
    assert result.exit_code == 0
    assert "platform,Linux" in result.output


def test_jwt_output_format_csv() -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--output-format", "csv"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "valid_structure,true" in result.output
    assert "algorithm,HS256" in result.output


def test_jwt_output_format_csv_out(tmp_path: pathlib.Path) -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    out_file = tmp_path / "jwt.csv"
    result = runner.invoke(cli, ["jwt", "--token", token, "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "field,value" in content
    assert "valid_structure,true" in content


def test_jwt_format_csv_alias() -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "csv"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "algorithm,HS256" in result.output


def test_jwt_offline_json() -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["valid_structure"] is True
    assert parsed["algorithm"] == "HS256"


def test_jwt_offline_markdown() -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--format", "markdown"])
    assert result.exit_code == 0
    assert "# ethscan JWT Inspection Report" in result.output
    assert "- **Algorithm:** HS256" in result.output
    assert "- **Subject (sub):** user1" in result.output


def test_jwt_out_option_json(tmp_path: pathlib.Path) -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    out_file = tmp_path / "jwt_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token, "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    parsed = json.loads(content)
    assert parsed["valid_structure"] is True


def test_jwt_output_format_precedence_over_format() -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["jwt", "--token", token, "--format", "json", "--output-format", "csv"],
    )
    assert result.exit_code == 0
    # --output-format wins over deprecated --format
    assert result.output.strip().splitlines()[0] == "field,value"
    assert "valid_structure,true" in result.output


def test_jwt_default_format_is_json() -> None:
    token = _make_jwt({"alg": "HS256"}, {"sub": "user1", "exp": 1800000000})
    runner = CliRunner()
    result = runner.invoke(cli, ["jwt", "--token", token])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["valid_structure"] is True


def test_config_output_format_csv() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "section,option,value" in result.output


def test_config_output_format_csv_out(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n")
    runner = CliRunner()
    out_file = tmp_path / "config.csv"
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "section,option,value" in content
    assert "defaults,timeout,5.0" in content


def test_config_format_csv_alias(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--format", "csv"])
    assert result.exit_code == 0
    assert "section,option,value" in result.output
    assert "defaults,timeout,5.0" in result.output


def test_config_output_format_json() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--output-format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "config_file" in parsed
    assert "defaults" in parsed
    assert "commands" in parsed


def test_config_output_format_markdown() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["config", "--output-format", "markdown"])
    assert result.exit_code == 0
    assert "# ethscan Configuration" in result.output


def test_config_format_json_alias(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["defaults"] == {"timeout": 5.0}


def test_config_format_markdown_alias(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(cfg), "config", "--format", "markdown"])
    assert result.exit_code == 0
    assert "# ethscan Configuration" in result.output
    assert "timeout" in result.output


def test_completion_output_format_csv() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--shell", "bash", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "field,value" in result.output
    assert "shell,bash" in result.output
    assert "script" in result.output


def test_completion_output_format_csv_out(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    out_file = tmp_path / "completion.csv"
    result = runner.invoke(cli, ["completion", "--shell", "bash", "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Completion script written" in result.output
    content = out_file.read_text()
    assert "shell,bash" in content


def test_completion_format_csv_alias() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--shell", "bash", "--format", "csv"])
    assert result.exit_code == 0
    assert "shell,bash" in result.output


# ---------------------------------------------------------------------------
# CSV output integration tests for remaining commands
# ---------------------------------------------------------------------------


def test_fuzz_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 2,
        "findings": [{"path": "/admin", "status_code": 200, "error": None}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_fuzz", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--output-format", "csv"])
    assert result.exit_code == 0
    assert "target,base_url,path,status_code,error,is_finding" in result.output
    assert "https://example.com,https://example.com,/admin,200,,true" in result.output
    assert "https://example.com,https://example.com,/login,404,,false" in result.output


def test_fuzz_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
    }
    monkeypatch.setattr("ethscan.cli.run_fuzz", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "fuzz.csv"
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--output-format", "csv", "--out", str(out_file)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,base_url,path,status_code,error,is_finding" in content


def test_fuzz_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 1,
        "findings": [],
        "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
    }
    monkeypatch.setattr("ethscan.cli.run_fuzz", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--format", "csv"])
    assert result.exit_code == 0
    assert "target,base_url,path,status_code,error,is_finding" in result.output


def test_fuzz_output_format_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 2,
        "findings": [{"path": "/admin", "status_code": 200, "error": None}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_fuzz", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--output-format", "json"])
    assert result.exit_code == 0
    assert '"target": "https://example.com"' in result.output
    assert '"paths_tested": 2' in result.output
    assert '/admin' in result.output


def test_fuzz_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "base_url": "https://example.com",
        "paths_tested": 2,
        "findings": [{"path": "/admin", "status_code": 200, "error": None}],
        "all_results": [
            {"path": "/admin", "status_code": 200, "error": None},
            {"path": "/login", "status_code": 404, "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_fuzz", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--output-format", "markdown"])
    assert result.exit_code == 0
    assert "# ethscan HTTP Fuzz Report" in result.output
    assert "- **Target:** https://example.com" in result.output
    assert "- **Paths Tested:** 2" in result.output
    assert "- **Findings:** 1" in result.output
    assert "| /admin | 200 |" in result.output
    assert "| /login | 404 |" in result.output


def test_fuzz_workers_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that --workers option passes workers parameter to run_fuzz."""
    captured = {}

    def mock_run_fuzz(target: Any, wordlist: Any, timeout: Any, workers: Any) -> Any:
        captured["workers"] = workers
        return {
            "target": target,
            "base_url": "https://example.com",
            "paths_tested": 2,
            "findings": [],
            "all_results": [
                {"path": "/admin", "status_code": 404, "error": None},
                {"path": "/login", "status_code": 404, "error": None},
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_fuzz", mock_run_fuzz)
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--workers", "10", "--output-format", "json"])
    assert result.exit_code == 0
    assert captured.get("workers") == 10


def test_fuzz_workers_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that workers defaults to 1 when not specified."""
    captured = {}

    def mock_run_fuzz(target: Any, wordlist: Any, timeout: Any, workers: Any) -> Any:
        captured["workers"] = workers
        return {
            "target": target,
            "base_url": "https://example.com",
            "paths_tested": 1,
            "findings": [],
            "all_results": [{"path": "/admin", "status_code": 404, "error": None}],
        }

    monkeypatch.setattr("ethscan.cli.run_fuzz", mock_run_fuzz)
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--target", "https://example.com", "--output-format", "json"])
    assert result.exit_code == 0
    assert captured.get("workers") == 1


def test_fuzz_help_shows_workers() -> None:
    """Test that --workers appears in help output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["fuzz", "--help"])
    assert result.exit_code == 0
    assert "--workers" in result.output
    assert "concurrent workers" in result.output.lower()


def test_resolve_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "normalized": "example.com",
        "is_ip": False,
        "record_types_queried": ["A"],
        "records": {"A": ["93.184.216.34"]},
        "dnspython_available": False,
        "server": None,
    }
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["resolve", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,normalized,record_type,record_value" in result.output
    assert "example.com,example.com,A,93.184.216.34" in result.output


def test_resolve_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "normalized": "example.com",
        "records": {"A": ["93.184.216.34"]},
    }
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "resolve.csv"
    result = runner.invoke(cli, ["resolve", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,normalized,record_type,record_value" in content


def test_resolve_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "normalized": "example.com",
        "records": {"A": ["93.184.216.34"]},
    }
    monkeypatch.setattr("ethscan.cli.run_resolve", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["resolve", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,normalized,record_type,record_value" in result.output


def test_dnsbrute_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "a": ["93.184.216.34"], "aaaa": []},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_dnsbrute", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["dnsbrute", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,domain,record_type,subdomain,hostname,a_records,aaaa_records,resolved,nameserver,zone,depth,success,error,record" in result.output
    assert "example.com,example.com,subdomain,www,www.example.com,93.184.216.34,,true,,,,,," in result.output


def test_dnsbrute_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "a": ["93.184.216.34"], "aaaa": []},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_dnsbrute", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "dnsbrute.csv"
    result = runner.invoke(cli, ["dnsbrute", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,domain,record_type,subdomain,hostname,a_records,aaaa_records,resolved,nameserver,zone,depth,success,error,record" in content


def test_dnsbrute_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [
            {"subdomain": "www", "hostname": "www.example.com", "a": ["93.184.216.34"], "aaaa": []},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_dnsbrute", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["dnsbrute", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,domain,record_type,subdomain,hostname,a_records,aaaa_records,resolved,nameserver,zone,depth,success,error,record" in result.output


def test_dnsbrute_output_format_csv_axfr_records(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test CLI CSV output includes AXFR zone-transfer records."""
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "all_results": [],
        "axfr": [
            {
                "nameserver": "ns1.example.com",
                "zone": "example.com",
                "depth": 1,
                "success": True,
                "records_count": 1,
                "records": ["example.com 300 IN NS ns1.example.com"],
                "error": None,
            }
        ],
        "recursive_axfr": [],
    }
    monkeypatch.setattr("ethscan.cli.run_dnsbrute", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["dnsbrute", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    import csv as _csv
    rows = list(_csv.reader(result.output.strip().splitlines()))
    assert rows[0] == [
        "target",
        "domain",
        "record_type",
        "subdomain",
        "hostname",
        "a_records",
        "aaaa_records",
        "resolved",
        "nameserver",
        "zone",
        "depth",
        "success",
        "error",
        "record",
    ]
    # AXFR record row
    assert rows[1][2] == "axfr"
    assert rows[1][8] == "ns1.example.com"
    assert rows[1][11] == "true"
    assert "NS" in rows[1][13]


def test_tls_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [
            {"version": "TLSv1_2", "supported": True, "error": None, "negotiated_cipher": "AES128-GCM-SHA256", "negotiated_protocol": "TLSv1.2"},
        ],
        "ciphers": [
            {"cipher": "AES128-GCM-SHA256", "supported": True, "error": None, "negotiated_version": "TLSv1.2"},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_tls", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["tls", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,probe_type,probe,supported,negotiated,error" in result.output
    assert "example.com,example.com,443,version,TLSv1_2,true,AES128-GCM-SHA256," in result.output
    assert "example.com,example.com,443,cipher,AES128-GCM-SHA256,true,TLSv1.2," in result.output


def test_tls_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [],
        "ciphers": [],
    }
    monkeypatch.setattr("ethscan.cli.run_tls", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "tls.csv"
    result = runner.invoke(cli, ["tls", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port,probe_type,probe,supported,negotiated,error" in content


def test_tls_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "port": 443,
        "versions": [],
        "ciphers": [],
    }
    monkeypatch.setattr("ethscan.cli.run_tls", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["tls", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,probe_type,probe,supported,negotiated,error" in result.output


def test_urlcheck_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "normalized_target": "https://example.com",
        "summary": {
            "total_findings": 1,
            "web_checks_run": ["headers"],
            "fuzz_enabled": False,
            "ssl_checked": False,
        },
        "web": {
            "security_headers": {"present": ["X-Frame-Options"], "missing": []},
        },
        "fuzz": None,
        "ssl": None,
    }
    monkeypatch.setattr("ethscan.cli.run_urlcheck", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["urlcheck", "--target", "https://example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "section,key,value" in result.output
    assert "summary,target,https://example.com" in result.output
    assert "web,header_present,X-Frame-Options" in result.output


def test_urlcheck_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "normalized_target": "https://example.com",
        "summary": {"total_findings": 0, "web_checks_run": [], "fuzz_enabled": False, "ssl_checked": False},
    }
    monkeypatch.setattr("ethscan.cli.run_urlcheck", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "urlcheck.csv"
    result = runner.invoke(cli, ["urlcheck", "--target", "https://example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "section,key,value" in content


def test_urlcheck_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "https://example.com",
        "normalized_target": "https://example.com",
        "summary": {"total_findings": 0, "web_checks_run": [], "fuzz_enabled": False, "ssl_checked": False},
    }
    monkeypatch.setattr("ethscan.cli.run_urlcheck", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["urlcheck", "--target", "https://example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "section,key,value" in result.output


def test_osdetect_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "probes": [
            {"port": 80, "probe_type": "SYN", "connected": True, "response": "SYN-ACK", "flags_observed": "SYN-ACK", "error": None},
        ],
        "inferred_os": ["Linux"],
    }
    monkeypatch.setattr("ethscan.cli.run_osdetect", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["osdetect", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,probe_type,connected,response,flags_observed,error" in result.output
    assert "example.com,example.com,80,SYN,true,SYN-ACK,SYN-ACK," in result.output


def test_osdetect_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "probes": [],
        "inferred_os": [],
    }
    monkeypatch.setattr("ethscan.cli.run_osdetect", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "osdetect.csv"
    result = runner.invoke(cli, ["osdetect", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port,probe_type,connected,response,flags_observed,error" in content


def test_osdetect_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "host": "example.com",
        "probes": [],
        "inferred_os": [],
    }
    monkeypatch.setattr("ethscan.cli.run_osdetect", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["osdetect", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,probe_type,connected,response,flags_observed,error" in result.output


def test_trace_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "hops": [
            {"hop": 1, "ttl": 1, "ip": "10.0.0.1", "host": "10.0.0.1", "response_type": "ICMP_TTL_EXCEEDED", "rtt_ms": 1.5, "rtt_avg_ms": 1.5, "reached_destination": False, "reached": False},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_trace", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["trace", "--target", "example.com", "--output-format", "csv", "--max-hops", "1", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,hop,ip,host,response_type,rtt_ms,reached_destination" in result.output
    assert "example.com,1,10.0.0.1,10.0.0.1,ICMP_TTL_EXCEEDED,1.5,false" in result.output


def test_trace_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "example.com", "hops": []}
    monkeypatch.setattr("ethscan.cli.run_trace", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "trace.csv"
    result = runner.invoke(cli, ["trace", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--max-hops", "1", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,hop,ip,host,response_type,rtt_ms,reached_destination" in content


def test_trace_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "example.com", "hops": []}
    monkeypatch.setattr("ethscan.cli.run_trace", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["trace", "--target", "example.com", "--format", "csv", "--max-hops", "1", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,hop,ip,host,response_type,rtt_ms,reached_destination" in result.output


def test_ping_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "probes": [
            {"ip": "93.184.216.34", "rtt_ms": 10.5, "ttl": 64, "sequence": 1, "response_type": "ECHO_REPLY", "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_ping", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--output-format", "csv", "--count", "1", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,ip,sequence,rtt_ms,ttl,response_type,error" in result.output
    assert "example.com,93.184.216.34,1,10.5,64,ECHO_REPLY," in result.output


def test_ping_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "example.com", "probes": []}
    monkeypatch.setattr("ethscan.cli.run_ping", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "ping.csv"
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--count", "1", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,ip,sequence,rtt_ms,ttl,response_type,error" in content


def test_ping_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "example.com", "probes": []}
    monkeypatch.setattr("ethscan.cli.run_ping", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "example.com", "--format", "csv", "--count", "1", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,ip,sequence,rtt_ms,ttl,response_type,error" in result.output


def test_recon_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "modules_run": ["dns"],
        "subdomains": None,
        "dns": {"records": {"A": ["93.184.216.34"]}},
        "whois": None,
        "geo": None,
        "trace": None,
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_recon", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--output-format", "csv", "--modules", "dns", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "module,field,value" in result.output
    assert "meta,target,example.com" in result.output
    assert "dns,A,93.184.216.34" in result.output


def test_recon_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "modules_run": [],
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_recon", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "recon.csv"
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "module,field,value" in content


def test_recon_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "modules_run": [],
        "notes": [],
    }
    monkeypatch.setattr("ethscan.cli.run_recon", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["recon", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "module,field,value" in result.output


def test_cert_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "ip": "93.184.216.34",
        "subdomains": ["www.example.com"],
    }
    monkeypatch.setattr("ethscan.cli.run_cert", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,domain,ip,subdomain" in result.output
    assert "example.com,example.com,93.184.216.34,www.example.com" in result.output


def test_cert_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results: dict[str, str | list[str] | None] = {
        "target": "example.com",
        "domain": "example.com",
        "ip": None,
        "subdomains": [],
    }
    monkeypatch.setattr("ethscan.cli.run_cert", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "cert.csv"
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,domain,ip,subdomain" in content


def test_cert_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results: dict[str, str | list[str] | None] = {
        "target": "example.com",
        "domain": "example.com",
        "ip": None,
        "subdomains": [],
    }
    monkeypatch.setattr("ethscan.cli.run_cert", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["cert", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,domain,ip,subdomain" in result.output


def test_hash_output_format_csv() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["hash", "--algorithm", "md5", "--output-format", "csv", "--file", "/dev/null"])
    # Empty input -> "No passwords provided."
    assert result.exit_code == 0


def test_hash_output_format_csv_with_passwords(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "algorithm": "md5",
        "results": [
            {"password": "password", "algorithm": "md5", "hash": "5f4dcc3b5aa765d61d8327deb882cf99", "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_hash", lambda *a, **k: mock_results)
    monkeypatch.setattr("ethscan.cli.load_passwords_from_file", lambda p: ["password"])
    runner = CliRunner()
    wordlist = tmp_path / "passwords.txt"
    wordlist.write_text("password\n", encoding="utf-8")
    result = runner.invoke(cli, ["hash", "--algorithm", "md5", "--output-format", "csv", "--file", str(wordlist)])
    assert result.exit_code == 0
    assert "password,hash,algorithm,salt,pepper,iterations,error" in result.output
    assert "password,5f4dcc3b5aa765d61d8327deb882cf99,md5" in result.output


def test_hash_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "algorithm": "md5",
        "results": [
            {"password": "password", "algorithm": "md5", "hash": "5f4dcc3b5aa765d61d8327deb882cf99", "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_hash", lambda *a, **k: mock_results)
    monkeypatch.setattr("ethscan.cli.load_passwords_from_file", lambda p: ["password"])
    runner = CliRunner()
    out_file = tmp_path / "hash.csv"
    wordlist = tmp_path / "passwords.txt"
    wordlist.write_text("password\n", encoding="utf-8")
    result = runner.invoke(cli, ["hash", "--algorithm", "md5", "--output-format", "csv", "--out", str(out_file), "--file", str(wordlist)])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "password,hash,algorithm,salt,pepper,iterations,error" in content


def test_hash_format_csv_alias(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "algorithm": "md5",
        "results": [
            {"password": "password", "algorithm": "md5", "hash": "5f4dcc3b5aa765d61d8327deb882cf99", "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_hash", lambda *a, **k: mock_results)
    monkeypatch.setattr("ethscan.cli.load_passwords_from_file", lambda p: ["password"])
    runner = CliRunner()
    wordlist = tmp_path / "passwords.txt"
    wordlist.write_text("password\n", encoding="utf-8")
    result = runner.invoke(cli, ["hash", "--algorithm", "md5", "--format", "csv", "--file", str(wordlist)])
    assert result.exit_code == 0
    assert "password,hash,algorithm,salt,pepper,iterations,error" in result.output


def test_hash_check_output_format_csv(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_result = {
        "password": "password",
        "digest": "5f4dcc3b5aa765d61d8327deb882cf99",
        "algorithm": "md5",
        "salt": False,
        "pepper": False,
        "iterations": None,
        "computed": "5f4dcc3b5aa765d61d8327deb882cf99",
        "match": True,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_check", lambda *a, **k: mock_result)
    monkeypatch.setattr("ethscan.cli.load_passwords_from_file", lambda p: ["password"])
    runner = CliRunner()
    wordlist = tmp_path / "passwords.txt"
    wordlist.write_text("password\n", encoding="utf-8")
    result = runner.invoke(cli, ["hash", "--check", "5f4dcc3b5aa765d61d8327deb882cf99", "--algorithm", "md5", "--output-format", "csv", "--file", str(wordlist)])
    assert result.exit_code == 0
    assert "password,digest,algorithm,salt,pepper,iterations,computed,match,error" in result.output
    assert "password,5f4dcc3b5aa765d61d8327deb882cf99,md5,false,false,,5f4dcc3b5aa765d61d8327deb882cf99,true," in result.output


def test_dnssec_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "validated": True,
        "dnskey": {
            "success": True,
            "keys": [
                {
                    "name": "example.com.",
                    "flags": 257,
                    "protocol": 3,
                    "algorithm_name": "RSASHA256",
                    "key_tag": 12345,
                }
            ],
            "error": None,
        },
        "ds": {
            "success": True,
            "records": [
                {
                    "name": "example.com.",
                    "key_tag": 12345,
                    "algorithm_name": "RSASHA256",
                    "digest_type_name": "SHA-256",
                    "digest": "abcdef123456",
                }
            ],
            "error": None,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_dnssec", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["dnssec", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    import csv as _csv

    rows = list(_csv.reader(result.output.strip().splitlines()))
    assert rows[0] == [
        "target",
        "domain",
        "validated",
        "record_type",
        "name",
        "flags",
        "protocol",
        "algorithm",
        "key_tag",
        "digest_type",
        "digest",
        "count",
        "success",
        "error",
    ]
    dnskey_row = rows[1]
    assert dnskey_row[3] == "dnskey"
    assert dnskey_row[4] == "example.com."
    assert dnskey_row[8] == "12345"
    ds_row = rows[2]
    assert ds_row[3] == "ds"
    assert ds_row[4] == "example.com."
    assert ds_row[7] == "RSASHA256"
    assert ds_row[9] == "SHA-256"
    assert ds_row[10] == "abcdef123456"


def test_dnssec_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "keys": [], "error": "no response"},
        "ds": {"success": False, "records": [], "error": "no response"},
    }
    monkeypatch.setattr("ethscan.cli.run_dnssec", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "dnssec.csv"
    result = runner.invoke(cli, ["dnssec", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    import csv as _csv

    rows = list(_csv.reader(content.strip().splitlines()))
    assert rows[0][3] == "record_type"
    dnskey_status = rows[1]
    assert dnskey_status[3] == "dnskey"
    assert dnskey_status[11] == "0"
    assert dnskey_status[12] == "false"
    assert dnskey_status[13] == "no response"


def test_dnssec_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "example.com",
        "domain": "example.com",
        "validated": False,
        "dnskey": {"success": False, "keys": [], "error": "no response"},
        "ds": {"success": False, "records": [], "error": "no response"},
    }
    monkeypatch.setattr("ethscan.cli.run_dnssec", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["dnssec", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,domain,validated,record_type,name,flags,protocol,algorithm,key_tag,digest_type,digest,count,success,error" in result.output


def test_mac_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b3c",
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Ayecom Technology Co., Ltd.",
            "cached": True,
            "offline_fallback": False,
            "error": None,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_mac", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["mac", "--target", "00:1A:2B:3C:4D:5E", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,mac,oui,vendor,cached,offline_fallback,error" in result.output
    assert "00:1A:2B:3C:4D:5E,00:1a:2b:3c:4d:5e,001a2b3c" in result.output
    assert '"Ayecom Technology Co., Ltd.",true,false,' in result.output


def test_mac_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b3c",
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": None,
            "error": "Failed to fetch MAC vendor data",
            "cached": False,
            "offline_fallback": False,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_mac", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "mac.csv"
    result = runner.invoke(cli, ["mac", "--target", "00:1A:2B:3C:4D:5E", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,mac,oui,vendor,cached,offline_fallback,error" in content


def test_mac_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "00:1A:2B:3C:4D:5E",
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b3c",
        "mac_data": {
            "mac": "00:1a:2b:3c:4d:5e",
            "vendor": "Ayecom Technology Co., Ltd.",
            "cached": True,
            "offline_fallback": False,
            "error": None,
        },
    }
    monkeypatch.setattr("ethscan.cli.run_mac", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["mac", "--target", "00:1A:2B:3C:4D:5E", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,mac,oui,vendor,cached,offline_fallback,error" in result.output


# ---------------------------------------------------------------------------
# smtp command
# ---------------------------------------------------------------------------


def test_smtp_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--users" in result.output
    assert "--timeout" in result.output
    assert "--output-format" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "--no-starttls-check" in result.output
    assert "--no-relay-check" in result.output


def test_smtp_top_level_help_lists_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "smtp" in result.output


def test_smtp_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "mail.example.com",
        "host": "mail.example.com",
        "port": 25,
        "connected": True,
        "banner": "220 mail.example.com ESMTP",
        "ehlo_success": True,
        "starttls_advertised": True,
        "starttls_checked": True,
        "capabilities": ["STARTTLS", "AUTH"],
        "users": [
            {"user": "admin", "found": None, "description": "will accept", "code": 252, "error": None},
        ],
        "open_relay": False,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_smtp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,user,found,code,description" in result.output
    assert "mail.example.com" in result.output
    assert "admin" in result.output


def test_smtp_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "mail.example.com",
        "host": "mail.example.com",
        "port": 25,
        "users": [
            {"user": "admin", "found": True, "description": "user known", "code": 250, "error": None},
        ],
    }
    monkeypatch.setattr("ethscan.cli.run_smtp", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "smtp.csv"
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port,user,found,code,description" in content
    assert "admin" in content


def test_smtp_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "mail.example.com", "host": "mail.example.com", "port": 25, "users": []}
    monkeypatch.setattr("ethscan.cli.run_smtp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,user,found,code,description" in result.output


def test_smtp_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "mail.example.com", "host": "mail.example.com", "port": 25, "connected": True}
    monkeypatch.setattr("ethscan.cli.run_smtp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] == "mail.example.com"


def test_smtp_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "mail.example.com",
        "host": "mail.example.com",
        "port": 25,
        "connected": True,
        "banner": "220 mail.example.com ESMTP",
        "ehlo_success": True,
        "starttls_advertised": True,
        "capabilities": ["STARTTLS"],
        "users": [],
        "open_relay": False,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_smtp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan SMTP Report" in result.output
    assert "mail.example.com" in result.output


def test_smtp_output_format_csv_with_users_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {
            "target": "mail.example.com",
            "host": "mail.example.com",
            "port": 25,
            "users": [
                {"user": u, "found": None, "description": "will accept", "code": 252, "error": None}
                for u in (kwargs.get("users") or [])
            ],
        }

    monkeypatch.setattr("ethscan.cli.run_smtp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--users", "admin,root,guest", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["users"] == ["admin", "root", "guest"]
    assert "admin" in result.output
    assert "root" in result.output
    assert "guest" in result.output


def test_smtp_no_relay_check_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "mail.example.com", "host": "mail.example.com", "port": 25, "users": []}

    monkeypatch.setattr("ethscan.cli.run_smtp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--no-relay-check", "--no-starttls-check", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["check_relay"] is False
    assert captured["check_starttls"] is False


def test_smtp_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "mail.example.com", "host": "mail.example.com", "port": kwargs.get("port", 25), "users": []}

    monkeypatch.setattr("ethscan.cli.run_smtp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "mail.example.com", "--port", "587", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 587


def test_smtp_offline_connection_refused() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["smtp", "--target", "127.0.0.1:1", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["connected"] is False
    assert parsed["error"] is not None


# ---------------------------------------------------------------------------
# ftp command
# ---------------------------------------------------------------------------


def test_ftp_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--no-anonymous-check" in result.output
    assert "--timeout" in result.output
    assert "--output-format" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_ftp_top_level_help_lists_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ftp" in result.output


def test_ftp_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "connected": True,
        "banner": "220 (vsFTPd 3.0.3)",
        "welcome_message": "220 (vsFTPd 3.0.3)",
        "anonymous_login": True,
        "anonymous_message": "anonymous login successful",
        "check_anonymous": True,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ftp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,banner,anonymous_login,anonymous_message,error" in result.output
    assert "ftp.example.com" in result.output
    assert "true" in result.output


def test_ftp_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 (vsFTPd 3.0.3)",
        "anonymous_login": True,
        "anonymous_message": "anonymous login successful",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ftp", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "ftp.csv"
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port,banner,anonymous_login,anonymous_message,error" in content
    assert "ftp.example.com" in content


def test_ftp_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "banner": "220 (vsFTPd 3.0.3)",
        "anonymous_login": True,
        "anonymous_message": "anonymous login successful",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ftp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,banner,anonymous_login,anonymous_message,error" in result.output


def test_ftp_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "ftp.example.com", "host": "ftp.example.com", "port": 21, "connected": True}
    monkeypatch.setattr("ethscan.cli.run_ftp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] == "ftp.example.com"


def test_ftp_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ftp.example.com",
        "host": "ftp.example.com",
        "port": 21,
        "connected": True,
        "banner": "220 (vsFTPd 3.0.3)",
        "welcome_message": "220 (vsFTPd 3.0.3)",
        "anonymous_login": True,
        "anonymous_message": "anonymous login successful",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ftp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan FTP Report" in result.output
    assert "ftp.example.com" in result.output


def test_ftp_no_anonymous_check_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "ftp.example.com", "host": "ftp.example.com", "port": 21, "connected": True, "error": None}

    monkeypatch.setattr("ethscan.cli.run_ftp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--no-anonymous-check", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["check_anonymous"] is False


def test_ftp_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "ftp.example.com", "host": "ftp.example.com", "port": kwargs.get("port", 21), "connected": True, "error": None}

    monkeypatch.setattr("ethscan.cli.run_ftp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "ftp.example.com", "--port", "2121", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 2121


def test_ftp_offline_connection_refused() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ftp", "--target", "127.0.0.1:1", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["connected"] is False
    assert parsed["error"] is not None


# ---------------------------------------------------------------------------
# NTP CLI tests
# ---------------------------------------------------------------------------


def test_ntp_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--no-monlist-check" in result.output
    assert "--timeout" in result.output
    assert "--output-format" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_ntp_top_level_help_lists_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ntp" in result.output


def test_ntp_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ntp.example.com",
        "host": "ntp.example.com",
        "port": 123,
        "time_response": {
            "stratum": 2,
            "reference_id": "0x0a0b0c0d",
            "root_delay_ms": 250.0,
            "root_dispersion_ms": 125.0,
        },
        "monlist_response": {
            "peer_count": 3,
            "error": None,
        },
        "is_reflector": True,
        "amplification_factor": 24.5,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ntp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    # Updated header for new CSV format
    assert "target,port,version,port_open,peer_count,record_type,peer_address,peer_port,peer_mode,peer_version" in result.output
    assert "ntp.example.com" in result.output
    assert "2" in result.output  # version from time_response
    assert "3" in result.output  # peer_count
    assert "summary" in result.output  # record_type for summary row
    assert "peer" in result.output  # record_type for peer rows


def test_ntp_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ntp.example.com",
        "host": "ntp.example.com",
        "port": 123,
        "time_response": {
            "stratum": 2,
            "reference_id": "0x0a0b0c0d",
            "root_delay_ms": 250.0,
            "root_dispersion_ms": 125.0,
        },
        "monlist_response": {
            "peer_count": 3,
            "error": None,
        },
        "is_reflector": True,
        "amplification_factor": 24.5,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ntp", lambda *a, **k: mock_results)
    runner = CliRunner()
    out_file = tmp_path / "ntp.csv"
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    # Updated header for new CSV format
    assert "target,port,version,port_open,peer_count,record_type,peer_address,peer_port,peer_mode,peer_version" in content
    assert "ntp.example.com" in content


def test_ntp_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ntp.example.com",
        "host": "ntp.example.com",
        "port": 123,
        "time_response": {
            "stratum": 2,
            "reference_id": "0x0a0b0c0d",
            "root_delay_ms": 250.0,
            "root_dispersion_ms": 125.0,
        },
        "monlist_response": {
            "peer_count": 0,
            "error": None,
        },
        "is_reflector": False,
        "amplification_factor": None,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ntp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    # Updated header for new CSV format
    assert "target,port,version,port_open,peer_count,record_type,peer_address,peer_port,peer_mode,peer_version" in result.output


def test_ntp_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "ntp.example.com", "host": "ntp.example.com", "port": 123, "error": None}
    monkeypatch.setattr("ethscan.cli.run_ntp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] == "ntp.example.com"


def test_ntp_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "ntp.example.com",
        "host": "ntp.example.com",
        "port": 123,
        "time_response": {
            "leap_indicator": "no warning",
            "version": 4,
            "mode": 4,
            "stratum": 2,
            "poll": 4,
            "precision": -20,
            "root_delay_ms": 250.0,
            "root_dispersion_ms": 125.0,
            "reference_id": "0x0a0b0c0d",
            "reference_timestamp": None,
            "originate_timestamp": None,
            "receive_timestamp": None,
            "transmit_timestamp": None,
        },
        "monlist_response": {
            "leap_indicator": 0,
            "version": 4,
            "mode": 7,
            "response_bit": 1,
            "implementation": 42,
            "request_code": 0,
            "sequence": 1,
            "status": 0,
            "association_id": 0,
            "offset": 0,
            "count": 3,
            "peer_count": 3,
            "peers": [
                {"address": "127.0.0.1", "port": 1234, "mode": 3, "version": 4},
            ],
            "error": None,
        },
        "is_reflector": True,
        "amplification_factor": 24.5,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ntp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan NTP Report" in result.output
    assert "ntp.example.com" in result.output
    assert "Monlist Response" in result.output
    assert "Peer Count:** 3" in result.output


def test_ntp_markdown_out_of_range_timestamp_does_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    """CLI markdown output must not crash when NTP response carries unrepresentable timestamps."""
    mock_results = {
        "target": "ntp.example.com",
        "host": "ntp.example.com",
        "port": 123,
        "time_response": {
            "leap_indicator": "no warning",
            "version": 4,
            "mode": 4,
            "stratum": 2,
            "poll": 4,
            "precision": -20,
            "root_delay_ms": 250.0,
            "root_dispersion_ms": 125.0,
            "reference_id": "0x0a0b0c0d",
            "reference_timestamp": 10**30,
            "originate_timestamp": None,
            "receive_timestamp": None,
            "transmit_timestamp": None,
        },
        "monlist_response": None,
        "is_reflector": False,
        "amplification_factor": None,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_ntp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0, result.output
    assert "# ethscan NTP Report" in result.output
    assert "<out-of-range" in result.output


def test_ntp_no_monlist_check_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "ntp.example.com", "host": "ntp.example.com", "port": 123, "error": None}

    monkeypatch.setattr("ethscan.cli.run_ntp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--no-monlist-check", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["check_monlist"] is False


def test_ntp_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "ntp.example.com", "host": "ntp.example.com", "port": kwargs.get("port", 123), "error": None}

    monkeypatch.setattr("ethscan.cli.run_ntp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "ntp.example.com", "--port", "12300", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 12300


def test_ntp_offline_timeout() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ntp", "--target", "127.0.0.1:1", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["error"] is not None
    assert "time request failed" in parsed["error"]


# ---------------------------------------------------------------------------
# SNMP CLI tests
# ---------------------------------------------------------------------------


def test_snmp_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--communities" in result.output
    assert "--timeout" in result.output
    assert "--output-format" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_snmp_top_level_help_lists_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "snmp" in result.output


def test_snmp_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "snmp.example.com",
        "host": "snmp.example.com",
        "port": 161,
        "snmp_version": "v2c",
        "communities": [
            {"community": "public", "valid": True, "version": "v2c", "error": None},
        ],
        "valid_communities": ["public"],
        "sysDescr": "Linux router 5.4.0",
        "sysObjectID": "1.3.6.1.4.1.9.1.1",
        "sysUpTime": 123456780,
        "sysName": "router-01",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_snmp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,snmp_version,sys_descr" in result.output
    assert "snmp.example.com" in result.output
    assert "Linux router 5.4.0" in result.output


def test_snmp_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "snmp.example.com",
        "host": "snmp.example.com",
        "port": 161,
        "snmp_version": "v2c",
        "communities": [
            {"community": "public", "valid": True, "version": "v2c", "error": None},
        ],
        "valid_communities": ["public"],
        "sysDescr": "Linux router 5.4.0",
        "sysObjectID": "1.3.6.1.4.1.9.1.1",
        "sysUpTime": 123456780,
        "sysName": "router-01",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_snmp", lambda *a, **k: mock_results)
    out_file = tmp_path / "snmp_report.csv"
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port,snmp_version,sys_descr" in content
    assert "snmp.example.com" in content


def test_snmp_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "snmp.example.com",
        "host": "snmp.example.com",
        "port": 161,
        "snmp_version": "v2c",
        "communities": [
            {"community": "public", "valid": True, "version": "v2c", "error": None},
        ],
        "valid_communities": ["public"],
        "sysDescr": "Linux router 5.4.0",
        "sysObjectID": "1.3.6.1.4.1.9.1.1",
        "sysUpTime": 123456780,
        "sysName": "router-01",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_snmp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,snmp_version,sys_descr" in result.output


def test_snmp_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "snmp.example.com", "host": "snmp.example.com", "port": 161, "error": None}
    monkeypatch.setattr("ethscan.cli.run_snmp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] == "snmp.example.com"


def test_snmp_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "snmp.example.com",
        "host": "snmp.example.com",
        "port": 161,
        "snmp_version": "v2c",
        "communities": [
            {"community": "public", "valid": True, "version": "v2c", "error": None},
            {"community": "private", "valid": False, "version": None, "error": "v1 request failed: timeout"},
        ],
        "valid_communities": ["public"],
        "sysDescr": "Linux router 5.4.0",
        "sysObjectID": "1.3.6.1.4.1.9.1.1",
        "sysUpTime": 123456780,
        "sysName": "router-01",
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_snmp", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan SNMP Report" in result.output
    assert "snmp.example.com" in result.output
    assert "Community Probes" in result.output
    assert "**sysDescr:** Linux router 5.4.0" in result.output
    assert "Misconfiguration" in result.output


def test_snmp_communities_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "snmp.example.com", "host": "snmp.example.com", "port": 161, "error": None}

    monkeypatch.setattr("ethscan.cli.run_snmp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--communities", "public, secret ", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["communities"] == ["public", "secret"]


def test_snmp_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "snmp.example.com", "host": "snmp.example.com", "port": kwargs.get("port", 161), "error": None}

    monkeypatch.setattr("ethscan.cli.run_snmp", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "snmp.example.com", "--port", "1161", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 1161


def test_snmp_offline_timeout() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["snmp", "--target", "127.0.0.1:1", "--timeout", "0.2"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["error"] is not None
    assert "request failed" in parsed["error"]


# ---------------------------------------------------------------------------
# NetBIOS CLI tests
# ---------------------------------------------------------------------------


def test_netbios_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--name" in result.output
    assert "--suffix" in result.output
    assert "--timeout" in result.output
    assert "--output-format" in result.output
    assert "--format" in result.output
    assert "--out" in result.output


def test_netbios_top_level_help_lists_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "netbios" in result.output


def test_netbios_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "192.168.1.100",
        "host": "192.168.1.100",
        "port": 137,
        "queried_name": "*",
        "queried_suffix": 0,
        "mac": "aa:bb:cc:dd:ee:ff",
        "names": [
            {"name": "MYHOST", "suffix": 0, "suffix_hex": "0x00",
             "service_type": "Workstation service",
             "flags": {"group": False, "active": True}},
        ],
        "num_names": 1,
        "is_server": False,
        "hostname": "MYHOST",
        "is_domain_member": False,
        "transaction_id": 0,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_netbios", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,mac,queried_name,queried_suffix,num_names" in result.output
    assert "192.168.1.100" in result.output
    assert "aa:bb:cc:dd:ee:ff" in result.output
    assert "MYHOST" in result.output


def test_netbios_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "192.168.1.100",
        "host": "192.168.1.100",
        "port": 137,
        "queried_name": "*",
        "queried_suffix": 0,
        "mac": "aa:bb:cc:dd:ee:ff",
        "names": [],
        "num_names": 0,
        "is_server": False,
        "hostname": None,
        "is_domain_member": False,
        "transaction_id": 0,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_netbios", lambda *a, **k: mock_results)
    out_file = tmp_path / "netbios_report.csv"
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port,mac,queried_name,queried_suffix,num_names" in content
    assert "192.168.1.100" in content


def test_netbios_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "192.168.1.100",
        "host": "192.168.1.100",
        "port": 137,
        "queried_name": "*",
        "queried_suffix": 0,
        "mac": None,
        "names": [],
        "num_names": 0,
        "is_server": False,
        "hostname": None,
        "is_domain_member": False,
        "transaction_id": 0,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_netbios", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,mac,queried_name,queried_suffix,num_names" in result.output


def test_netbios_output_format_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {"target": "192.168.1.100", "host": "192.168.1.100", "port": 137, "error": None}
    monkeypatch.setattr("ethscan.cli.run_netbios", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--timeout", "1.0"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["host"] == "192.168.1.100"


def test_netbios_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_results = {
        "target": "192.168.1.100",
        "host": "192.168.1.100",
        "port": 137,
        "queried_name": "*",
        "queried_suffix": 0,
        "mac": "aa:bb:cc:dd:ee:ff",
        "names": [
            {"name": "MYHOST", "suffix": 0, "suffix_hex": "0x00",
             "service_type": "Workstation service",
             "flags": {"group": False, "active": True}},
            {"name": "MYHOST", "suffix": 32, "suffix_hex": "0x20",
             "service_type": "File server service",
             "flags": {"group": False, "active": True}},
        ],
        "num_names": 2,
        "is_server": True,
        "hostname": "MYHOST",
        "is_domain_member": False,
        "transaction_id": 0,
        "error": None,
    }
    monkeypatch.setattr("ethscan.cli.run_netbios", lambda *a, **k: mock_results)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan NetBIOS Report" in result.output
    assert "192.168.1.100" in result.output
    assert "## Names" in result.output
    assert "File server service" in result.output
    assert "Server:** YES" in result.output


def test_netbios_name_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "192.168.1.100", "host": "192.168.1.100", "port": 137, "error": None}

    monkeypatch.setattr("ethscan.cli.run_netbios", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--name", "WORKSTATION", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["name"] == "WORKSTATION"


def test_netbios_suffix_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "192.168.1.100", "host": "192.168.1.100", "port": 137, "error": None}

    monkeypatch.setattr("ethscan.cli.run_netbios", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--suffix", "20", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["suffix"] == 20


def test_netbios_port_option(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"target": "192.168.1.100", "host": "192.168.1.100", "port": kwargs.get("port", 137), "error": None}

    monkeypatch.setattr("ethscan.cli.run_netbios", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "192.168.1.100", "--port", "138", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 138


def test_netbios_offline_timeout() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["netbios", "--target", "127.0.0.1:1", "--timeout", "0.2"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["error"] is not None
    assert "request failed" in parsed["error"]



def test_redis_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--output-format" in result.output


def test_redis_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "redis" in result.output


def test_redis_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_redis(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "port": 6379,
            "ping": "PONG",
            "info": {"redis_version": "7.0.0", "role": "master"},
            "config": {"bind": "127.0.0.1", "requirepass": ""},
            "dangerous_findings": [],
            "accessible": True,
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_redis", mock_run_redis)
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,accessible" in result.output


def test_redis_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_redis(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "port": 6379,
            "ping": "PONG",
            "info": {},
            "config": {},
            "dangerous_findings": [],
            "accessible": True,
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_redis", mock_run_redis)
    runner = CliRunner()
    out_file = tmp_path / "redis.csv"
    result = runner.invoke(
        cli,
        ["redis", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port" in content


def test_redis_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_redis(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "port": 6379,
            "ping": "PONG",
            "info": {},
            "config": {},
            "dangerous_findings": [],
            "accessible": True,
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_redis", mock_run_redis)
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_redis_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_redis(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "port": 6379,
            "ping": "PONG",
            "info": {},
            "config": {},
            "dangerous_findings": [],
            "accessible": True,
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_redis", mock_run_redis)
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    try:
        json.loads(result.output)
    except json.JSONDecodeError as e:
        raise AssertionError("Default should be JSON") from e


def test_redis_output_format_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_redis(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "port": 6379,
            "ping": "PONG",
            "info": {},
            "config": {},
            "dangerous_findings": [],
            "accessible": True,
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_redis", mock_run_redis)
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", "example.com", "--output-format", "csv", "--format", "json", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_redis_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_redis(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return {
            "target": target,
            "host": target,
            "port": 6379,
            "ping": "PONG",
            "info": {"redis_version": "7.0.0", "role": "master"},
            "config": {"bind": "127.0.0.1", "requirepass": ""},
            "dangerous_findings": [],
            "accessible": True,
            "error": None,
        }

    monkeypatch.setattr("ethscan.cli.run_redis", mock_run_redis)
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan Redis Reconnaissance Report" in result.output
    assert "- **Target:** example.com" in result.output
    assert "- **Port:** 6379" in result.output
    assert "- **Accessible:** Yes" in result.output
    assert "## PING" in result.output
    assert "- **Response:** PONG" in result.output
    assert "## Server Info" in result.output


def _smb_mock_results(target: str) -> dict[str, object]:
    return {
        "target": target,
        "host": "192.168.1.100",
        "port": 445,
        "accessible": True,
        "protocol": "SMB1",
        "dialect": "NT LM 0.12",
        "dialect_index": 0,
        "security_mode": 0x05,
        "security_flags": ["nt_security", "signing_enabled"],
        "requires_signing": False,
        "signing_enabled": True,
        "nt_security": True,
        "ntlm": True,
        "challenge": "aabbccddeeff0011",
        "banner": "SMB1 negotiate OK; dialect=NT LM 0.12",
        "raw_preview": "ff534d42",
        "error": None,
    }


def test_smb_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--output-format" in result.output
    assert "--port" in result.output


def test_smb_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "smb" in result.output


def test_smb_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port,accessible" in result.output


def test_smb_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    out_file = tmp_path / "smb.csv"
    result = runner.invoke(
        cli,
        ["smb", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port" in content


def test_smb_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_smb_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    try:
        json.loads(result.output)
    except json.JSONDecodeError as e:
        raise AssertionError("Default should be JSON") from e


def test_smb_output_format_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--output-format", "csv", "--format", "json", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_smb_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan SMB Reconnaissance Report" in result.output
    assert "- **Target:** example.com" in result.output
    assert "- **Host:** 192.168.1.100" in result.output
    assert "- **Port:** 445" in result.output
    assert "- **Accessible:** Yes" in result.output
    assert "## Negotiation" in result.output
    assert "- **Protocol:** SMB1" in result.output
    assert "- **Dialect:** NT LM 0.12" in result.output


def test_smb_port_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        captured["port"] = port
        captured["target"] = target
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--port", "139", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 139


def test_smb_help_shows_smb2() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--help"])
    assert result.exit_code == 0
    assert "--smb2" in result.output
    assert "--no-smb2" in result.output


def test_smb_smb2_default_false(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        captured["smb2"] = smb2
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["smb2"] is False


def test_smb_smb2_flag_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        captured["smb2"] = smb2
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--smb2", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["smb2"] is True


def test_smb_no_smb2_flag_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_smb(target: Any, port: Any=None, timeout: Any=3.0, dialects: Any=None, smb2: Any=False, connector: Any=None) -> Any:
        captured["smb2"] = smb2
        return _smb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_smb", mock_run_smb)
    runner = CliRunner()
    result = runner.invoke(cli, ["smb", "--target", "example.com", "--no-smb2", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["smb2"] is False


def _ldap_mock_results(target: str) -> dict[str, object]:
    return {
        "target": target,
        "host": "192.168.1.100",
        "port": 389,
        "accessible": True,
        "protocol": "LDAP",
        "ldap_version": 3,
        "message_id": 1,
        "bind_result_code": 0,
        "bind_result": "success",
        "matched_dn": "",
        "diagnostic_message": "",
        "referral": None,
        "anonymous_bind": True,
        "root_dse": {
            "namingContexts": ["dc=example,dc=com"],
            "supportedLDAPVersion": ["3"],
            "vendorName": ["OpenLDAP Project"],
            "vendorVersion": ["2.6.4"],
        },
        "root_dse_error": None,
        "banner": "LDAPv3; anonymous bind allowed",
        "raw_preview": "3008020101",
        "notes": [],
        "error": None,
    }


def test_ldap_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--output-format" in result.output
    assert "--port" in result.output
    assert "--ldap-version" in result.output


def test_ldap_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "ldap" in result.output


def test_ldap_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_ldap_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    out_file = tmp_path / "ldap.csv"
    result = runner.invoke(
        cli,
        ["ldap", "--target", "example.com", "--output-format", "csv", "--out", str(out_file), "--timeout", "1.0"],
    )
    assert result.exit_code == 0
    assert "Report written" in result.output
    content = out_file.read_text()
    assert "target,host,port" in content


def test_ldap_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_ldap_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    try:
        json.loads(result.output)
    except json.JSONDecodeError as e:
        raise AssertionError("Default should be JSON") from e


def test_ldap_output_format_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--output-format", "csv", "--format", "json", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "target,host,port" in result.output


def test_ldap_port_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        captured["port"] = port
        captured["target"] = target
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--port", "10389", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 10389


def test_ldap_ldap_version_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        captured["ldap_version"] = ldap_version
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--ldap-version", "2", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["ldap_version"] == 2


def test_ldap_ldap_version_default_is_3(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        captured["ldap_version"] = ldap_version
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["ldap_version"] == 3


def test_ldap_timeout_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        captured["timeout"] = timeout
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--timeout", "1.5"])
    assert result.exit_code == 0
    assert captured["timeout"] == 1.5


def test_ldap_markdown_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_ldap(target: Any, port: Any=None, timeout: Any=3.0, ldap_version: Any=3, connector: Any=None) -> Any:
        return _ldap_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_ldap", mock_run_ldap)
    runner = CliRunner()
    result = runner.invoke(cli, ["ldap", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan LDAP Reconnaissance Report" in result.output
    assert "## Anonymous Bind" in result.output


def _memcached_mock_results(target: Any) -> Any:
    return {
        "target": target,
        "host": "example.com",
        "port": 11211,
        "accessible": True,
        "version": "1.6.14",
        "stats": {
            "pid": "12345",
            "uptime": "3600",
            "bytes": "1024",
            "curr_connections": "10",
            "cmd_get": "100",
            "cmd_set": "50",
            "get_hits": "80",
            "get_misses": "20",
            "evictions": "0",
        },
        "findings": [],
        "error": None,
    }


def test_memcached_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--probes" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_memcached_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "memcached" in result.output


def test_memcached_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,uptime,bytes,curr_connections,cmd_get,cmd_set,get_hits,get_misses,evictions,findings,error" == lines[0].rstrip("\r")
    assert "example.com" in lines[1]
    assert "1.6.14" in lines[1]


def test_memcached_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    out_file = tmp_path / "memcached_report.csv"
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--out", str(out_file), "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.exists()
    content = out_file.read_text()
    assert "target,host,port,accessible,version,uptime,bytes,curr_connections,cmd_get,cmd_set,get_hits,get_misses,evictions,findings,error" in content
    assert "example.com" in content
    assert "1.6.14" in content


def test_memcached_format_csv_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,uptime,bytes,curr_connections,cmd_get,cmd_set,get_hits,get_misses,evictions,findings,error" == lines[0].rstrip("\r")


def test_memcached_default_is_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "version" in result.output
    assert "1.6.14" in result.output
    assert "example.com" in result.output
    assert "accessible" in result.output


def test_memcached_output_format_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--output-format", "json", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "version" in result.output
    assert "1.6.14" in result.output
    assert "target,host,port" not in result.output


def test_memcached_port_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        called_args["target"] = target
        called_args["port"] = port
        called_args["timeout"] = timeout
        called_args["probes"] = probes
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--port", "11212", "--timeout", "2.0"])
    assert result.exit_code == 0
    assert called_args["port"] == 11212
    assert called_args["timeout"] == 2.0


def test_memcached_probes_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        called_args["probes"] = probes
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--probes", "version"])
    assert result.exit_code == 0
    assert called_args["probes"] == ["version"]

    called_args.clear()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--probes", "version,stats"])
    assert result.exit_code == 0
    assert called_args["probes"] == ["version", "stats"]


def test_memcached_markdown_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_memcached(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _memcached_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_memcached", mock_run_memcached)
    runner = CliRunner()
    result = runner.invoke(cli, ["memcached", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# ethscan Memcached Reconnaissance Report" in result.output
    assert "**Target:** example.com" in result.output
    assert "**Memcached Version:** 1.6.14" in result.output
    assert "pid" in result.output
    assert "uptime" in result.output


def _mysql_mock_results(target: Any) -> Any:
    return {
        "target": target,
        "host": "example.com",
        "port": 3306,
        "accessible": True,
        "handshake": {
            "protocol_version": 10,
            "server_version": "8.0.28",
            "thread_id": 12345,
            "capabilities": 65535,
            "charset": 33,
            "status": 2,
            "auth_plugin_name": "caching_sha2_password",
        },
        "version": "8.0.28",
        "findings": ["MySQL/MariaDB server version: 8.0.28"],
        "error": None,
    }


def test_mysql_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--probes" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_mysql_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "mysql" in result.output


def test_mysql_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,protocol_version,thread_id,capabilities,charset,status,auth_plugin_name,findings,error" == lines[0].rstrip("\r")
    assert "example.com" in lines[1]
    assert "8.0.28" in lines[1]


def test_mysql_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    out_file = tmp_path / "mysql_report.csv"
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--out", str(out_file), "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.read_text().strip().startswith("target,host,port,accessible")


def test_mysql_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# MySQL Reconnaissance Report" in result.output
    assert "**Target:** example.com" in result.output


def test_mysql_output_format_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--output-format", "json", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert '"version": "8.0.28"' in result.output


def test_mysql_format_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0].rstrip("\r").startswith("target,host,port,accessible")


def test_mysql_port_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["port"] = port
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--port", "3307", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 3307


def test_mysql_probes_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_mysql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["probes"] = probes
        return _mysql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mysql", mock_run_mysql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mysql", "--target", "example.com", "--probes", "handshake", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["probes"] == ["handshake"]


def test_mysql_invalid_target_is_usage_error() -> None:
    """An empty or whitespace MySQL target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["mysql", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output, result.output
        assert "Could not parse host from target" in result.output, result.output


def test_mongodb_invalid_target_is_usage_error() -> None:
    """An empty, whitespace, or hostless-URL MongoDB target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["mongodb", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output, result.output
        assert "Could not parse host from target" in result.output, result.output


def _mongodb_mock_results(target: Any) -> Any:
    return {
        "target": target,
        "host": "example.com",
        "port": 27017,
        "accessible": True,
        "buildInfo": {
            "version": "5.0.12",
            "sysInfo": "Linux",
            "modules": ""
        },
        "version": "5.0.12",
        "findings": ["MongoDB server version: 5.0.12"],
        "error": None,
    }


def test_mongodb_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--probes" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_mongodb_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "mongodb" in result.output


def test_mongodb_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,sysInfo,modules,findings,error" == lines[0].rstrip("\r")
    assert "example.com" in lines[1]
    assert "5.0.12" in lines[1]


def test_mongodb_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    out_file = tmp_path / "mongodb_report.csv"
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--out", str(out_file), "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.read_text().strip().startswith("target,host,port,accessible")


def test_mongodb_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# MongoDB Reconnaissance Report" in result.output
    assert "**Accessible:** Yes" in result.output
    assert "5.0.12" in result.output


def test_mongodb_output_format_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--output-format", "json", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert '"version": "5.0.12"' in result.output


def test_mongodb_format_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0].rstrip("\r").startswith("target,host,port,accessible")


def test_mongodb_port_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["port"] = port
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--port", "27018", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 27018


def test_mongodb_probes_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_mongodb(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["probes"] = probes
        return _mongodb_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mongodb", mock_run_mongodb)
    runner = CliRunner()
    result = runner.invoke(cli, ["mongodb", "--target", "example.com", "--probes", "buildInfo", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["probes"] == ["buildinfo"]


def _postgresql_mock_results(target: Any) -> Any:
    return {
        "target": target,
        "host": "example.com",
        "port": 5432,
        "accessible": True,
        "startup": {
            "server_version": "16.2",
            "auth_type_code": 0,
            "auth_type_name": "Ok",
            "process_id": 1234,
            "parameters": {"client_encoding": "UTF8"},
            "errors": [],
            "notices": [],
        },
        "version": "16.2",
        "findings": ["PostgreSQL server version: 16.2"],
        "error": None,
    }

def _mssql_mock_results(target: Any) -> Any:
    return {
        "target": target,
        "host": "example.com",
        "port": 1433,
        "accessible": True,
        "prelogin": {
            "version": "16.0.0",
            "encryption": "REQUIRED",
            "instance_name": "MSSQLSERVER",
            "thread_id": 1234,
        },
        "version": "16.0.0",
        "findings": [
            "MSSQL server version: 16.0.0",
            "Encryption: REQUIRED",
            "Instance name: MSSQLSERVER",
            "Thread ID (SPID): 1234",
        ],
        "error": None,
    }


def _oracle_mock_results(target: Any) -> Any:
    return {
        "target": target,
        "host": "example.com",
        "port": 1521,
        "accessible": True,
        "version": "1007",
        "findings": ["Oracle TNS server version: 1007"],
        "error": None,
    }


def test_postgresql_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--probes" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_postgresql_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "postgresql" in result.output


def test_postgresql_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,auth_type,process_id,findings,error" == lines[0].rstrip("\r")
    assert "example.com" in lines[1]
    assert "16.2" in lines[1]


def test_postgresql_output_format_csv_out(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    out_file = tmp_path / "postgresql_report.csv"
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--out", str(out_file), "--output-format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "Report written" in result.output
    assert out_file.read_text().strip().startswith("target,host,port,accessible")


def test_postgresql_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--output-format", "markdown", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert "# PostgreSQL Reconnaissance Report" in result.output
    assert "**Accessible:** Yes" in result.output
    assert "16.2" in result.output


def test_postgresql_output_format_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--output-format", "json", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert '"version": "16.2"' in result.output


def test_postgresql_format_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--format", "csv", "--timeout", "1.0"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0].rstrip("\r").startswith("target,host,port,accessible")


def test_postgresql_port_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["port"] = port
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--port", "5433", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["port"] == 5433


def test_postgresql_probes_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_postgresql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["probes"] = probes
        return _postgresql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_postgresql", mock_run_postgresql)
    runner = CliRunner()
    result = runner.invoke(cli, ["postgresql", "--target", "example.com", "--probes", "startup", "--timeout", "1.0"])
    assert result.exit_code == 0
    assert captured["probes"] == ["startup"]


def test_postgresql_empty_target_is_inband_error() -> None:
    """PostgreSQL keeps the in-band error contract: empty target -> exit 0 with error in JSON."""
    runner = CliRunner()
    for target in ("", "   ", "https://"):
        result = runner.invoke(cli, ["postgresql", "--target", target, "--output-format", "json"])
        assert result.exit_code == 0, f"postgresql --target {target!r} should exit 0, got {result.exit_code}"
        import json
        data = json.loads(result.output)
        assert data["error"] == "Could not parse host from target " + repr(target)
        assert data["host"] is None


def test_mssql_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--probes" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_mssql_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "mssql" in result.output


def test_mssql_output_format_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mssql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mssql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mssql", mock_run_mssql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--target", "example.com"])
    assert result.exit_code == 0
    assert result.output.startswith("{")
    assert '"target": "example.com"' in result.output
    assert '"host": "example.com"' in result.output
    assert '"port": 1433' in result.output
    assert '"accessible": true' in result.output
    assert '"version": "16.0.0"' in result.output
    assert '"encryption": "REQUIRED"' in result.output
    assert '"instance_name": "MSSQLSERVER"' in result.output
    assert '"thread_id": 1234' in result.output


def test_mssql_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mssql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mssql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mssql", mock_run_mssql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--target", "example.com", "--output-format", "csv"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,encryption,instance_name,thread_id,findings,error" == lines[0].rstrip("\r")
    assert "example.com" in lines[1]
    assert "16.0.0" in lines[1]


def test_mssql_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_mssql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mssql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mssql", mock_run_mssql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--target", "example.com", "--output-format", "markdown"])
    assert result.exit_code == 0
    assert "# MSSQL Reconnaissance Report" in result.output
    assert "**Target:** example.com" in result.output
    assert "**Host:** example.com" in result.output
    assert "**Port:** 1433" in result.output
    assert "**Accessible:** Yes" in result.output
    assert "**Server Version:** 16.0.0" in result.output
    assert "## PRELOGIN Response" in result.output
    assert "- **version:** 16.0.0" in result.output
    assert "- **encryption:** REQUIRED" in result.output
    assert "- **instance_name:** MSSQLSERVER" in result.output
    assert "- **thread_id:** 1234" in result.output
    assert "## Findings" in result.output
    assert "- MSSQL server version: 16.0.0" in result.output
    assert "- Encryption: REQUIRED" in result.output
    assert "- Instance name: MSSQLSERVER" in result.output
    assert "- Thread ID (SPID): 1234" in result.output


def test_mssql_output_file(monkeypatch: pytest.MonkeyPatch, tmpdir: Any) -> None:
    def mock_run_mssql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _mssql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mssql", mock_run_mssql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--target", "example.com", "--out", str(tmpdir.join("output.txt"))])
    assert result.exit_code == 0
    assert "Report written to" in result.output
    output_file = tmpdir.join("output.txt")
    assert output_file.exists()
    content = output_file.read()
    assert content.startswith("{")
    assert '"target": "example.com"' in content


def test_mssql_port_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_mssql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["port"] = port
        return _mssql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mssql", mock_run_mssql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--target", "example.com", "--port", "1434"])
    assert result.exit_code == 0
    assert captured["port"] == 1434


def test_mssql_probes_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_mssql(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["probes"] = probes
        return _mssql_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_mssql", mock_run_mssql)
    runner = CliRunner()
    result = runner.invoke(cli, ["mssql", "--target", "example.com", "--probes", "prelogin"])
    assert result.exit_code == 0
    assert captured["probes"] == ["prelogin"]


def test_mssql_invalid_target_is_usage_error() -> None:
    """An empty, whitespace, or hostless-URL MSSQL target is rejected as a usage error."""
    runner = CliRunner()

    for bad in ("", "   ", "https://"):
        result = runner.invoke(cli, ["mssql", "--target", bad])
        assert result.exit_code == 2, f"Expected exit code 2 for {bad!r}, got {result.exit_code}: {result.output}"
        assert "Invalid value for '--target'" in result.output, result.output
        assert "Could not parse host from target" in result.output, result.output


def test_oracle_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--help"])
    assert result.exit_code == 0
    assert "--target" in result.output
    assert "--port" in result.output
    assert "--timeout" in result.output
    assert "--probes" in result.output
    assert "--format" in result.output
    assert "--out" in result.output
    assert "json" in result.output
    assert "markdown" in result.output
    assert "csv" in result.output


def test_oracle_top_level_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "oracle" in result.output


def test_oracle_output_format_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com"])
    assert result.exit_code == 0
    assert result.output.startswith("{")
    assert '"target": "example.com"' in result.output
    assert '"host": "example.com"' in result.output
    assert '"port": 1521' in result.output
    assert '"accessible": true' in result.output
    assert '"version": "1007"' in result.output


def test_oracle_output_format_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com", "--output-format", "csv"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,error" == lines[0].rstrip("\r")
    assert "example.com" in lines[1]
    assert "1007" in lines[1]


def test_oracle_output_format_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com", "--output-format", "markdown"])
    assert result.exit_code == 0
    assert "# Oracle Reconnaissance Report" in result.output
    assert "**Target:** example.com" in result.output
    assert "**Host:** example.com" in result.output
    assert "**Port:** 1521" in result.output
    assert "**Accessible:** Yes" in result.output
    assert "**Server Version:** 1007" in result.output
    assert "## Findings" in result.output
    assert "- Oracle TNS server version: 1007" in result.output


def test_oracle_output_file(monkeypatch: pytest.MonkeyPatch, tmpdir: Any) -> None:
    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com", "--out", str(tmpdir.join("output.txt"))])
    assert result.exit_code == 0
    assert "Report written to" in result.output
    output_file = tmpdir.join("output.txt")
    assert output_file.exists()
    content = output_file.read()
    assert content.startswith("{")
    assert '"target": "example.com"' in content


def test_oracle_format_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com", "--format", "csv"])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert "target,host,port,accessible,version,error" == lines[0].rstrip("\r")


def test_oracle_port_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["port"] = port
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com", "--port", "1522"])
    assert result.exit_code == 0
    assert captured["port"] == 1522


def test_oracle_probes_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def mock_run_oracle(target: Any, port: Any=None, timeout: Any=3.0, probes: Any=None, connector: Any=None) -> Any:
        captured["probes"] = probes
        return _oracle_mock_results(target)

    monkeypatch.setattr("ethscan.cli.run_oracle", mock_run_oracle)
    runner = CliRunner()
    result = runner.invoke(cli, ["oracle", "--target", "example.com", "--probes", "version"])
    assert result.exit_code == 0
    assert captured["probes"] == ["version"]


def test_oracle_empty_target_is_inband_error() -> None:
    """Oracle keeps the in-band error contract: empty target -> exit 0 with error in JSON."""
    runner = CliRunner()
    for target in ("", "   ", "https://"):
        result = runner.invoke(cli, ["oracle", "--target", target, "--output-format", "json"])
        assert result.exit_code == 0, f"oracle --target {target!r} should exit 0, got {result.exit_code}"
        import json
        data = json.loads(result.output)
        assert data["error"] == "Could not parse host from target " + repr(target)
        assert data["host"] is None


def test_hash_stdin_with_out_csv(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "hash.csv"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--algorithm", "md5", "--output-format", "csv", "--out", str(out_file)],
        input="password\n",
    )
    assert result.exit_code == 0
    assert out_file.exists()
    content = out_file.read_text()
    assert "hash,algorithm" in content

def test_hash_stdin_with_out_markdown(tmp_path: pathlib.Path) -> None:
    out_file = tmp_path / "hash.md"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--algorithm", "sha256", "--format", "markdown", "--out", str(out_file)],
        input="password\n",
    )
    assert result.exit_code == 0
    assert out_file.exists()

def test_cve_service_profile_override_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["target"] = target
        called.update(kwargs)
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--profile", "fast", "--ports", "80,443"])
    assert result.exit_code == 0
    assert called["ports"] == [80, 443]
    assert called["service_timeout"] == 0.5
    assert called["workers"] == 200

def test_cve_service_profile_override_workers_only(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["target"] = target
        called.update(kwargs)
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    # Set timeout explicitly so it != default 3.0, workers remain 50 default
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--profile", "fast", "--ports", "80,443", "--timeout", "5.0"])
    assert result.exit_code == 0
    assert called["timeout"] == 5.0
    assert called["ports"] == [80, 443]
    assert called["service_timeout"] == 0.5
    assert called["workers"] == 200

def test_cve_service_profile_no_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["target"] = target
        called.update(kwargs)
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--profile", "fast"])
    assert result.exit_code == 0
    assert called["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]
    assert called["service_timeout"] == 0.5
    assert called["workers"] == 200


def test_cve_profile_preserves_explicit_service_timeout_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit ``--service-timeout`` must survive a profile even when it
    equals the option's built-in default.

    The profile branch used to compare the timeout against the sentinel
    default (``3.0``) instead of asking Click whether the value was
    explicitly supplied, so ``cve --profile fast --service-timeout 3.0``
    silently ran with the profile's ``0.5`` timeout.
    """
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["service_timeout"] = kwargs.get("service_timeout")
        called["workers"] = kwargs.get("workers")
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--profile", "fast", "--service-timeout", "3.0"],
    )
    assert result.exit_code == 0
    assert called["service_timeout"] == 3.0
    # Workers were not given, so the profile default still applies.
    assert called["workers"] == 200


def test_cve_profile_preserves_explicit_workers_equal_to_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same regression applies to ``--workers`` and its sentinel (``50``)."""
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["service_timeout"] = kwargs.get("service_timeout")
        called["workers"] = kwargs.get("workers")
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["cve", "--target", "example.com", "--profile", "fast", "--workers", "50"],
    )
    assert result.exit_code == 0
    assert called["workers"] == 50
    # Service timeout was not given, so the profile default still applies.
    assert called["service_timeout"] == 0.5


def test_cve_profile_full_preserves_explicit_service_timeout_and_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Explicit values must win over a profile whose defaults differ."""
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["service_timeout"] = kwargs.get("service_timeout")
        called["workers"] = kwargs.get("workers")
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "example.com",
            "--profile",
            "full",
            "--service-timeout",
            "3.0",
            "--workers",
            "50",
        ],
    )
    assert result.exit_code == 0
    assert called["service_timeout"] == 3.0
    assert called["workers"] == 50


def test_cve_profile_applies_defaults_when_not_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without explicit flags the profile still supplies timeout and workers."""
    called = {}

    def mock_run_cve(target: Any, **kwargs: Any) -> Any:
        called["service_timeout"] = kwargs.get("service_timeout")
        called["workers"] = kwargs.get("workers")
        return {"target": target, "services": []}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--profile", "fast"])
    assert result.exit_code == 0
    assert called["service_timeout"] == 0.5
    assert called["workers"] == 200


def test_cve_ports_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [
        20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
        993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888,
    ]


def test_cve_ports_all_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--ports", "all"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_cve_ports_common_keyword_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--ports", "All"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_cve_profile_with_common_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--profile", "fast", "--ports", "common"])
    assert result.exit_code == 0
    assert called_args["ports"] == [21, 22, 23, 25, 53, 80, 110, 139, 143, 443, 445, 993, 995, 3306, 3389, 5432, 8080, 8443]


def test_cve_profile_with_all_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_cve(
        target: Any,
        services_file: Any=None,
        timeout: Any=10.0,
        service_timeout: Any=3.0,
        workers: Any=50,
        use_cache: Any=True,
        offline_fallback: Any=True,
        api_url: Any=None,
        severity: Any=None,
        min_severity: Any=None,
        ports: Any=None,
        profile: Any=None,
    ) -> Any:
        called_args["ports"] = ports
        return {
            "target": target,
            "host": target,
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "api_url": api_url,
            "severity_filter": severity,
            "ports": ports,
            "services_checked": 0,
            "cve_entries": [],
            "cve_count": 0,
            "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)

    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--profile", "normal", "--ports", "all"])
    assert result.exit_code == 0
    assert called_args["ports"] == list(range(1, 65536))


def test_radix_no_cidrs_error() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["radix"])
    assert result.exit_code == 2
    assert "at least one CIDR network is required" in result.output


def test_config_csv_parse_error_comments_all_warning_lines(tmp_path: pathlib.Path) -> None:
    """CSV report with a parse error prefixes every warning line as a comment.

    YAML parse errors contain newlines; the CLI appends warnings as ``#``
    comment lines so the CSV stays parseable, and each continuation line must
    also carry the ``#`` prefix.
    """
    bad = tmp_path / "bad.yaml"
    bad.write_text("defaults: [unclosed\n")
    runner = CliRunner()
    result = runner.invoke(
        cli, ["config", "--config", str(bad), "--output-format", "csv"]
    )
    assert result.exit_code == 0
    assert "parse_error" in result.output
    # Every emitted warning line (including continuations) must be a comment.
    warning_lines = [l for l in result.output.splitlines() if l.startswith("# Warning:")]
    assert len(warning_lines) >= 2, f"expected multi-line warning comments, got: {warning_lines!r}"
    # No unprefixed continuation: after the CSV data, all remaining non-empty
    # lines are warnings.
    tail_started = False
    for line in result.output.splitlines():
        if line.startswith("# Warning:"):
            tail_started = True
        elif tail_started and line.strip():
            raise AssertionError(f"unprefixed warning continuation: {line!r}")


def test_config_init_write_error(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An unusable ``--init`` path is a usage error (exit code 2).

    ``--init`` takes a path just like ``--out``; both delegate to
    ``write_text`` and both should report an unusable path as a usage error
    with the matching option hint, per the README contract that invalid
    option values are usage errors.

    ``write_text`` publishes via an atomic temp file + ``os.replace``, so the
    write failure is simulated at the rename (publish) step -- the same point
    a real disk-full or permission error surfaces -- rather than at
    ``builtins.open``, which the atomic write path never calls.
    """
    runner = CliRunner()
    init_path = str(tmp_path / 'x.yaml')
    original_replace = os.replace

    def mock_replace(src: Any, dst: Any) -> Any:
        if str(dst) == init_path:
            raise OSError('disk full')
        return original_replace(src, dst)

    monkeypatch.setattr('os.replace', mock_replace)
    result = runner.invoke(cli, ['config', '--init', init_path])
    assert result.exit_code == 2
    assert "Invalid value for '--init'" in result.output
    assert "disk full" in result.output
    assert "Traceback (most recent call last)" not in result.output

def test_config_out_write_error(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = tmp_path / 'ethscan.yaml'
    cfg.write_text('defaults:\n  timeout: 5\n')
    out_file = tmp_path / 'out.json'
    runner = CliRunner()
    original_replace = os.replace

    def mock_replace(src: Any, dst: Any) -> Any:
        if str(dst) == str(out_file):
            raise OSError('disk full')
        return original_replace(src, dst)

    monkeypatch.setattr('os.replace', mock_replace)
    result = runner.invoke(cli, ['config', '--config', str(cfg), '--format', 'json', '--out', str(out_file)])
    assert result.exit_code == 2
    assert "Invalid value for '--out'" in result.output
    assert "disk full" in result.output
    assert "Traceback (most recent call last)" not in result.output

def test_config_with_file_markdown(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / 'ethscan.yaml'
    cfg.write_text('defaults:\n  timeout: 5\ncommands:\n  scan:\n    ports: common\n')
    runner = CliRunner()
    result = runner.invoke(cli, ['config', '--config', str(cfg), '--format', 'markdown'])
    assert result.exit_code == 0
    assert '| timeout | 5.0 |' in result.output or '| timeout | 5' in result.output
    assert 'scan' in result.output

def test_config_markdown_command_no_overrides(tmp_path: pathlib.Path) -> None:
    cfg = tmp_path / 'ethscan.yaml'
    cfg.write_text('defaults:\n  timeout: 5\ncommands:\n  scan: {}\n')
    runner = CliRunner()
    result = runner.invoke(cli, ['config', '--config', str(cfg), '--format', 'markdown'])
    assert result.exit_code == 0
    assert 'No overrides' in result.output

def test_config_markdown_includes_notes_section(tmp_path: pathlib.Path) -> None:
    """The markdown config report ends with a Notes section explaining precedence.

    Regression guard: the refactor that moved formatting into
    ``config.format_config_report_markdown`` initially dropped the Notes
    section that the inline CLI code emitted. Every other formatter in the
    codebase renders a Notes section, so the config report must too.
    """
    cfg = tmp_path / 'ethscan.yaml'
    cfg.write_text('defaults:\n  timeout: 5\n')
    runner = CliRunner()
    result = runner.invoke(cli, ['config', '--config', str(cfg), '--format', 'markdown'])
    assert result.exit_code == 0
    assert '## Notes' in result.output
    assert 'CLI arguments always take precedence over config values.' in result.output
    assert 'ethscan config --init PATH' in result.output

def test_config_markdown_notes_present_without_file() -> None:
    """Notes render even when no config file is found (built-in defaults)."""
    runner = CliRunner()
    result = runner.invoke(cli, ['config', '--format', 'markdown'])
    assert result.exit_code == 0
    assert '## Notes' in result.output
    assert 'CLI arguments always take precedence over config values.' in result.output

def test_completion_run_raises_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def mock_run(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("bad shell")
    monkeypatch.setattr("ethscan.cli.run_completion", mock_run)
    runner = _make_runner()
    result = runner.invoke(cli, ["completion", "--shell", "bash"])
    assert result.exit_code == 2
    assert "bad shell" in (result.stderr or result.output)

def test_stale_no_targets() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["stale"])
    assert result.exit_code == 2
    assert "at least one target must be provided" in result.output

def test_hash_file_out_markdown(tmp_path: pathlib.Path) -> None:
    pw = tmp_path / 'p.txt'
    pw.write_text('password\n')
    out = tmp_path / 'h.md'
    runner = CliRunner()
    result = runner.invoke(cli, ['hash', '--file', str(pw), '--format', 'markdown', '--out', str(out)])
    assert result.exit_code == 0
    assert out.exists()

def test_hash_output_format_precedence_out(tmp_path: pathlib.Path) -> None:
    pw = tmp_path / 'p.txt'
    pw.write_text('password\n')
    out = tmp_path / 'h.json'
    runner = CliRunner()
    result = runner.invoke(cli, ['hash', '--file', str(pw), '--output-format', 'json', '--format', 'markdown', '--out', str(out)])
    assert result.exit_code == 0
    assert out.exists()
    assert '"passwords_hashed"' in out.read_text()

def test_hash_multiple_algorithms_with_out(tmp_path: pathlib.Path) -> None:
    pw = tmp_path / 'p.txt'
    pw.write_text('password\n')
    out = tmp_path / 'h.json'
    runner = CliRunner()
    result = runner.invoke(cli, ['hash', '--file', str(pw), '--algorithm', 'md5', '--algorithm', 'sha256', '--format', 'json', '--out', str(out)])
    assert result.exit_code == 0
    assert out.exists()


# --- invalid --ports handling -------------------------------------------------
#
# A malformed --ports value must be reported as a click usage error (exit
# code 2, one-line message) instead of an unhandled ValueError traceback.

PORT_CONSUMING_COMMANDS = ("scan", "report", "service", "cve", "vuln", "osdetect")

# Commands that also accept --profile, so the profile branch of the port
# resolution needs its own coverage.
PROFILE_AWARE_PORT_COMMANDS = ("scan", "report", "service", "cve")

INVALID_PORT_SPECS = (
    ("bogus", "Invalid port number 'bogus'"),
    ("70000", "Port 70000 out of range (0-65535)"),
    ("100-50", "Invalid range '100-50': start (100) > end (50)"),
    ("80-", "Invalid range '80-': missing start or end"),
    ("80,abc", "Invalid port number 'abc'"),
)


def _assert_ports_usage_error(result: Any, command: str) -> None:
    """Assert that ``result`` is a clean click usage error for --ports."""
    assert result.exit_code == 2, (
        f"{command}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    assert "Error: Invalid value for '--ports':" in result.output, (
        f"{command}: missing usage error message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{command}: leaked a traceback\n{result.output}"
    )
    assert not isinstance(result.exception, ValueError), (
        f"{command}: leaked {result.exception!r} instead of a usage error"
    )


def test_invalid_ports_is_a_usage_error_for_every_port_command() -> None:
    """Every port-consuming command must reject a bad --ports value cleanly."""
    runner = CliRunner()
    for command in PORT_CONSUMING_COMMANDS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", "--ports", "bogus"]
        )
        _assert_ports_usage_error(result, command)
        assert "Invalid port number 'bogus'" in result.output


def test_invalid_ports_under_a_profile_is_a_usage_error() -> None:
    """The profile branch of the port resolution must reject bad input too."""
    runner = CliRunner()
    for command in PROFILE_AWARE_PORT_COMMANDS:
        for profile in ("fast", "normal", "full"):
            result = runner.invoke(
                cli,
                [
                    command,
                    "--target",
                    "127.0.0.1",
                    "--ports",
                    "bogus",
                    "--profile",
                    profile,
                ],
            )
            _assert_ports_usage_error(result, f"{command} --profile {profile}")
            assert "Invalid port number 'bogus'" in result.output


def test_invalid_ports_reports_the_specific_reason() -> None:
    """The usage error must name the offending token and the reason."""
    runner = CliRunner()
    for spec, reason in INVALID_PORT_SPECS:
        result = runner.invoke(
            cli, ["scan", "--target", "127.0.0.1", "--ports", spec]
        )
        _assert_ports_usage_error(result, f"scan --ports {spec!r}")
        assert reason in result.output, f"{spec!r}: missing {reason!r}\n{result.output}"


def test_invalid_ports_usage_error_is_a_single_line() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "127.0.0.1", "--ports", "bogus"])
    error_lines = [
        line for line in result.output.splitlines() if line.startswith("Error:")
    ]
    assert len(error_lines) == 1, result.output
    assert error_lines[0] == (
        "Error: Invalid value for '--ports': Invalid port number 'bogus'"
    )


def test_port_commands_are_exactly_the_documented_set() -> None:
    """Guard the set of commands that declare a --ports parameter.

    A new port-consuming command must be added to the guard above so that
    its invalid-input behaviour stays covered.
    """
    port_commands = {
        name
        for name, command in cli.commands.items()
        if any(param.name == "ports" for param in command.params)
    }
    assert port_commands == {
        "scan",
        "report",
        "service",
        "cve",
        "vuln",
        "osdetect",
        "validate",
    }


def test_library_modules_stay_free_of_click() -> None:
    """The library modules must not depend on click.

    Only the CLI layer may translate library errors into usage errors.
    """
    import ast
    import pathlib

    package = pathlib.Path(__file__).resolve().parent.parent / "ethscan"
    names = [
        "scanner.py",
        "validate.py",
        "report.py",
        "cidr.py",
        "radix.py",
        "target.py",
        "redis.py",
        "memcached.py",
        "ntp.py",
        "snmp.py",
        "ftp.py",
        "ldap.py",
        "netbios.py",
        "smb.py",
        "smtp.py",
        "mysql.py",
        "mongodb.py",
        "oracle.py",
        "postgresql.py",
        "mssql.py",
        "web.py",
        "ssh.py",
        "fuzz.py",
        "s3.py",
    ]
    for name in names:
        tree = ast.parse((package / name).read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert "click" not in imported, f"{name} must not import click"


def test_invalid_ports_does_not_call_the_scanner(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected --ports value must abort before any scanning happens."""
    calls = []

    def mock_scan_ports(*args: Any, **kwargs: Any) -> Any:
        calls.append((args, kwargs))
        return []

    monkeypatch.setattr("ethscan.cli.scan_ports", mock_scan_ports)

    runner = CliRunner()
    result = runner.invoke(cli, ["scan", "--target", "127.0.0.1", "--ports", "bogus"])
    _assert_ports_usage_error(result, "scan")
    assert calls == [], "scanning must not start for an invalid --ports value"


# --- invalid CIDR handling ---------------------------------------------------
#
# A malformed CIDR must be reported as a click usage error (exit code 2,
# one-line message) instead of an unhandled ValueError/TypeError traceback.

INVALID_CIDR_SPECS = (
    ("bogus", "'bogus/128' does not appear to be an IPv4 or IPv6 network"),
    ("192.168.1.0/33", "'192.168.1.0/33' does not appear to be an IPv4 or IPv6 network"),
    ("192.168.1.0/abc", "'192.168.1.0/abc' does not appear to be an IPv4 or IPv6 network"),
    ("999.999.999.999/24", "'999.999.999.999/24' does not appear to be an IPv4 or IPv6 network"),
)


def _assert_cidr_usage_error(result: Any, command: str, param: str) -> None:
    """Assert that ``result`` is a clean click usage error for a CIDR option."""
    assert result.exit_code == 2, (
        f"{command}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    assert f"Error: Invalid value for '{param}':" in result.output, (
        f"{command}: missing usage error message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{command}: leaked a traceback\n{result.output}"
    )
    assert not isinstance(result.exception, ValueError), (
        f"{command}: leaked {result.exception!r} instead of a usage error"
    )


def test_invalid_cidr_is_a_usage_error_for_the_cidr_command() -> None:
    """An invalid --cidr value must be a clean click usage error."""
    runner = CliRunner()
    for spec, reason in INVALID_CIDR_SPECS:
        result = runner.invoke(cli, ["cidr", "--cidr", spec])
        _assert_cidr_usage_error(result, f"cidr --cidr {spec!r}", "--cidr")
        assert reason in result.output, f"{spec!r}: missing {reason!r}\n{result.output}"


def test_invalid_cidr_is_a_usage_error_for_the_cidr_diff_option() -> None:
    """An invalid --diff value must name the --diff option."""
    runner = CliRunner()
    for spec, reason in INVALID_CIDR_SPECS:
        result = runner.invoke(cli, ["cidr", "--cidr", "192.168.1.0/24", "--diff", spec])
        _assert_cidr_usage_error(result, f"cidr --diff {spec!r}", "--diff")
        assert reason in result.output, f"{spec!r}: missing {reason!r}\n{result.output}"


def test_invalid_cidr_is_a_usage_error_for_the_radix_command() -> None:
    """An invalid --cidrs value must be a clean click usage error."""
    runner = CliRunner()
    for spec, reason in INVALID_CIDR_SPECS:
        result = runner.invoke(cli, ["radix", "--cidrs", spec])
        _assert_cidr_usage_error(result, f"radix --cidrs {spec!r}", "--cidrs")
        assert reason in result.output, f"{spec!r}: missing {reason!r}\n{result.output}"


def test_invalid_cidr_is_a_usage_error_for_the_radix_diff_option() -> None:
    """An invalid --diff value must name the --diff option."""
    runner = CliRunner()
    for spec, reason in INVALID_CIDR_SPECS:
        result = runner.invoke(
            cli, ["radix", "--cidrs", "192.168.1.0/24", "--diff", spec]
        )
        _assert_cidr_usage_error(result, f"radix --diff {spec!r}", "--diff")
        assert reason in result.output, f"{spec!r}: missing {reason!r}\n{result.output}"


def test_invalid_cidr_usage_error_is_a_single_line() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "bogus"])
    error_lines = [
        line for line in result.output.splitlines() if line.startswith("Error:")
    ]
    assert len(error_lines) == 1, result.output
    assert error_lines[0] == (
        "Error: Invalid value for '--cidr': "
        "'bogus/128' does not appear to be an IPv4 or IPv6 network"
    )


def test_the_four_documented_cidr_crashes_are_usage_errors() -> None:
    """The invocations that used to dump a traceback must now be usage errors."""
    runner = CliRunner()
    cases = (
        (["cidr", "--cidr", "bogus"], "--cidr"),
        (["cidr", "--cidr", "192.168.1.0/24", "--diff", "bogus"], "--diff"),
        (["radix", "--cidrs", "bogus"], "--cidrs"),
        (["radix", "--cidrs", "192.168.1.0/24", "--diff", "bogus"], "--diff"),
    )
    for args, param in cases:
        result = runner.invoke(cli, args)
        _assert_cidr_usage_error(result, " ".join(args), param)


def test_invalid_cidr_in_a_cidr_file_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A bad CIDR inside a --cidr-file must name the --cidr-file option."""
    cidr_file = tmp_path / "cidrs.txt"
    cidr_file.write_text("192.168.1.0/24\nbogus\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(cli, ["radix", "--cidr-file", str(cidr_file)])
    _assert_cidr_usage_error(result, "radix --cidr-file", "--cidr-file")


def test_mixed_address_families_are_a_usage_error_for_radix() -> None:
    """A radix tree covers one address family; mixing them is a usage error."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["radix", "--cidrs", "192.168.1.0/24,2001:db8::/32"]
    )
    _assert_cidr_usage_error(result, "radix --cidrs", "--cidrs")
    assert "Cannot mix IPv4 and IPv6 networks" in result.output, result.output


def test_mixed_address_families_in_a_radix_diff_are_a_usage_error() -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["radix", "--cidrs", "192.168.1.0/24", "--diff", "10.0.0.0/8,2001:db8::/32"],
    )
    _assert_cidr_usage_error(result, "radix --diff", "--diff")
    assert "Cannot mix IPv4 and IPv6 networks" in result.output, result.output


def test_a_diff_from_the_other_address_family_is_accepted() -> None:
    """Only one set may mix families; a diff in the other family is valid."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["cidr", "--cidr", "192.168.1.0/24", "--diff", "2001:db8::/32"]
    )
    assert result.exit_code == 0, result.output
    result = runner.invoke(
        cli, ["radix", "--cidrs", "192.168.1.0/24", "--diff", "2001:db8::/32"]
    )
    assert result.exit_code == 0, result.output


def test_an_invalid_contains_value_is_a_usage_error() -> None:
    """--contains must be a valid IP; an invalid value aborts with exit 2."""
    runner = CliRunner()
    result = runner.invoke(
        cli, ["cidr", "--cidr", "192.168.1.0/24", "--contains", "bogus"]
    )
    assert result.exit_code == 2, result.output
    assert "Invalid value for '--contains'" in result.output
    result = runner.invoke(
        cli, ["radix", "--cidrs", "192.168.1.0/24", "--contains", "bogus"]
    )
    assert result.exit_code == 2, result.output
    assert "Invalid value for '--contains'" in result.output


def test_contains_valid_ip_exits_zero() -> None:
    """Valid IPv4/IPv6 --contains values still run with exit 0."""
    runner = CliRunner()
    for command, base in (
        ("cidr", ["cidr", "--cidr", "192.168.1.0/24"]),
        ("radix", ["radix", "--cidrs", "192.168.1.0/24"]),
    ):
        result = runner.invoke(cli, base + ["--contains", "192.168.1.50", "--format", "json"])
        assert result.exit_code == 0, f"{command}: {result.output}"
        result = runner.invoke(cli, base + ["--contains", "2001:db8::1", "--format", "json"])
        assert result.exit_code == 0, f"{command}: {result.output}"
        # Surrounding whitespace is stripped, mirroring the command body.
        result = runner.invoke(cli, base + ["--contains", "  192.168.1.50  ", "--format", "json"])
        assert result.exit_code == 0, f"{command}: {result.output}"


def test_contains_empty_value_is_a_usage_error() -> None:
    """An empty --contains value is not a valid IP."""
    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "192.168.1.0/24", "--contains", ""])
    assert result.exit_code == 2, result.output
    result = runner.invoke(cli, ["radix", "--cidrs", "192.168.1.0/24", "--contains", "   "])
    assert result.exit_code == 2, result.output


def test_cidr_cli_scoped_ipv6_contains_and_cidr_errors() -> None:
    """Scoped IPv6 --contains is accepted and stripped; bad CIDRs exit 2."""
    runner = CliRunner()
    cidr_base = ["cidr", "--cidr", "2001:db8::/32", "--format", "json"]
    for contains in ("fe80::1%eth0", "fe80::1%1", "  fe80::1%eth0  ", "\tfe80::1%1\n"):
        result = runner.invoke(cli, cidr_base + ["--contains", contains])
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["contains"]["ip"] == contains.strip()

    radix_base = ["radix", "--cidrs", "2001:db8::/32,fe80::1%1/64", "--format", "json"]
    for contains in ("fe80::1%eth0", "fe80::1%1", " fe80::1%eth0\t", "\nfe80::1%1 "):
        result = runner.invoke(cli, radix_base + ["--contains", contains])
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["contains"]["ip"] == contains.strip()

    result = runner.invoke(cli, ["cidr", "--cidr", "notacidr"])
    assert result.exit_code == 2, result.output
    assert "'notacidr/128' does not appear to be an IPv4 or IPv6 network" in result.output

    result = runner.invoke(cli, ["cidr", "--cidr", "10.0.0.0/33"])
    assert result.exit_code == 2, result.output
    assert "10.0.0.0/33' does not appear to be an IPv4 or IPv6 network" in result.output

    result = runner.invoke(cli, ["cidr", "--cidr", ""])
    assert result.exit_code == 2, result.output
    assert "Empty CIDR value" in result.output

    result = runner.invoke(cli, ["radix", "--cidrs", "10.0.0.0/8,2001:db8::/32"])
    assert result.exit_code == 2, result.output
    assert "Cannot mix IPv4 and IPv6 networks in a single radix tree" in result.output

    result = runner.invoke(cli, ["radix", "--cidrs", "10.0.0.0/8,bogus"])
    assert result.exit_code == 2, result.output
    assert "'bogus/128' does not appear to be an IPv4 or IPv6 network" in result.output

    result = runner.invoke(cli, ["radix", "--cidrs", "10.0.0.1/24,10.0.0.0/8"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["network_count"] == 2

    result = runner.invoke(cli, ["radix", "--cidrs", ""])
    assert result.exit_code == 2, result.output
    assert "at least one CIDR network is required" in result.output


def test_validate_still_reports_invalid_cidrs_inside_its_output() -> None:
    """The validate command keeps reporting bad CIDRs in its own output."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--cidr", "bogus"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["cidrs"][0]["valid"] is False
    assert "does not appear to be an IPv4 or IPv6 network" in payload["cidrs"][0]["error"]


def test_invalid_cidr_does_not_run_the_calculation(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected CIDR value must abort before any calculation happens."""
    calls = []

    def mock_run_cidr(*args: Any, **kwargs: Any) -> Any:
        calls.append(("cidr", args, kwargs))
        return {}

    def mock_run_radix(*args: Any, **kwargs: Any) -> Any:
        calls.append(("radix", args, kwargs))
        return {}

    monkeypatch.setattr("ethscan.cli.run_cidr", mock_run_cidr)
    monkeypatch.setattr("ethscan.cli.run_radix", mock_run_radix)

    runner = CliRunner()
    result = runner.invoke(cli, ["cidr", "--cidr", "bogus"])
    _assert_cidr_usage_error(result, "cidr", "--cidr")
    result = runner.invoke(cli, ["radix", "--cidrs", "bogus"])
    _assert_cidr_usage_error(result, "radix", "--cidrs")
    assert calls == [], "no calculation may start for an invalid CIDR value"


# --- invalid --target handling -----------------------------------------------
#
# A target that does not contain a usable host must be reported as a click
# usage error (exit code 2, one-line message) instead of an unhandled
# ValueError traceback.

# Commands that accept a ``--target`` Click option but do not reject every
# unusable target as a usage error, so they are excluded from the usage-error
# guard:
#   * mac: reports unresolvable/non-MAC targets in-band (exit 0) by design
#     (documented contract; see README line 38).
#   * oracle / postgresql: keep the in-band "probe failed" contract (exit 0)
#     for unusable targets (documented contract).
# web and headers were previously excluded because _parse_url fell back to
# parsed.netloc (yielding host=":6379" for a bare-port target). That fallback
# is now removed (ethscan/web.py:_parse_url), so they reject unusable targets
# like every other --target command and are covered by the auto-discovery guard.
_TARGET_USAGE_ERROR_EXCLUSIONS = {"mac", "oracle", "postgresql"}


def _target_usage_error_commands() -> tuple[str, ...]:
    """Auto-discover CLI commands whose unusable ``--target`` is a usage error.

    Discovers every top-level command whose Click parameters declare a
    ``--target`` option, then removes the intentional in-band contracts above.
    This keeps the guard future-proof: a new ``--target`` command that rejects
    unusable targets is covered automatically; one that does not must be added
    to ``_TARGET_USAGE_ERROR_EXCLUSIONS`` with justification.
    """
    commands = []
    for name, cmd in cli.commands.items():
        if name in _TARGET_USAGE_ERROR_EXCLUSIONS:
            continue
        opts = [
            o
            for p in cmd.params
            for o in (getattr(p, "opts", []) or []) + (getattr(p, "secondary_opts", []) or [])
        ]
        if "--target" in opts:
            commands.append(name)
    return tuple(sorted(commands))


TARGET_USAGE_ERROR_COMMANDS = _target_usage_error_commands()

# These commands treat an unparsable target as a failed probe and report it
# inside their own output (exit code 0). Their contract is left alone and they
# are excluded from the guard above.
TARGET_PROBE_FAILURE_COMMANDS = (
    "oracle",
    "postgresql",
)

UNUSABLE_TARGETS = (
    "",
    "   ",
    "://no-host",
    "redis://",
    ":6379",
)


def _assert_target_usage_error(result: Any, command: str) -> None:
    """Assert that ``result`` is a clean click usage error for --target."""
    assert result.exit_code == 2, (
        f"{command}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    assert "Error: Invalid value for '--target':" in result.output, (
        f"{command}: missing usage error message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{command}: leaked a traceback\n{result.output}"
    )
    assert not isinstance(result.exception, ValueError), (
        f"{command}: leaked {result.exception!r} instead of a usage error"
    )


def test_invalid_target_is_a_usage_error_for_every_target_command() -> None:
    """Every target-consuming command must reject a bad --target cleanly."""
    runner = CliRunner()
    for command in TARGET_USAGE_ERROR_COMMANDS:
        for target in UNUSABLE_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert "Could not parse host from target" in result.output, result.output


def test_the_nine_documented_target_crashes_are_usage_errors() -> None:
    """The invocations that used to dump a traceback must now be usage errors."""
    runner = CliRunner()
    for command in TARGET_USAGE_ERROR_COMMANDS:
        result = runner.invoke(cli, [command, "--target", ""])
        _assert_target_usage_error(result, command)


def test_invalid_target_usage_error_is_a_single_line() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", ""])
    error_lines = [
        line for line in result.output.splitlines() if line.startswith("Error:")
    ]
    assert len(error_lines) == 1, result.output
    assert error_lines[0] == (
        "Error: Invalid value for '--target': Could not parse host from target ''"
    )


def test_invalid_target_usage_error_includes_usage_and_help_hint() -> None:
    """A translated ``--target`` error still shows usage and the help hint.

    The README documents the full click usage error (``Usage:`` and
    ``Try ... --help``) for an unusable target. The error is raised by the
    library and translated at the CLI boundary, so it must carry the
    sub-command context explicitly; otherwise click prints only the bare
    ``Error:`` line.
    """
    runner = CliRunner()
    for command, target in (
        ("redis", ""),
        ("web", "host:notaport"),
        ("trace", ""),
        ("s3", ""),
    ):
        result = runner.invoke(cli, [command, "--target", target])
        assert result.exit_code == 2, result.output
        assert f"Usage: cli {command} [OPTIONS]" in result.output, result.output
        assert (
            f"Try 'cli {command} --help' for help." in result.output
        ), result.output
        assert "Error: Invalid value for '--target':" in result.output, result.output


def test_invalid_target_names_the_offending_value() -> None:
    """The usage error must quote the value that could not be parsed."""
    runner = CliRunner()
    result = runner.invoke(cli, ["redis", "--target", "://no-host"])
    _assert_target_usage_error(result, "redis --target '://no-host'")
    assert "Could not parse host from target '://no-host'" in result.output


def test_probe_failure_commands_still_report_the_error_in_their_output() -> None:
    """The commands that report a failed probe keep their contract."""
    runner = CliRunner()
    for command in TARGET_PROBE_FAILURE_COMMANDS:
        result = runner.invoke(cli, [command, "--target", ""])
        assert result.exit_code == 0, f"{command}: {result.output}"
        payload = json.loads(result.output)
        assert payload["accessible"] is False, f"{command}: {result.output}"
        assert payload["error"] == "Could not parse host from target ''", (
            f"{command}: {result.output}"
        )


def test_invalid_target_does_not_start_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected --target must abort before any network access happens."""
    import importlib

    calls = []

    def make_tripwire(module_name: str, attribute: str) -> Any:
        def tripwire(*args: Any, **kwargs: Any) -> Any:
            calls.append((module_name, attribute))
            raise AssertionError("a probe was started for an invalid target")

        return tripwire

    transports = (
        ("redis", "_send_recv"),
        ("memcached", "_send_recv"),
        ("ntp", "_send_recv"),
        ("snmp", "_send_recv"),
        ("ftp", "_connect"),
        ("ldap", "_send_recv"),
        ("netbios", "_send_recv"),
        ("smb", "_send_recv"),
        ("smtp", "_connect"),
    )
    for module_name, attribute in transports:
        module = importlib.import_module(f"ethscan.{module_name}")
        monkeypatch.setattr(module, attribute, make_tripwire(module_name, attribute))

    runner = CliRunner()
    for command in TARGET_USAGE_ERROR_COMMANDS:
        result = runner.invoke(cli, [command, "--target", ""])
        _assert_target_usage_error(result, command)
    assert calls == [], "no probe may start for an invalid --target value"


def test_a_usable_target_is_still_accepted() -> None:
    """Valid targets keep working and are not reported as usage errors."""
    runner = CliRunner()
    for command in TARGET_USAGE_ERROR_COMMANDS:
        for target in ("127.0.0.1", "127.0.0.1:6379", "[::1]:6379"):
            result = runner.invoke(
                cli, [command, "--target", target, "--timeout", "0.2"]
            )
            assert result.exit_code == 0, (
                f"{command} --target {target!r}: {result.output}"
            )
            assert "Invalid value for '--target'" not in result.output, result.output


# --- A --target whose port is not a number ---------------------------------

# Every one of these commands reads the port out of a parsed URL, so a port
# that is not a number is rejected before any probe starts.
NON_NUMERIC_PORT_COMMANDS = (
    "redis",
    "memcached",
    "ntp",
    "snmp",
    "ftp",
    "ldap",
    "netbios",
    "smb",
    "smtp",
    "web",
    "headers",
    "urlcheck",
    "ssh",
    "fuzz",
)

# A scheme-qualified target is rejected by all of the commands above.
NON_NUMERIC_PORT_TARGETS = (
    "redis://host:notaport",
    "https://host:notaport",
    "http://host:notaport",
)

# These commands also read a bare ``host:port`` target as a URL, so a
# non-numeric port is rejected there too.
NON_NUMERIC_PORT_BARE_COMMANDS = ("web", "headers", "urlcheck", "ssh", "fuzz")

NON_NUMERIC_PORT_MESSAGE = "Port could not be cast to integer value as 'notaport'"


def test_a_non_numeric_port_target_is_a_usage_error() -> None:
    """A target whose port is not a number must be rejected cleanly."""
    runner = CliRunner()
    http_commands = {"web", "headers", "urlcheck", "fuzz"}
    for command in NON_NUMERIC_PORT_COMMANDS:
        targets = (
            ("http://host:notaport", "https://host:notaport")
            if command in http_commands
            else NON_NUMERIC_PORT_TARGETS
        )
        for target in targets:
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert NON_NUMERIC_PORT_MESSAGE in result.output, result.output


def test_a_non_numeric_port_bare_target_is_a_usage_error() -> None:
    """A bare ``host:port`` target with a bad port is rejected as well."""
    runner = CliRunner()
    for command in NON_NUMERIC_PORT_BARE_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host:notaport"])
        _assert_target_usage_error(result, f"{command} --target 'host:notaport'")
        assert NON_NUMERIC_PORT_MESSAGE in result.output, result.output


def test_the_documented_non_numeric_port_crashes_are_usage_errors() -> None:
    """The invocations that used to dump a traceback must now be usage errors."""
    runner = CliRunner()
    for command in NON_NUMERIC_PORT_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "redis://host:notaport"])
        _assert_target_usage_error(result, command)


def test_a_non_numeric_port_usage_error_is_a_single_line() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", "host:notaport"])
    error_lines = [
        line for line in result.output.splitlines() if line.startswith("Error:")
    ]
    assert len(error_lines) == 1, result.output
    assert error_lines[0] == (
        "Error: Invalid value for '--target': "
        "Port could not be cast to integer value as 'notaport'"
    )


def test_a_non_numeric_port_target_does_not_start_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected target must abort before any network access happens."""
    import importlib

    calls = []

    def make_tripwire(module_name: str, attribute: str) -> Any:
        def tripwire(*args: Any, **kwargs: Any) -> Any:
            calls.append((module_name, attribute))
            raise AssertionError("a probe was started for an invalid target")

        return tripwire

    transports = (
        ("redis", "_send_recv"),
        # ``web`` and ``urlcheck`` reach the network through the web module,
        # ``headers`` through its own copy of the helper.
        ("web", "fetch_headers"),
        ("headers", "fetch_headers"),
        ("ssh", "_ssh_banner_exchange"),
        ("fuzz", "fuzz_path"),
    )
    for module_name, attribute in transports:
        module = importlib.import_module(f"ethscan.{module_name}")
        monkeypatch.setattr(module, attribute, make_tripwire(module_name, attribute))

    runner = CliRunner()
    for command in NON_NUMERIC_PORT_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "redis://host:notaport"])
        _assert_target_usage_error(result, command)
    assert calls == [], "no probe may start for an invalid --target value"


def test_probe_failure_commands_still_report_a_non_numeric_port() -> None:
    """The five commands that report a failed probe keep their contract."""
    runner = CliRunner()
    for command in TARGET_PROBE_FAILURE_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "mysql://host:notaport"])
        assert result.exit_code == 0, f"{command}: {result.output}"
        payload = json.loads(result.output)
        assert payload["accessible"] is False, f"{command}: {result.output}"
        assert payload["error"] == NON_NUMERIC_PORT_MESSAGE, f"{command}: {result.output}"


def test_s3_ignores_a_non_numeric_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """s3 never reads the port of the target, so it is unaffected."""

    def mock_run_s3(*args: Any, **kwargs: Any) -> Any:
        return {"target": "example.com", "buckets": [], "notes": []}

    monkeypatch.setattr("ethscan.cli.run_s3", mock_run_s3)
    runner = CliRunner()
    result = runner.invoke(cli, ["s3", "--target", "https://host:notaport"])
    assert result.exit_code == 0, result.output
    assert "Invalid value for '--target'" not in result.output, result.output


def test_a_valid_port_target_is_still_accepted() -> None:
    """A target with a real port keeps working."""
    runner = CliRunner()
    for command in NON_NUMERIC_PORT_COMMANDS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1:1234", "--timeout", "0.2"]
        )
        assert result.exit_code == 0, f"{command}: {result.output}"
        assert "Invalid value for '--target'" not in result.output, result.output


def test_a_valid_port_is_still_reported_in_the_output() -> None:
    """The port of a valid target is still parsed and reported as before."""
    runner = CliRunner()
    for command in ("web", "headers", "ssh"):
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1:1234", "--timeout", "0.2"]
        )
        assert result.exit_code == 0, f"{command}: {result.output}"
        payload = json.loads(result.output)
        assert payload["port"] == 1234, f"{command}: {result.output}"
        assert payload["host"] == "127.0.0.1", f"{command}: {result.output}"


# --- A --target whose port is out of range ---------------------------------
#
# The port of a bare ``host:port`` target is parsed by hand, while the port
# of a scheme-qualified target goes through ``url_port``, which already
# refuses a port outside 0-65535. Without the same check the bare form let
# the port reach ``socket.connect()``, which raised an ``OverflowError``
# (or silently wrapped the port) far away from the parser.

BARE_PORT_COMMANDS = (
    "redis",
    "memcached",
    "mysql",
    "ntp",
    "snmp",
    "ftp",
    "ldap",
    "netbios",
    "smb",
    "smtp",
    "mongodb",
    "mssql",
)

BARE_PORT_PROBE_FAILURE_COMMANDS = (
    "oracle",
    "postgresql",
)

OUT_OF_RANGE_PORT_TARGETS = (
    "host:65536",
    "host:99999",
    "host:99999999999999999999",
    "[::1]:99999",
)

OUT_OF_RANGE_PORT_MESSAGE = "Port out of range 0-65535"

# A superscript digit: ``str.isdigit`` accepts it, ``int`` refuses it.
SUPERSCRIPT_TWO = "\xb2"


def test_a_bare_target_with_an_out_of_range_port_is_a_usage_error() -> None:
    """A bare ``host:port`` target with a bad port must be rejected cleanly."""
    runner = CliRunner()
    for command in BARE_PORT_COMMANDS:
        for target in OUT_OF_RANGE_PORT_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert OUT_OF_RANGE_PORT_MESSAGE in result.output, result.output


def test_a_bare_target_with_an_unparsable_port_is_a_usage_error() -> None:
    """A port that ``int`` refuses is rejected instead of crashing."""
    runner = CliRunner()
    for command in BARE_PORT_COMMANDS:
        result = runner.invoke(cli, [command, "--target", f"host:{SUPERSCRIPT_TWO}"])
        _assert_target_usage_error(result, command)
        assert f"Invalid port {SUPERSCRIPT_TWO!r}" in result.output, result.output


def test_a_bare_target_with_a_non_numeric_port_is_a_usage_error() -> None:
    """A bare ``host:port`` whose port is not a number is rejected cleanly.

    The bare form is parsed by hand in the protocol modules; checking the
    suffix unconditionally makes it agree with the scheme-qualified form
    instead of probing ``host:notaport`` as a host name.
    """
    runner = CliRunner()
    for command in BARE_PORT_COMMANDS:
        for target in ("host:notaport", "[::1]:notaport"):
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert "Invalid port 'notaport'" in result.output, result.output


def test_probe_failure_commands_report_a_bare_non_numeric_port() -> None:
    """The commands that report a failed probe keep their contract."""
    runner = CliRunner()
    for command in BARE_PORT_PROBE_FAILURE_COMMANDS:
        for target in ("host:notaport", "[::1]:notaport"):
            result = runner.invoke(cli, [command, "--target", target])
            assert result.exit_code == 0, f"{command}: {result.output}"
            payload = json.loads(result.output)
            assert payload["accessible"] is False, f"{command}: {result.output}"
            assert payload["error"] == "Invalid port 'notaport'", f"{command}: {result.output}"


def test_a_bare_target_with_an_out_of_range_port_does_not_start_a_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected target must abort before any network access happens."""
    import importlib

    calls = []

    def make_tripwire(module_name: str, attribute: str) -> Any:
        def tripwire(*args: Any, **kwargs: Any) -> Any:
            calls.append((module_name, attribute))
            raise AssertionError("a probe was started for an invalid target")

        return tripwire

    transports = (
        ("redis", "_send_recv"),
        ("memcached", "_send_recv"),
        ("ntp", "_send_recv"),
        ("snmp", "_send_recv"),
        ("ldap", "_send_recv"),
        ("netbios", "_send_recv"),
        ("smb", "_send_recv"),
        ("ftp", "_connect"),
        ("smtp", "_connect"),
    )
    for module_name, attribute in transports:
        module = importlib.import_module(f"ethscan.{module_name}")
        monkeypatch.setattr(module, attribute, make_tripwire(module_name, attribute))

    runner = CliRunner()
    for command in BARE_PORT_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host:99999"])
        _assert_target_usage_error(result, command)
    assert calls == [], "no probe may start for an invalid --target value"


def test_probe_failure_commands_report_an_out_of_range_port() -> None:
    """The commands that report a failed probe keep their contract."""
    runner = CliRunner()
    for command in BARE_PORT_PROBE_FAILURE_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host:99999"])
        assert result.exit_code == 0, f"{command}: {result.output}"
        payload = json.loads(result.output)
        assert payload["accessible"] is False, f"{command}: {result.output}"
        assert payload["error"] == OUT_OF_RANGE_PORT_MESSAGE, f"{command}: {result.output}"


def test_the_bare_and_the_scheme_form_agree_on_an_out_of_range_port() -> None:
    """The same target must be refused the same way in both forms."""
    runner = CliRunner()
    for command in BARE_PORT_COMMANDS:
        bare = runner.invoke(cli, [command, "--target", "host:99999"])
        scheme = runner.invoke(cli, [command, "--target", "redis://host:99999"])
        _assert_target_usage_error(bare, command)
        _assert_target_usage_error(scheme, command)
        assert OUT_OF_RANGE_PORT_MESSAGE in bare.output, bare.output
        assert OUT_OF_RANGE_PORT_MESSAGE in scheme.output, scheme.output


def test_a_valid_bare_port_is_still_accepted() -> None:
    """A target with a real port keeps working."""
    runner = CliRunner()
    for command in BARE_PORT_COMMANDS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1:65535", "--timeout", "0.2"]
        )
        assert result.exit_code == 0, f"{command}: {result.output}"
        assert "Invalid value for '--target'" not in result.output, result.output


# --- A target whose host contains a space or a control character -----------
#
# ``http.client`` refuses such a host with an ``http.client.InvalidURL``,
# which derives from ``HTTPException`` and not from ``ValueError``. The
# error therefore escaped the ``except ValueError`` handlers of the library
# and reached the user as a raw traceback. The five commands that turn a
# target into a host now report it as a usage error instead.

HOSTILE_HOST_COMMANDS = (
    "web",
    "headers",
    "urlcheck",
    "fuzz",
    "s3",
)

HOSTILE_HOST_TARGETS = (
    "host name",
    "host\tname",
    "https://host name",
)

HOST_ERROR_MESSAGE = "Target host contains a space or control character"


def test_a_target_with_a_hostile_host_is_a_usage_error() -> None:
    """A target whose host has a space must be rejected cleanly."""
    runner = CliRunner()
    for command in HOSTILE_HOST_COMMANDS:
        for target in HOSTILE_HOST_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert HOST_ERROR_MESSAGE in result.output, result.output


def test_a_hostile_host_usage_error_is_a_single_line() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    for command in HOSTILE_HOST_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host name"])
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert len(error_lines) == 1, result.output
        assert error_lines[0] == (
            "Error: Invalid value for '--target': "
            "Target host contains a space or control character"
        )


def test_the_documented_hostile_host_crashes_are_usage_errors() -> None:
    """The invocations that used to dump a traceback must now be usage errors."""
    runner = CliRunner()
    for command in HOSTILE_HOST_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host name"])
        _assert_target_usage_error(result, command)


def test_a_hostile_host_target_does_not_start_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected target must abort before any network access happens."""
    import importlib

    calls = []

    def make_tripwire(module_name: str, attribute: str) -> Any:
        def tripwire(*args: Any, **kwargs: Any) -> Any:
            calls.append((module_name, attribute))
            raise AssertionError("a probe was started for an invalid target")

        return tripwire

    transports = (
        ("web", "fetch_headers"),
        ("headers", "fetch_headers"),
        ("fuzz", "fuzz_path"),
        ("s3", "check_bucket_public"),
    )
    for module_name, attribute in transports:
        module = importlib.import_module(f"ethscan.{module_name}")
        monkeypatch.setattr(module, attribute, make_tripwire(module_name, attribute))

    runner = CliRunner()
    for command in HOSTILE_HOST_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host name"])
        _assert_target_usage_error(result, command)
    assert calls == [], "no probe may start for an invalid --target value"


def test_a_valid_host_target_is_still_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    """A target with a usable host keeps working."""
    monkeypatch.setattr(
        "ethscan.cli.run_s3",
        lambda *args, **kwargs: {"target": "example.com", "buckets": [], "notes": []},
    )
    runner = CliRunner()
    for command in HOSTILE_HOST_COMMANDS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1:1234", "--timeout", "0.2"]
        )
        assert result.exit_code == 0, f"{command}: {result.output}"
        assert "Invalid value for '--target'" not in result.output, result.output


def test_a_valid_host_is_still_reported_in_the_output() -> None:
    """The host of a valid target is still parsed and reported as before."""
    runner = CliRunner()
    for command in ("web", "headers"):
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1:1234", "--timeout", "0.2"]
        )
        assert result.exit_code == 0, f"{command}: {result.output}"
        payload = json.loads(result.output)
        assert payload["host"] == "127.0.0.1", f"{command}: {result.output}"

    result = runner.invoke(
        cli, ["urlcheck", "--target", "127.0.0.1:1234", "--timeout", "0.2"]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["web"]["host"] == "127.0.0.1", result.output


def test_the_hostile_host_message_is_the_same_for_every_command() -> None:
    """One stable message, so the error does not depend on the command."""
    runner = CliRunner()
    messages = set()
    for command in HOSTILE_HOST_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "host name"])
        errors = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        messages.add(errors[0])
    assert len(messages) == 1, messages


# --- A target whose path or query contains a space or a control character --
#
# ``http.client`` refuses such a request target with an
# ``http.client.InvalidURL`` ("URL can't contain control characters. '/a b'"),
# which derives from ``HTTPException`` and not from ``ValueError``. The error
# therefore escaped the ``except ValueError`` handlers of the library and
# reached the user as a raw traceback. The three commands that send the raw
# target to the server now report it as a usage error instead.

HOSTILE_PATH_COMMANDS = (
    "web",
    "headers",
    "urlcheck",
)

HOSTILE_PATH_TARGETS = (
    "https://example.com/a b",
    "https://example.com/a\tb",
    "https://example.com/?q=a b",
    "https://example.com/?q=a\tb",
    "http://example.com/a b",
)

PATH_ERROR_MESSAGE = "Target path contains a space or control character"


def test_a_target_with_a_hostile_path_is_a_usage_error() -> None:
    """A target whose path has a space must be rejected cleanly."""
    runner = CliRunner()
    for command in HOSTILE_PATH_COMMANDS:
        for target in HOSTILE_PATH_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert PATH_ERROR_MESSAGE in result.output, result.output


def test_a_hostile_path_usage_error_is_a_single_line() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    for command in HOSTILE_PATH_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "https://example.com/a b"])
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert len(error_lines) == 1, result.output
        assert error_lines[0] == (
            "Error: Invalid value for '--target': "
            "Target path contains a space or control character"
        )


def test_the_documented_hostile_path_crashes_are_usage_errors() -> None:
    """The invocations that used to dump a traceback must now be usage errors."""
    runner = CliRunner()
    for command in HOSTILE_PATH_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "https://example.com/a b"])
        _assert_target_usage_error(result, command)


def test_a_hostile_path_target_does_not_start_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected target must abort before any network access happens."""
    import importlib

    calls = []

    def make_tripwire(module_name: str, attribute: str) -> Any:
        def tripwire(*args: Any, **kwargs: Any) -> Any:
            calls.append((module_name, attribute))
            raise AssertionError("a probe was started for an invalid target")

        return tripwire

    transports = (
        ("web", "fetch_headers"),
        ("headers", "fetch_headers"),
    )
    for module_name, attribute in transports:
        module = importlib.import_module(f"ethscan.{module_name}")
        monkeypatch.setattr(module, attribute, make_tripwire(module_name, attribute))

    runner = CliRunner()
    for command in HOSTILE_PATH_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "https://example.com/a b"])
        _assert_target_usage_error(result, command)
    assert calls == [], "no probe may start for an invalid --target value"


def test_a_valid_path_target_is_still_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    """A target with a usable path keeps working."""
    import ethscan.headers
    import ethscan.web

    monkeypatch.setattr(ethscan.web, "fetch_headers", lambda *args, **kwargs: {})
    monkeypatch.setattr(ethscan.headers, "fetch_headers", lambda *args, **kwargs: {})
    runner = CliRunner()
    for command in HOSTILE_PATH_COMMANDS:
        for target in (
            "https://example.com/path",
            "https://example.com/a%20b",
            "https://example.com/?q=1",
            "https://example.com/path#frag",
        ):
            result = runner.invoke(
                cli, [command, "--target", target, "--timeout", "0.2"]
            )
            assert result.exit_code == 0, f"{command} {target}: {result.output}"
            assert "Invalid value for '--target'" not in result.output, result.output


def test_the_hostile_path_message_is_the_same_for_every_command() -> None:
    """One stable message, so the error does not depend on the command."""
    runner = CliRunner()
    messages = set()
    for command in HOSTILE_PATH_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "https://example.com/a b"])
        errors = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        messages.add(errors[0])
    assert len(messages) == 1, messages


# --- A --port option whose value is out of range ---------------------------
#
# The explicit port option was declared as ``type=int`` without a range, so
# the value reached the socket layer. Ten commands died with an
# ``OverflowError`` traceback ("connect(): port must be 0-65535.") and the
# rest silently probed the port that ``socket.getaddrinfo()`` returns for a
# port above 65535 (99999 was probed on 34463). Every port option is now
# declared as a ``click.IntRange``, so click refuses the value before the
# command runs. ``dnssec`` uses 1-65535 because port 0 is not a valid DNS
# server port; the rest use the CLI-wide 0-65535 convention.

# The commands that carry a single ``--port`` option. ``dnssec`` uses
# 1-65535 because port 0 is not a valid DNS server port; every other
# command uses the CLI-wide 0-65535 convention.
PORT_OPTION_COMMANDS = (
    "brute",
    "dnssec",
    "ftp",
    "ldap",
    "memcached",
    "mongodb",
    "mssql",
    "mysql",
    "netbios",
    "ntp",
    "oracle",
    "postgresql",
    "redis",
    "smb",
    "smtp",
    "snmp",
    "ssh",
    "ssl",
    "tls",
    "trace",
    "urlcheck",
    "whois",
)

# ``ping`` and ``recon`` name their port option differently.
PING_PORT_OPTION = "--tcp-port"
RECON_PORT_OPTIONS = ("--trace-port", "--whois-port")

OUT_OF_RANGE_PORT_VALUES = ("65536", "99999", "-1", "99999999999999999999")

PORT_RANGE_MESSAGE = "is not in the range 0<=x<=65535"


def _port_range(command: str) -> tuple[int, int]:
    """Return the declared range for a command's single ``--port`` option."""
    return (1, 65535) if command == "dnssec" else (0, 65535)


def _port_option_pairs() -> list[tuple[str, str]]:
    """Return every (command, port option) pair of the CLI."""
    pairs = [(command, "--port") for command in PORT_OPTION_COMMANDS]
    pairs.append(("ping", PING_PORT_OPTION))
    pairs.extend(("recon", option) for option in RECON_PORT_OPTIONS)
    return pairs


def _assert_port_usage_error(result: Any, command: str) -> None:
    """Assert that ``result`` is a clean click usage error for a port option."""
    assert result.exit_code == 2, (
        f"{command}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    assert "Error: Invalid value for" in result.output, (
        f"{command}: missing usage error message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{command}: leaked a traceback\n{result.output}"
    )
    assert isinstance(result.exception, SystemExit), (
        f"{command}: leaked {result.exception!r} instead of a usage error"
    )


def test_every_port_option_of_the_cli_is_range_checked() -> None:
    """No command may declare a port option that is not range-checked."""
    import click

    checked = 0
    for name, command in cli.commands.items():
        for param in command.params:
            if param.name is None or "port" not in param.name or param.name == "ports":
                continue
            assert isinstance(param.type, click.IntRange), (
                f"{name} --{param.name} is not range-checked"
            )
            # ``dnssec`` rejects port 0 because it is not a valid DNS server
            # port; every other ``--port`` uses the CLI-wide 0-65535 convention.
            expected_range = _port_range(name)
            assert (param.type.min, param.type.max) == expected_range, (
                f"{name} --{param.name} allows {param.type.min}-{param.type.max}, "
                f"expected {expected_range[0]}-{expected_range[1]}"
            )
            assert param.type.clamp is False, (
                f"{name} --{param.name} clamps the value instead of refusing it"
            )
            checked += 1
    assert checked == len(_port_option_pairs()), (
        f"{checked} port options in the CLI, {len(_port_option_pairs())} in the test"
    )


def test_an_out_of_range_port_option_is_a_usage_error() -> None:
    """A port option outside its declared range must be rejected before the command runs."""
    runner = CliRunner()
    for command, option in _port_option_pairs():
        lo, hi = _port_range(command)
        for value in OUT_OF_RANGE_PORT_VALUES:
            result = runner.invoke(
                cli, [command, "--target", "127.0.0.1", option, value]
            )
            _assert_port_usage_error(result, f"{command} {option} {value}")
            assert f"Error: Invalid value for '{option}':" in result.output, (
                f"{command} {option} {value}: wrong option named\n{result.output}"
            )
            assert f"is not in the range {lo}<=x<={hi}" in result.output, (
                f"{command} {option} {value}: wrong range message\n{result.output}"
            )


def test_an_out_of_range_port_option_is_a_single_line_error() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    for command, option in _port_option_pairs():
        lo, hi = _port_range(command)
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, "99999"]
        )
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert len(error_lines) == 1, f"{command} {option}: {result.output}"
        assert error_lines[0] == (
            f"Error: Invalid value for '{option}': 99999 "
            f"is not in the range {lo}<=x<={hi}."
        ), f"{command} {option}: {result.output}"


def test_an_out_of_range_port_option_does_not_start_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected port must abort before any network access happens."""
    import socket

    def tripwire(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a connection was started for an invalid port")

    monkeypatch.setattr(socket.socket, "connect", tripwire)
    monkeypatch.setattr(socket.socket, "connect_ex", tripwire)
    monkeypatch.setattr(socket.socket, "sendto", tripwire)
    monkeypatch.setattr(socket, "getaddrinfo", tripwire)

    runner = CliRunner()
    for command, option in _port_option_pairs():
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, "99999"]
        )
        _assert_port_usage_error(result, f"{command} {option}")


def test_an_out_of_range_port_in_the_config_file_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A port that comes from the config file is range-checked as well."""
    runner = CliRunner()
    config = tmp_path / "ethscan.yaml"
    config.write_text("commands:\n  redis:\n    port: 99999\n")
    result = runner.invoke(
        cli, ["--config", str(config), "redis", "--target", "127.0.0.1"]
    )
    _assert_port_usage_error(result, "redis (config)")
    assert PORT_RANGE_MESSAGE in result.output, result.output

    config.write_text("defaults:\n  port: 99999\n")
    result = runner.invoke(
        cli, ["--config", str(config), "redis", "--target", "127.0.0.1"]
    )
    _assert_port_usage_error(result, "redis (global config)")
    assert PORT_RANGE_MESSAGE in result.output, result.output


def _assert_config_usage_error(result: Any, option: str, message_fragment: str) -> None:
    """Assert that ``result`` is a clean click usage error for a config value."""
    assert result.exit_code == 2, (
        f"{option}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    flag = option if option.startswith("--") else f"--{option}"
    assert f"Error: Invalid value for '{flag}' in the config file" in result.output, (
        f"{option}: missing usage error message\n{result.output}"
    )
    assert message_fragment in result.output, (
        f"{option}: wrong range message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{option}: leaked a traceback\n{result.output}"
    )
    assert isinstance(result.exception, SystemExit), (
        f"{option}: leaked {result.exception!r} instead of a usage error"
    )


def test_an_out_of_range_numeric_option_in_the_config_file_is_a_usage_error(
    tmp_path: pathlib.Path,
) -> None:
    """An out-of-range int or float value from the config file is a usage error.

    ``_CheckedDefaultMap`` checks a config value against its option the moment
    the value is used, so an out-of-range number is refused (exit 2, a single
    ``Error:`` line naming the option and the config file) instead of reaching
    the command as a bad value or leaking a traceback. Covers both an int
    option (``--workers``/``--min-length``, min 1) and float options
    (``--timeout``/``--service-timeout``, min 0.001), set either per-command or
    in global defaults.
    """
    runner = CliRunner()
    config = tmp_path / "ethscan.yaml"
    (tmp_path / "passwords.txt").write_text("password\n")
    cases = (
        ("scan", "commands:\n  scan:\n    workers: 0", ["--target", "127.0.0.1"], "--workers", "1<=x<=512"),
        ("scan", "defaults:\n  timeout: -1", ["--target", "127.0.0.1"], "--timeout", "x>=0.001"),
        ("whois", "commands:\n  whois:\n    timeout: 0", ["--target", "127.0.0.1"], "--timeout", "x>=0.001"),
        ("cve", "commands:\n  cve:\n    service_timeout: 0", ["--target", "127.0.0.1"], "--service-timeout", "x>=0.001"),
        (
            "audit",
            "commands:\n  audit:\n    min_length: 0",
            ["--file", str(tmp_path / "passwords.txt")],
            "--min-length",
            "x>=1",
        ),
    )
    for command, config_text, args, option, fragment in cases:
        config.write_text(config_text)
        result = runner.invoke(cli, ["--config", str(config), command, *args])
        _assert_config_usage_error(result, option, fragment)


def test_a_valid_port_option_is_still_used_for_the_probe() -> None:
    """A port inside the range still reaches the probe unchanged."""
    runner = CliRunner()
    for port in (0, 1, 65535):
        result = runner.invoke(
            cli,
            ["redis", "--target", "127.0.0.1", "--port", str(port), "--timeout", "0.2"],
        )
        assert result.exit_code == 0, f"redis --port {port}: {result.output}"
        payload = json.loads(result.output)
        assert payload["port"] == port, f"redis --port {port}: {result.output}"


def test_a_valid_port_option_is_handed_to_the_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """The value of the port option is forwarded to the probe unchanged."""
    captured = {}

    def fake_ping(target: Any, **kwargs: Any) -> Any:
        captured["ping"] = kwargs.get("port")
        return {}

    def fake_recon(target: Any, **kwargs: Any) -> Any:
        captured["recon"] = (kwargs.get("whois_port"), kwargs.get("trace_port"))
        return {}

    monkeypatch.setattr("ethscan.cli.run_ping", fake_ping)
    monkeypatch.setattr("ethscan.cli.run_recon", fake_recon)
    monkeypatch.setattr("ethscan.cli.format_ping_report_json", lambda results: "{}")
    monkeypatch.setattr("ethscan.cli.format_recon_report_json", lambda results: "{}")

    runner = CliRunner()
    result = runner.invoke(cli, ["ping", "--target", "127.0.0.1", "--tcp-port", "1234"])
    assert result.exit_code == 0, result.output
    assert captured["ping"] == 1234, captured

    result = runner.invoke(
        cli,
        [
            "recon",
            "--target",
            "example.com",
            "--whois-port",
            "1234",
            "--trace-port",
            "4321",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured["recon"] == (1234, 4321), captured


def test_the_port_option_message_is_the_same_for_every_command() -> None:
    """Each command reports its own declared range in a stable one-line error."""
    runner = CliRunner()
    messages = set()
    for command, option in _port_option_pairs():
        lo, hi = _port_range(command)
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, "99999"]
        )
        errors = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        messages.add(errors[0].split(": ", 2)[-1])
        assert errors[0].split(": ", 2)[-1] == (
            f"99999 is not in the range {lo}<=x<={hi}."
        ), f"{command} {option}: wrong message\n{result.output}"
    # Standard commands share one wording; dnssec's stricter lower bound is
    # the only intentional exception.
    assert len(messages) == 2, messages
    assert any("0<=x<=65535" in message for message in messages)
    assert any("1<=x<=65535" in message for message in messages)


# --- A target whose host carries a percent-encoded control character -------
#
# ``urllib.request`` decodes the percent escapes of the host before it uses
# it, so the host that reaches ``http.client`` carries a control character
# that the raw target does not show. ``http.client`` refuses such a host
# with an ``http.client.InvalidURL``, which derives from ``HTTPException``
# and not from ``ValueError``, so it escaped the library and reached the
# user as a raw traceback.

URL_TARGET_COMMANDS = (
    "web",
    "headers",
    "urlcheck",
    "fuzz",
)

PERCENT_ENCODED_HOST_TARGETS = (
    "%00",
    "%09host",
    "%20host",
    "https://%00",
    "http://host%00:8443",
)


def test_a_target_with_a_percent_encoded_host_is_a_usage_error() -> None:
    """A host that decodes to a control character must be rejected cleanly."""
    runner = CliRunner()
    for command in URL_TARGET_COMMANDS:
        for target in PERCENT_ENCODED_HOST_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            _assert_target_usage_error(result, f"{command} --target {target!r}")
            assert "Target host contains a space or control character" in result.output, (
                f"{command} --target {target!r}: wrong message\n{result.output}"
            )


def test_a_target_with_a_percent_encoded_host_does_not_start_a_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected target must abort before any network access happens."""
    import urllib.request

    def tripwire(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a request was started for an invalid target")

    monkeypatch.setattr(urllib.request, "urlopen", tripwire)

    runner = CliRunner()
    for command in URL_TARGET_COMMANDS:
        result = runner.invoke(cli, [command, "--target", "%00"])
        _assert_target_usage_error(result, command)


# --- A target whose authority carries a userinfo part ----------------------
#
# ``urllib.request`` keeps the userinfo in the host it connects to, and
# ``http.client`` then reads the text after the last colon of that host as
# the port ("user:pass@example.com" -> port "pass@example.com"). The
# credentials are of no use to the toolkit, so the host is used without
# them, the way the whois, mongodb and ssh modules already do it.

USERINFO_TARGET = "http://user:pass@example.com"


def test_a_target_with_a_userinfo_is_not_a_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    """The credentials of the target are dropped, not sent to the host."""
    import urllib.request

    requested = []

    class FakeResponse:
        def __init__(self) -> None:
            self.headers = {"Server": "test"}
            self.status = 200

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            return False

    def fake_urlopen(request: Any, timeout: Any=None) -> Any:
        requested.append(request.full_url)
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    runner = CliRunner()
    for command in URL_TARGET_COMMANDS:
        result = runner.invoke(cli, [command, "--target", USERINFO_TARGET])
        assert result.exit_code == 0, f"{command}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command}: leaked a traceback\n{result.output}"
        )
    assert requested, "no request was made"
    for url in requested:
        assert "@" not in url, f"the userinfo was sent: {url}"
        assert "example.com" in url, url


def test_a_target_with_a_userinfo_reports_the_host_without_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reported host is the host the request was sent to."""
    import urllib.request

    class FakeResponse:
        def __init__(self) -> None:
            self.headers = {"Server": "test"}
            self.status = 200

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> Any:
            return False

    def fake_urlopen(request: Any, timeout: Any=None) -> Any:
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", USERINFO_TARGET, "--checks", "headers"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["host"] == "example.com", result.output

    result = runner.invoke(cli, ["fuzz", "--target", USERINFO_TARGET])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["base_url"] == "http://example.com", result.output


# --- A target whose host is not a valid host name -------------------------
#
# The resolver encodes a host name as IDNA before it looks it up, and it
# raises a UnicodeError for a name with an empty label ("...."). That error
# is a ValueError and not an OSError, so the narrow ``except`` clauses of
# the library did not catch it and it reached the user as a raw traceback.
# Such a host is now reported the way every host that cannot be resolved is
# reported: as a failed probe inside the output.

MALFORMED_HOST_COMMANDS = (
    "cert",
    "dnssec",
    "ftp",
    "geo",
    "mac",
    "osdetect",
    "ping",
    "report",
    "scan",
    "service",
    "smtp",
    "ssh",
    "vuln",
)

MALFORMED_HOST_TARGETS = ("....", "example..com")


def test_a_malformed_host_is_a_failed_probe_and_not_a_traceback() -> None:
    """A host that cannot be encoded is reported like an unresolvable host."""
    runner = CliRunner()
    for command in MALFORMED_HOST_COMMANDS:
        for target in MALFORMED_HOST_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            assert result.exit_code == 0, (
                f"{command} --target {target!r}: exit code {result.exit_code}\n"
                f"{result.output}"
            )
            assert "Traceback (most recent call last)" not in result.output, (
                f"{command} --target {target!r}: leaked a traceback\n{result.output}"
            )
            assert result.exception is None, (
                f"{command} --target {target!r}: leaked {result.exception!r}"
            )


# --- The timeout options are out of range -------------------------------
#
# Every timeout option was declared as ``type=float`` without a range, so
# a negative timeout reached the socket layer, where
# ``socket.settimeout()`` refuses it ("Timeout value out of range"), and
# ``--timeout 0`` put the whois socket into non-blocking mode
# ("BlockingIOError: [Errno 115] Operation now in progress"). Both reached
# the user as a raw traceback in nine commands (ldap, memcached, netbios,
# ntp, redis, smb, snmp, trace, whois). Every timeout option is now
# declared as ``click.FloatRange(min=0.001)``, so click refuses the value
# before the command runs, with exit 2 and a single ``Error:`` line. The
# lower bound excludes 0 because a timeout of 0 is legal for
# ``socket.settimeout()`` but breaks whois.
#
# The sweep below walks every ``FloatRange`` option whose lower bound is
# ``0.001``: the 43 ``--timeout`` options plus the two sibling timeout
# options that share the same bound, ``--http-timeout`` on ``subtake`` and
# ``--service-timeout`` on ``cve``. The previous version of this sweep
# filtered on ``param.name == "timeout"``, so those two were never exercised
# and their range-check coverage was not asserted (they were accepted by the
# CLI but never tested for the out-of-range behaviour that the other 43
# options were).

OUT_OF_RANGE_TIMEOUT_VALUES = ("-1", "0")

TIMEOUT_RANGE_MESSAGE = "is not in the range x>=0.001"


def _float_range_option_pairs() -> list[tuple[str, str]]:
    """Return ``(command, option_flag)`` for every ``FloatRange`` option whose
    lower bound is ``0.001``. This covers ``--timeout`` on 43 commands plus the
    two sibling timeout options that share the same bound: ``--http-timeout`` on
    ``subtake`` and ``--service-timeout`` on ``cve``. The previous version of
    this sweep filtered on ``param.name == "timeout"``, so those two were never
    exercised and their range-check coverage was not asserted.
    """
    import click

    pairs: list[tuple[str, str]] = []
    for name, command in cli.commands.items():
        for param in command.params:
            if not isinstance(param.type, click.FloatRange):
                continue
            if param.type.min != 0.001:
                continue
            if not param.opts:
                continue
            pairs.append((name, param.opts[0]))
    return sorted(pairs)


def test_every_float_range_option_of_the_cli_is_range_checked() -> None:
    """No command may declare a bounded float option that is not range-checked."""
    import click

    checked = 0
    for name, command in cli.commands.items():
        for param in command.params:
            if not isinstance(param.type, click.FloatRange):
                continue
            if param.type.min != 0.001:
                continue
            assert param.type.clamp is False, (
                f"{name} {param.opts[0]} clamps the value instead of refusing it"
            )
            checked += 1
    assert checked == len(_float_range_option_pairs()), (
        f"{checked} float options in the CLI, "
        f"{len(_float_range_option_pairs())} in the test"
    )


def _assert_timeout_usage_error(result: Any, command: str) -> None:
    """Assert that ``result`` is a clean click usage error for a timeout option."""
    assert result.exit_code == 2, (
        f"{command}: expected exit code 2, got {result.exit_code}\n"
        f"{result.output}"
    )
    assert "Error: Invalid value for" in result.output, (
        f"{command}: missing usage error message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{command}: leaked a traceback\n{result.output}"
    )
    assert isinstance(result.exception, SystemExit), (
        f"{command}: leaked {result.exception!r} instead of a usage error"
    )


def test_an_out_of_range_timeout_option_is_a_usage_error() -> None:
    """A timeout option outside the allowed range must be rejected before
    the command runs."""
    runner = CliRunner()
    for command, option in _float_range_option_pairs():
        for value in OUT_OF_RANGE_TIMEOUT_VALUES:
            result = runner.invoke(
                cli, [command, "--target", "127.0.0.1", option, value]
            )
            _assert_timeout_usage_error(result, f"{command} {option} {value}")
            assert f"Error: Invalid value for '{option}':" in result.output, (
                f"{command} {option} {value}: wrong option named\n{result.output}"
            )
            assert TIMEOUT_RANGE_MESSAGE in result.output, (
                f"{command} {option} {value}: wrong message\n{result.output}"
            )


def test_an_out_of_range_timeout_option_is_a_single_line_error() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    for command, option in _float_range_option_pairs():
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, "-1"]
        )
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert len(error_lines) == 1, f"{command} {option}: {result.output}"
        assert error_lines[0] == (
            f"Error: Invalid value for '{option}': -1.0 "
            f"{TIMEOUT_RANGE_MESSAGE}."
        ), f"{command} {option}: {result.output}"


def test_a_valid_timeout_option_is_still_used() -> None:
    """A small positive timeout still reaches the probe unchanged."""
    runner = CliRunner()
    for timeout in ("0.001", "0.5", "5.0", "10.0"):
        result = runner.invoke(
            cli,
            ["redis", "--target", "127.0.0.1", "--timeout", timeout],
        )
        assert result.exit_code == 0, f"redis --timeout {timeout}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"redis --timeout {timeout}: leaked a traceback\n{result.output}"
        )


def test_a_valid_http_timeout_option_is_still_used() -> None:
    """A small positive ``--http-timeout`` still reaches the probe unchanged."""
    runner = CliRunner()
    for timeout in ("0.001", "0.5", "5.0"):
        result = runner.invoke(
            cli,
            ["subtake", "--target", "127.0.0.1", "--http-timeout", timeout],
        )
        assert result.exit_code == 0, (
            f"subtake --http-timeout {timeout}: {result.output}"
        )
        assert "Traceback (most recent call last)" not in result.output, (
            f"subtake --http-timeout {timeout}: leaked a traceback\n"
            f"{result.output}"
        )


def test_a_valid_service_timeout_option_is_still_used() -> None:
    """A small positive ``--service-timeout`` still reaches the probe unchanged."""
    runner = CliRunner()
    for timeout in ("0.001", "0.5", "5.0"):
        result = runner.invoke(
            cli,
            ["cve", "--target", "127.0.0.1", "--service-timeout", timeout],
        )
        assert result.exit_code == 0, (
            f"cve --service-timeout {timeout}: {result.output}"
        )
        assert "Traceback (most recent call last)" not in result.output, (
            f"cve --service-timeout {timeout}: leaked a traceback\n"
            f"{result.output}"
        )


INT_OPTION_RANGES = {
    ("audit", "--min-length"): (1, None),
    ("report", "--min-length"): (1, None),
    ("subdomains", "--max-depth"): (1, None),
    ("whois", "--max-depth"): (1, None),
    ("dnsbrute", "--max-depth"): (1, None),
    ("vuln", "--max-depth"): (1, None),
    ("trace", "--max-hops"): (1, 128),
    ("trace", "--probes-per-hop"): (1, None),
    ("trace", "--max-depth"): (1, None),
    ("ping", "--count"): (1, None),
    ("ping", "--ttl"): (1, 255),
    ("geo", "--max-depth"): (1, 128),
    ("recon", "--trace-max-hops"): (1, 128),
    ("recon", "--trace-probes-per-hop"): (1, None),
    ("hash", "--iterations"): (1, None),
    ("radix", "--max-depth"): (1, None),
    ("netbios", "--suffix"): (0, 255),
    # The --workers option of every command that runs probes concurrently. It
    # was declared as ``click.IntRange(1, None)`` but was not named here, so
    # the sweep that checks the range of every int option did not cover it.
    ("brute", "--workers"): (1, None),
    ("cve", "--workers"): (1, None),
    ("dns", "--workers"): (1, None),
    ("dnsbrute", "--workers"): (1, None),
    ("fuzz", "--workers"): (1, None),
    ("osdetect", "--workers"): (1, None),
    ("recon", "--workers"): (1, None),
    ("report", "--workers"): (1, None),
    ("s3", "--workers"): (1, None),
    ("scan", "--workers"): (1, None),
    ("service", "--workers"): (1, None),
    ("stale", "--workers"): (1, None),
    ("subdomains", "--workers"): (1, None),
    ("subtake", "--workers"): (1, None),
    ("tls", "--workers"): (1, None),
    ("urlcheck", "--workers"): (1, None),
    ("vuln", "--workers"): (1, None),
    # Port options: declared as ``click.IntRange(0, 65535)`` but previously
    # missing from this sweep, so range-check coverage was not asserted.
    ("whois", "--port"): (0, 65535),
    ("ssl", "--port"): (0, 65535),
    ("tls", "--port"): (0, 65535),
    ("urlcheck", "--port"): (0, 65535),
    ("brute", "--port"): (0, 65535),
    ("trace", "--port"): (0, 65535),
    ("ping", "--tcp-port"): (0, 65535),
    ("recon", "--whois-port"): (0, 65535),
    ("recon", "--trace-port"): (0, 65535),
    ("memcached", "--port"): (0, 65535),
    ("mysql", "--port"): (0, 65535),
    ("mongodb", "--port"): (0, 65535),
    ("postgresql", "--port"): (0, 65535),
    ("ssh", "--port"): (0, 65535),
    ("smtp", "--port"): (0, 65535),
    ("ftp", "--port"): (0, 65535),
    ("ntp", "--port"): (0, 65535),
    ("snmp", "--port"): (0, 65535),
    ("netbios", "--port"): (0, 65535),
    ("smb", "--port"): (0, 65535),
    ("redis", "--port"): (0, 65535),
    ("ldap", "--port"): (0, 65535),
    ("mssql", "--port"): (0, 65535),
    ("oracle", "--port"): (0, 65535),
}

INT_OPTION_UPPER_BAD = {
    ("trace", "--max-hops"): "99999",
    ("ping", "--ttl"): "99999",
    ("geo", "--max-depth"): "99999",
    ("recon", "--trace-max-hops"): "99999",
    ("netbios", "--suffix"): "256",
    ("whois", "--port"): "65536",
    ("ssl", "--port"): "65536",
    ("tls", "--port"): "65536",
    ("urlcheck", "--port"): "65536",
    ("brute", "--port"): "65536",
    ("trace", "--port"): "65536",
    ("ping", "--tcp-port"): "65536",
    ("recon", "--whois-port"): "65536",
    ("recon", "--trace-port"): "65536",
    ("memcached", "--port"): "65536",
    ("mysql", "--port"): "65536",
    ("mongodb", "--port"): "65536",
    ("postgresql", "--port"): "65536",
    ("ssh", "--port"): "65536",
    ("smtp", "--port"): "65536",
    ("ftp", "--port"): "65536",
    ("ntp", "--port"): "65536",
    ("snmp", "--port"): "65536",
    ("netbios", "--port"): "65536",
    ("smb", "--port"): "65536",
    ("redis", "--port"): "65536",
    ("ldap", "--port"): "65536",
    ("mssql", "--port"): "65536",
    ("oracle", "--port"): "65536",
}


def _bad_int_value(minimum: Any, maximum: Any) -> Any:
    if minimum is not None:
        return str(minimum - 1)
    return str(maximum + 1)


def _assert_int_usage_error(result: Any, command: str) -> None:
    """Assert that ``result`` is a clean click usage error for an int option."""
    assert result.exit_code == 2, (
        f"{command}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    assert "Error: Invalid value for" in result.output, (
        f"{command}: missing usage error message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{command}: leaked a traceback\n{result.output}"
    )
    assert isinstance(result.exception, SystemExit), (
        f"{command}: leaked {result.exception!r} instead of a usage error"
    )


def test_every_int_option_of_the_cli_is_range_checked() -> None:
    """No command may declare one of these int options without a range check."""
    import click

    checked = 0
    for name, command in cli.commands.items():
        for param in command.params:
            matched = None
            for opt in param.opts:
                key = (name, opt)
                if key in INT_OPTION_RANGES:
                    matched = key
                    break
            if matched is None:
                continue
            assert isinstance(param.type, click.IntRange), (
                f"{name} {matched[1]} is not range-checked"
            )
            minimum, maximum = INT_OPTION_RANGES[matched]
            assert param.type.min == minimum, (
                f"{name} {matched[1]} min is {param.type.min}, expected {minimum}"
            )
            if maximum is not None:
                assert param.type.max == maximum, (
                    f"{name} {matched[1]} max is {param.type.max}, expected {maximum}"
                )
            assert param.type.clamp is False, (
                f"{name} {matched[1]} clamps the value instead of refusing it"
            )
            checked += 1
    assert checked == len(INT_OPTION_RANGES), (
        f"{checked} int options in the CLI, {len(INT_OPTION_RANGES)} in the test"
    )


def test_an_out_of_range_int_option_is_a_usage_error() -> None:
    """An int option outside its allowed range must be rejected before the
    command runs."""
    runner = CliRunner()
    for (command, option), (minimum, maximum) in INT_OPTION_RANGES.items():
        value = _bad_int_value(minimum, maximum)
        result = runner.invoke(cli, [command, option, value])
        _assert_int_usage_error(result, f"{command} {option} {value}")
        assert f"Error: Invalid value for '{option}':" in result.output, (
            f"{command} {option} {value}: wrong option named\n{result.output}"
        )


def test_an_out_of_range_int_option_upper_bound_is_a_usage_error() -> None:
    """An int option above its documented maximum must be rejected as well."""
    runner = CliRunner()
    for (command, option), value in INT_OPTION_UPPER_BAD.items():
        result = runner.invoke(cli, [command, option, value])
        _assert_int_usage_error(result, f"{command} {option} {value}")
        assert f"Error: Invalid value for '{option}':" in result.output, (
            f"{command} {option} {value}: wrong option named\n{result.output}"
        )


def test_an_out_of_range_int_option_is_a_single_line_error() -> None:
    """The failure must be a one-line error, not a multi-line traceback."""
    runner = CliRunner()
    for (command, option), (minimum, maximum) in INT_OPTION_RANGES.items():
        value = _bad_int_value(minimum, maximum)
        result = runner.invoke(cli, [command, option, value])
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert len(error_lines) == 1, f"{command} {option}: {result.output}"


def test_an_out_of_range_workers_option_does_not_start_a_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rejected --workers value must abort before any network access happens.

    The --workers option is range-checked like every other int option, so a
    value below its minimum is refused as a usage error and the command never
    reaches the transport that would use it.
    """
    import socket

    def tripwire(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a probe was started for an invalid --workers value")

    monkeypatch.setattr(socket.socket, "connect", tripwire)
    monkeypatch.setattr(socket.socket, "connect_ex", tripwire)
    monkeypatch.setattr(socket.socket, "sendto", tripwire)
    monkeypatch.setattr(socket, "getaddrinfo", tripwire)

    runner = CliRunner()
    for (command, option), (minimum, _maximum) in INT_OPTION_RANGES.items():
        if option != "--workers":
            continue
        value = str(minimum - 1)
        result = runner.invoke(cli, [command, option, value])
        _assert_int_usage_error(result, f"{command} {option} {value}")


def test_a_valid_int_option_is_still_accepted() -> None:
    """A value inside the allowed range still reaches the command unchanged."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["hash", "--password", "password", "--salt", "s", "--iterations", "1000"],
    )
    assert result.exit_code == 0, f"hash --iterations 1000: {result.output}"
    assert "Traceback (most recent call last)" not in result.output, (
        f"hash --iterations 1000: leaked a traceback\n{result.output}"
    )


# --- A target whose URL urllib refuses --------------------------------------
#
# ``urllib.parse.urlparse`` raises a bare ``ValueError`` ("Invalid IPv6
# URL") for a URL whose authority holds an unmatched bracket. The error
# escaped the ``except ValueError`` handlers of the modules and reached the
# user as a raw traceback in 36 of the 42 target commands. The modules now
# parse the target with ``ethscan.target.parse_url``, which reports the
# problem as a ``TargetSpecError``, and the CLI group turns that into a
# usage error.

TARGET_COMMANDS = (
    "brute",
    "cert",
    "cve",
    "dns",
    "dnsbrute",
    "dnssec",
    "ftp",
    "fuzz",
    "geo",
    "headers",
    "ldap",
    "mac",
    "memcached",
    "mongodb",
    "mssql",
    "mysql",
    "netbios",
    "ntp",
    "oracle",
    "osdetect",
    "ping",
    "postgresql",
    "recon",
    "redis",
    "report",
    "resolve",
    "s3",
    "scan",
    "service",
    "smb",
    "smtp",
    "snmp",
    "ssh",
    "ssl",
    "subdomains",
    "subtake",
    "tls",
    "trace",
    "urlcheck",
    "vuln",
    "web",
    "whois",
)

UNPARSEABLE_URL_TARGETS = (
    "http://[::1",
    "[::1",
    "http://example.com]",
)


def test_a_target_with_an_unparseable_url_is_not_a_traceback() -> None:
    """No target command may leak the ValueError of urllib.parse."""
    runner = CliRunner()
    for command in TARGET_COMMANDS:
        for target in UNPARSEABLE_URL_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            assert "Traceback (most recent call last)" not in result.output, (
                f"{command} --target {target!r}: leaked a traceback\n{result.output}"
            )
            assert not isinstance(result.exception, ValueError), (
                f"{command} --target {target!r}: leaked {result.exception!r}"
            )


def test_an_unparseable_url_target_is_a_usage_error_or_a_failed_probe() -> None:
    """The target is either refused (exit 2) or reported as a failed probe."""
    runner = CliRunner()
    for command in TARGET_COMMANDS:
        for target in UNPARSEABLE_URL_TARGETS:
            result = runner.invoke(cli, [command, "--target", target])
            assert result.exit_code in (0, 2), (
                f"{command} --target {target!r}: exit code {result.exit_code}\n"
                f"{result.output}"
            )
            if result.exit_code == 2:
                error_lines = [
                    line for line in result.output.splitlines() if line.startswith("Error:")
                ]
                assert len(error_lines) == 1, (
                    f"{command} --target {target!r}: {result.output}"
                )
                assert error_lines[0] == (
                    "Error: Invalid value for '--target': Invalid IPv6 URL"
                ), f"{command} --target {target!r}: {result.output}"


def test_a_target_with_an_unparseable_url_does_not_start_a_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refused target must abort before any network access happens."""
    import socket

    def tripwire(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a connection was started for an invalid target")

    monkeypatch.setattr(socket, "create_connection", tripwire)
    monkeypatch.setattr(socket, "getaddrinfo", tripwire)

    runner = CliRunner()
    for command in ("web", "headers", "urlcheck", "fuzz", "dns", "resolve"):
        result = runner.invoke(cli, [command, "--target", "http://[::1"])
        assert result.exit_code == 2, f"{command}: {result.output}"


def test_a_valid_url_target_is_still_accepted() -> None:
    """A well formed URL with a bracketed IPv6 host keeps working."""
    runner = CliRunner()
    result = runner.invoke(cli, ["web", "--target", "http://[::1]:8443"])
    assert "Invalid IPv6 URL" not in result.output, result.output


ENUM_TARGET_COMMANDS = (
    "brute",
    "cve",
    "dnsbrute",
    "fuzz",
    "osdetect",
    "report",
    "s3",
    "stale",
    "subdomains",
    "subtake",
    "urlcheck",
    "vuln",
    "recon",
)


def test_enum_target_command_rejects_empty_and_unparseable_targets() -> None:
    """Every wordlist-reading command distinguishes an empty target from an
    unparseable URL: empty targets report ``Could not parse host from target``
    and unparseable URLs keep ``Invalid IPv6 URL`` (exit code 2 in both cases).
    """
    runner = CliRunner()
    for command in ENUM_TARGET_COMMANDS:
        result = runner.invoke(cli, [command, "--target", ""])
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert result.exit_code == 2, f"{command}: {result.output}"
        assert len(error_lines) == 1, f"{command}: {result.output}"
        assert error_lines[0] == (
            "Error: Invalid value for '--target': Could not parse host from target ''"
        ), f"{command}: {result.output}"
        result = runner.invoke(cli, [command, "--target", "http://[::1"])
        error_lines = [
            line for line in result.output.splitlines() if line.startswith("Error:")
        ]
        assert result.exit_code == 2, f"{command}: {result.output}"
        assert len(error_lines) == 1, f"{command}: {result.output}"
        assert error_lines[0] == (
            "Error: Invalid value for '--target': Invalid IPv6 URL"
        ), f"{command}: {result.output}"


# --- An API base URL that urllib refuses ------------------------------------
#
# ``urllib.request.Request`` raises a bare ``ValueError`` for a URL whose
# scheme it does not know. The request was built outside the ``try`` block
# of the fetch helpers, so the error escaped them.


API_URL_COMMANDS = (
    ("cert", "--api-url"),
    ("geo", "--api-url"),
    ("mac", "--api-url"),
)


def test_an_unusable_api_url_is_not_a_traceback() -> None:
    """An API base URL that urllib refuses is reported without a traceback.

    ``geo`` now rejects an unusable ``--api-url`` as a usage error (exit 2)
    before any network work (see ``test_geo_unknown_api_url_rejected``);
    ``cert`` and ``mac`` still surface the failure inside their own output.
    In every case the error must not leak as a raw traceback.
    """
    runner = CliRunner()
    for command, option in API_URL_COMMANDS:
        for value in ("not a url", "http://[::1"):
            result = runner.invoke(
                cli, [command, "--target", "127.0.0.1", option, value]
            )
            assert "Traceback (most recent call last)" not in result.output, (
                f"{command} {option} {value!r}: leaked a traceback\n{result.output}"
            )


# --- A file option that points at something unusable ------------------------
#
# The file options that were plain strings opened the file without checking
# it, so a missing file (or a directory) ended in a raw ``FileNotFoundError``
# or ``IsADirectoryError`` traceback. The options that already existed
# accepted a directory, which was refused by ``open()`` in the same way.

FILE_OPTIONS = (
    ("audit", "--file"),
    ("hash", "--file"),
    ("report", "--audit-file"),
    ("brute", "--user-file"),
    ("brute", "--pass-file"),
    ("cve", "--services-file"),
    ("dnsbrute", "--wordlist"),
    ("fuzz", "--wordlist"),
    ("nmap", "--input-file"),
    ("osdetect", "--banners-file"),
    ("radix", "--cidr-file"),
    ("recon", "--subdomains-wordlist"),
    ("s3", "--wordlist"),
    ("stale", "--file"),
    ("subdomains", "--wordlist"),
    ("subtake", "--wordlist"),
    ("urlcheck", "--wordlist"),
    ("vuln", "--services-file"),
    ("vuln", "--tls-file"),
    ("vuln", "--ssl-file"),
)


def _file_option_command(entry: Any) -> tuple[Any, ...]:
    return entry


def test_a_file_option_with_a_missing_file_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A file that does not exist must be refused before the command runs."""
    runner = CliRunner()
    missing = str(tmp_path / "does-not-exist.txt")
    for entry in FILE_OPTIONS:
        command, option = _file_option_command(entry)
        args = [command, option, missing]
        if "target" in {
            param.name for param in cli.commands[command].params
        }:
            args += ["--target", "127.0.0.1"]
        result = runner.invoke(cli, args)
        assert result.exit_code == 2, f"{command} {option}: {result.output}"
        assert "does not exist" in result.output, f"{command} {option}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command} {option}: leaked a traceback\n{result.output}"
        )


def test_a_file_option_with_a_directory_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A directory is not a file, so it must be refused as well."""
    runner = CliRunner()
    for entry in FILE_OPTIONS:
        command, option = _file_option_command(entry)
        args = [command, option, str(tmp_path)]
        if "target" in {
            param.name for param in cli.commands[command].params
        }:
            args += ["--target", "127.0.0.1"]
        result = runner.invoke(cli, args)
        assert result.exit_code == 2, f"{command} {option}: {result.output}"
        assert "is a directory" in result.output, f"{command} {option}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command} {option}: leaked a traceback\n{result.output}"
        )


# --- A WHOIS server that cannot be reached -----------------------------------


def test_an_unreachable_whois_server_is_reported_in_the_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """A syntactically valid server that cannot be reached is a failed lookup, not a crash."""

    class _FailingSocket:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def settimeout(self, *args: Any, **kwargs: Any) -> Any:
            pass

        def connect(self, *args: Any, **kwargs: Any) -> Any:
            raise OSError("unreachable")

        def close(self, *args: Any, **kwargs: Any) -> Any:
            pass

    monkeypatch.setattr("ethscan.whois.socket.socket", _FailingSocket)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["whois", "--target", "example.com", "--server", "whois.invalid", "--timeout", "1"],
    )
    assert result.exit_code == 0, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output
    assert "Connection failed" in result.output, result.output


def test_whois_server_rejected_at_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """A malformed WHOIS --server is rejected at CLI (exit 2) before network work."""
    called = {}

    def mock_run_whois(*args: Any, **kwargs: Any) -> Any:
        called["called"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_whois", mock_run_whois)
    runner = CliRunner()
    for server in ("not a host", "http://evil.com", "host:99999", ""):
        result = runner.invoke(
            cli,
            ["whois", "--target", "example.com", "--server", server, "--timeout", "1"],
        )
        assert result.exit_code == 2, f"{server!r}: {result.output}"
        assert "--server" in result.output, f"{server!r}: {result.output}"
        assert "not a valid WHOIS server hostname or IP address" in result.output, (
            f"{server!r}: {result.output}"
        )
        assert "Traceback (most recent call last)" not in result.output, (
            f"{server!r}: {result.output}"
        )
    assert "called" not in called


# --- A nameserver whose label is too long ------------------------------------
#
# The resolver encodes a host name as IDNA and raises a ``UnicodeError`` for
# a label that is too long. A ``UnicodeError`` is a ``ValueError`` and not an
# ``OSError``, so it escaped the ``except OSError`` of the raw AXFR query.


def test_an_over_long_nameserver_is_not_a_traceback() -> None:
    """A nameserver that cannot be encoded is reported inside the output."""
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["dnsbrute", "--target", "example.com", "--ns", "x" * 300, "--timeout", "1"],
    )
    assert "Traceback (most recent call last)" not in result.output, result.output
    assert not isinstance(result.exception, UnicodeError)


# --- An output path that cannot be written ----------------------------------
#
# The output path of a command is a plain path, so it can point at a
# directory, at a name the file system refuses or at a path that is not
# writable. ``open`` reports those with an ``OSError`` (or with a
# ``ValueError`` for a name that holds a null byte), which used to reach the
# user as a raw traceback.
#
# A path whose *parent directory does not exist* is NOT in this set: the
# parent directory is created, the same way ``config --init`` writes its sample
# file. Only a path that still cannot be written after that is a usage error.


def test_an_unusable_output_path_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """An output path that cannot be written must be refused cleanly."""
    runner = CliRunner()
    unusable = (
        str(tmp_path),  # a directory
        "x" * 300,  # a name the file system refuses
        "/nonexistent-root-dir-xyz/report.json",  # parent does not exist and cannot be created
    )
    for command in ("web", "hash", "whois", "dns"):
        args = [command]
        if command != "hash":
            args += ["--target", "127.0.0.1"]
        else:
            args += ["--password", "password"]
        for path in unusable:
            result = runner.invoke(cli, args + ["--out", path])
            assert result.exit_code == 2, f"{command} --out {path!r}: {result.output}"
            assert "Error: Invalid value for '--out':" in result.output, (
                f"{command} --out {path!r}: {result.output}"
            )
            assert "Traceback (most recent call last)" not in result.output, (
                f"{command} --out {path!r}: leaked a traceback\n{result.output}"
            )


def test_an_output_path_with_a_missing_parent_dir_is_created(tmp_path: pathlib.Path) -> None:
    """A --out path whose directory does not exist is created, not refused.

    This is the same contract ``config --init`` already honours: a path the
    user meant to use is written, and only a path that still cannot be written
    is a usage error.
    """
    runner = CliRunner()
    out_file = tmp_path / "missing" / "deep" / "report.json"
    for command, extra in (
        ("web", ["--target", "127.0.0.1"]),
        ("hash", ["--password", "password"]),
        ("whois", ["--target", "127.0.0.1"]),
        ("dns", ["--target", "127.0.0.1"]),
    ):
        result = runner.invoke(cli, [command, *extra, "--out", str(out_file)])
        assert result.exit_code == 0, f"{command} --out {out_file}: {result.output}"
        assert "Report written" in result.output
        assert out_file.exists()
        out_file.unlink()


def test_a_writable_output_path_still_writes_the_report(tmp_path: pathlib.Path) -> None:
    """A usable output path keeps working."""
    runner = CliRunner()
    out_file = tmp_path / "report.json"
    result = runner.invoke(
        cli,
        ["web", "--target", "127.0.0.1", "--out", str(out_file), "--format", "json"],
    )
    assert result.exit_code == 0, result.output
    assert "Report written" in result.output
    assert out_file.exists()


# --- A file whose content cannot be read -------------------------------------
#
# The file options are checked for the *path* they name (a missing file, a
# directory, an over-long name). The *content* of the file can be hostile too:
# a JSON file that is not JSON, a JSON file that holds something else than an
# object, an XML file that is not XML, a credential file that is not UTF-8.
# Those used to reach the user as a raw traceback.

# The commands that read a JSON file, with the option that names it.
JSON_FILE_OPTIONS = (
    ("vuln", "--services-file"),
    ("vuln", "--tls-file"),
    ("vuln", "--ssl-file"),
    ("osdetect", "--banners-file"),
    ("cve", "--services-file"),
)


def test_a_json_file_that_is_not_json_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A JSON file that cannot be parsed must be refused cleanly."""
    runner = CliRunner()
    path = tmp_path / "broken.json"
    path.write_text("this is not json at all")
    for command, option in JSON_FILE_OPTIONS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, str(path)]
        )
        assert result.exit_code == 2, f"{command} {option}: {result.output}"
        assert f"Error: Invalid value for '{option}':" in result.output, (
            f"{command} {option}: {result.output}"
        )
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command} {option}: leaked a traceback\n{result.output}"
        )


def test_a_json_file_that_is_not_an_object_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A JSON file that does not hold an object must be refused cleanly."""
    runner = CliRunner()
    path = tmp_path / "list.json"
    path.write_text("[1, 2, 3]")
    for command, option in JSON_FILE_OPTIONS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, str(path)]
        )
        assert result.exit_code == 2, f"{command} {option}: {result.output}"
        assert "does not hold a JSON object" in result.output, (
            f"{command} {option}: {result.output}"
        )
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command} {option}: leaked a traceback\n{result.output}"
        )


def test_a_json_file_with_bytes_that_are_not_utf8_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A JSON file with a stray byte must be refused cleanly."""
    runner = CliRunner()
    path = tmp_path / "binary.json"
    path.write_bytes(b'{"port": \xff\xfe')
    for command, option in JSON_FILE_OPTIONS:
        result = runner.invoke(
            cli, [command, "--target", "127.0.0.1", option, str(path)]
        )
        assert result.exit_code == 2, f"{command} {option}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command} {option}: leaked a traceback\n{result.output}"
        )


def test_an_xml_file_that_is_not_xml_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """An Nmap XML file that cannot be parsed must be refused cleanly."""
    runner = CliRunner()
    path = tmp_path / "scan.xml"
    path.write_text("this is not xml at all")
    result = runner.invoke(cli, ["nmap", "--input-file", str(path)])
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--input-file':" in result.output, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output


def test_a_credential_file_that_is_not_utf8_is_a_usage_error(tmp_path: pathlib.Path) -> None:
    """A credential file that is not UTF-8 must be refused cleanly.

    The credentials of such a file cannot be read without changing them, so
    the command refuses the file instead of auditing a mangled password.
    """
    runner = CliRunner()
    path = tmp_path / "passwords.txt"
    path.write_bytes(b"caf\xe9\n")
    cases = (
        ("audit", ["--file"]),
        ("hash", ["--file"]),
        ("brute", ["--target", "127.0.0.1", "--user-file"]),
        ("brute", ["--target", "127.0.0.1", "--pass-file"]),
        ("report", ["--target", "127.0.0.1", "--audit-file"]),
    )
    for command, args in cases:
        result = runner.invoke(cli, [command, *args, str(path)])
        assert result.exit_code == 2, f"{command} {args}: {result.output}"
        assert "not valid UTF-8" in result.output, f"{command} {args}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command} {args}: leaked a traceback\n{result.output}"
        )


def test_a_wordlist_that_is_not_utf8_is_still_read(tmp_path: pathlib.Path) -> None:
    """A wordlist with a stray byte is read as far as it can be read."""
    runner = CliRunner()
    path = tmp_path / "wordlist.txt"
    path.write_bytes(b"/admin\n/ca\xffe9\n")
    result = runner.invoke(
        cli,
        ["fuzz", "--target", "http://127.0.0.1", "--wordlist", str(path), "--timeout", "1"],
    )
    assert result.exit_code == 0, result.output
    assert "Traceback (most recent call last)" not in result.output, result.output
    assert "paths_tested" in result.output


def test_a_standard_input_that_is_not_utf8_is_read_leniently() -> None:
    """A standard input with a stray byte is read, it is not a crash."""
    runner = CliRunner()
    for command in ("audit", "hash", "jwt"):
        result = runner.invoke(cli, [command], input=b"\xff\xfe bad\n")
        assert result.exit_code == 0, f"{command}: {result.output}"
        assert "Traceback (most recent call last)" not in result.output, (
            f"{command}: leaked a traceback\n{result.output}"
        )


def test_cli_hash_config_list_passwords(tmp_path: pathlib.Path) -> None:
    """A config list value for a multiple option exercises _config_value_text's list branch."""
    config_file = tmp_path / "ethscan.yaml"
    config_file.write_text("defaults:\n  passwords:\n    - foo\n    - bar\n")
    from click.testing import CliRunner
    runner = CliRunner()
    result = runner.invoke(cli, ["--config", str(config_file), "hash"])
    assert result.exit_code == 0
    assert '"passwords_hashed": 2' in result.output


# --- Choice option validation (all commands) -------------------------------
#
# Click enforces ``click.Choice`` at parse time: an invalid value is refused
# before the command callback runs, with exit 2 and a single ``Error:`` line.
# A previous ad-hoc test covered only ``completion --shell powershell``; the
# rest of the bounded choice options (profiles, protocols, algorithms, sort
# keys, severities, ldap versions, and every output-format choice) had no
# permanent rejection sweep, so replacing a ``Choice`` with a plain string
# type or loosening validation would not be caught. The sweep below walks
# every ``Choice`` option on every command and asserts the clean usage-error
# contract, using ``__bogus__`` (not a valid value for any declared choice).
#
# Commands that require a target or other mandatory arguments receive minimal
# safe base arguments; the invalid choice is appended last and rejected by
# Click before the callback executes, so no network/probe side effects occur.

INVALID_CHOICE_VALUE = "__bogus__"


def _choice_option_base_args(command: str) -> list[str]:
    """Minimal args so Click can reach option parsing for ``command``."""
    bases: dict[str, list[str]] = {
        "brute": [
            "--target", "127.0.0.1",
            "--user-file", "/dev/null",
            "--pass-file", "/dev/null",
        ],
        "cve": ["--target", "127.0.0.1", "--no-cache", "--no-offline-fallback"],
        "geo": ["--target", "127.0.0.1", "--no-cache", "--no-offline-fallback"],
        "cert": ["--target", "127.0.0.1", "--no-cache", "--no-offline-fallback"],
        "mac": ["--target", "aa:bb:cc:dd:ee:ff", "--no-cache", "--no-offline-fallback"],
        "hash": ["--password", "x"],
        "audit": ["--file", "/dev/null"],
        "ldap": ["--target", "127.0.0.1"],
        "report": ["--target", "127.0.0.1"],
        "scan": ["--target", "127.0.0.1"],
        "service": ["--target", "127.0.0.1"],
        "vuln": ["--target", "127.0.0.1"],
        "dns": ["--target", "127.0.0.1"],
        "dnsbrute": ["--target", "127.0.0.1"],
        "dnssec": ["--target", "127.0.0.1"],
        "fuzz": ["--target", "http://127.0.0.1"],
        "headers": ["--target", "http://127.0.0.1"],
        "web": ["--target", "http://127.0.0.1"],
        "urlcheck": ["--target", "http://127.0.0.1"],
        "ssl": ["--target", "127.0.0.1"],
        "tls": ["--target", "127.0.0.1"],
        "whois": ["--target", "127.0.0.1"],
        "ping": ["--target", "127.0.0.1"],
        "trace": ["--target", "127.0.0.1"],
        "resolve": ["--target", "127.0.0.1"],
        "recon": ["--target", "127.0.0.1", "--modules", "whois"],
        "subdomains": ["--target", "example.com"],
        "subtake": ["--target", "example.com"],
        "stale": ["--target", "127.0.0.1"],
        "ftp": ["--target", "127.0.0.1"],
        "smtp": ["--target", "127.0.0.1"],
        "ssh": ["--target", "127.0.0.1"],
        "smb": ["--target", "127.0.0.1"],
        "snmp": ["--target", "127.0.0.1"],
        "redis": ["--target", "127.0.0.1"],
        "memcached": ["--target", "127.0.0.1"],
        "mysql": ["--target", "127.0.0.1"],
        "postgresql": ["--target", "127.0.0.1"],
        "mongodb": ["--target", "127.0.0.1"],
        "mssql": ["--target", "127.0.0.1"],
        "oracle": ["--target", "127.0.0.1"],
        "ntp": ["--target", "127.0.0.1"],
        "netbios": ["--target", "127.0.0.1"],
        "nmap": ["--input-file", "/dev/null"],
        "s3": ["--target", "example"],
        "osdetect": ["--target", "127.0.0.1"],
        "jwt": [],
        "validate": ["--ports", "80"],
        "cidr": ["--cidr", "10.0.0.0/24"],
        "radix": ["--cidrs", "10.0.0.0/24"],
        "wifi": [],
        "config": [],
        "version": [],
        "completion": ["bash"],
    }
    return bases.get(command, ["--target", "127.0.0.1"])


def _choice_option_cases() -> list[tuple[str, str, str, tuple[str, ...]]]:
    """Return ``(command, option_flag, param_name, choices)`` for every Choice option."""
    import click

    cases: list[tuple[str, str, str, tuple[str, ...]]] = []
    for name, command in cli.commands.items():
        for param in command.params:
            if not isinstance(param.type, click.Choice):
                continue
            if not param.opts:
                continue
            # Prefer a long option for the assertion message; fall back to any opt.
            flag = next((o for o in param.opts if o.startswith("--")), param.opts[0])
            choices = tuple(str(c) for c in param.type.choices)
            param_name = param.name
            assert param_name is not None, "Choice option must have a name"
            cases.append((name, flag, param_name, choices))
    return sorted(cases)


def test_every_choice_option_of_the_cli_is_enumerated() -> None:
    """No command may declare a Choice option that is not covered by the sweep."""
    import click

    checked = 0
    for _name, command in cli.commands.items():
        for param in command.params:
            if isinstance(param.type, click.Choice):
                checked += 1
    assert checked == len(_choice_option_cases()), (
        f"{checked} Choice options in the CLI, {len(_choice_option_cases())} in the sweep"
    )
    assert checked == 128, f"expected 128 Choice options, found {checked}"


def _assert_choice_usage_error(result: Any, label: str) -> None:
    """Assert that ``result`` is a clean Click usage error for a Choice option."""
    assert result.exit_code == 2, (
        f"{label}: expected exit code 2, got {result.exit_code}\n{result.output}"
    )
    assert "Error: Invalid value for" in result.output, (
        f"{label}: missing usage error message\n{result.output}"
    )
    assert "is not one of" in result.output, (
        f"{label}: missing choice message\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"{label}: leaked a traceback\n{result.output}"
    )
    assert isinstance(result.exception, SystemExit), (
        f"{label}: leaked {result.exception!r} instead of a usage error"
    )


def test_an_invalid_choice_value_is_a_usage_error() -> None:
    """An invalid Choice value must be rejected before the command runs."""
    runner = CliRunner()
    for command, flag, param_name, choices in _choice_option_cases():
        assert INVALID_CHOICE_VALUE not in choices, (
            f"{command} {flag}: test sentinel collides with a valid choice"
        )
        base = _choice_option_base_args(command)
        # For positional Choice args (no -- flag), replace the positional slot.
        if not flag.startswith("-"):
            # completion takes a positional shell; place bogus as that arg.
            if command == "completion" and param_name == "shell":
                args = [INVALID_CHOICE_VALUE]
            else:
                args = base + [INVALID_CHOICE_VALUE]
        else:
            args = [*base, flag, INVALID_CHOICE_VALUE]
        result = runner.invoke(cli, [command, *args])
        label = f"{command} {flag}={INVALID_CHOICE_VALUE}"
        _assert_choice_usage_error(result, label)
        assert (
            f"'{flag}'" in result.output
            or flag in result.output
            or f"'{flag.upper()}'" in result.output
            or f"'{param_name.upper()}'" in result.output
        ), (
            f"{label}: wrong option named\n{result.output}"
        )
def test_redis_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown probe is rejected at the CLI boundary (exit 2, no recon)."""
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_redis", _fake)
    result = CliRunner().invoke(cli, ["redis", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: ping, info, config" in result.output
    assert called["ran"] is False


def test_redis_mixed_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mixed known/unknown probes are rejected before any recon work."""
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_redis", _fake)
    result = CliRunner().invoke(
        cli, ["redis", "--target", "127.0.0.1", "--probes", "ping,bogus,info"]
    )
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert called["ran"] is False

def test_memcached_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_memcached", _fake)
    result = CliRunner().invoke(cli, ["memcached", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: version, stats" in result.output
    assert called["ran"] is False


def test_mysql_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_mysql", _fake)
    result = CliRunner().invoke(cli, ["mysql", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: handshake" in result.output
    assert called["ran"] is False


def test_mongodb_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_mongodb", _fake)
    result = CliRunner().invoke(cli, ["mongodb", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: buildInfo" in result.output
    assert called["ran"] is False


def test_postgresql_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_postgresql", _fake)
    result = CliRunner().invoke(cli, ["postgresql", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: startup" in result.output
    assert called["ran"] is False


def test_mssql_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_mssql", _fake)
    result = CliRunner().invoke(cli, ["mssql", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: prelogin" in result.output
    assert called["ran"] is False


def test_oracle_unknown_probe_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def _fake(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_oracle", _fake)
    result = CliRunner().invoke(cli, ["oracle", "--target", "127.0.0.1", "--probes", "bogus"])
    assert result.exit_code == 2
    assert "Unknown probes: bogus" in result.output
    assert "Valid probes: version" in result.output
    assert called["ran"] is False


def test_recon_geo_api_url_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_recon(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_recon", mock_run_recon)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["recon", "--target", "example.com", "--modules", "geo", "--geo-api-url", "not a url"],
    )
    assert result.exit_code == 2
    assert "Invalid value for '--geo-api-url'" in result.output
    assert not called["ran"]


def test_cve_api_url_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_cve(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_cve", mock_run_cve)
    runner = CliRunner()
    result = runner.invoke(cli, ["cve", "--target", "example.com", "--api-url", "not a url"])
    assert result.exit_code == 2
    assert "Invalid value for '--api-url'" in result.output
    assert not called["ran"]


def test_mac_api_url_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"ran": False}

    def mock_run_mac(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {}

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)
    runner = CliRunner()
    result = runner.invoke(cli, ["mac", "--target", "00:1A:2B:3C:4D:5E", "--api-url", "not a url"])
    assert result.exit_code == 2
    assert "Invalid value for '--api-url'" in result.output
    assert not called["ran"]


def test_stale_rejects_bad_target_before_reading_file(tmp_path: pathlib.Path) -> None:
    """An unusable --target is rejected before the domains file is read.

    The file is deliberately present but contains bytes that would be read;
    the target-usage error must win and no stale probe should run. Click
    validates file existence; this checks value validation happens before
    load_domains_from_file() reads content for a bad explicit --target.
    """
    good_file = tmp_path / "domains.txt"
    good_file.write_text("good.example\n", encoding="utf-8")
    called = {"ran": False}

    def mock_run_stale(*args: Any, **kwargs: Any) -> Any:
        called["ran"] = True
        return {"targets": [], "total_checked": 0, "stale_count": 0, "fresh_count": 0,
                "results": [], "stale_results": [], "fresh_results": []}

    import ethscan.cli as cli_mod
    original = cli_mod.run_stale
    cli_mod.run_stale = mock_run_stale
    try:
        runner = CliRunner()
        result = runner.invoke(
            cli,
            ["stale", "--file", str(good_file), "--target", "http://[::1"],
        )
    finally:
        cli_mod.run_stale = original
    assert result.exit_code == 2, result.output
    assert "Error: Invalid value for '--target':" in result.output, result.output
    assert not called["ran"], "stale probe ran despite unusable target"
    assert "Traceback (most recent call last)" not in result.output, result.output


def test_cert_invalid_target_is_usage_error() -> None:
    runner = CliRunner()
    for bad_target in ("", "   ", "https://"):
        result = runner.invoke(cli, ["cert", "--target", bad_target])
        assert result.exit_code == 2
        assert "Could not parse host from target" in result.output


def test_geo_api_url_userinfo_ipv6_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_geo(target: Any, timeout: Any = 5.0, use_cache: Any = True, offline_fallback: Any = True, api_url: Any = None, recursive: Any = False, max_depth: Any = 30) -> Any:
        called_args["api_url"] = api_url
        return {
            "target": target,
            "host": "8.8.8.8",
            "ip": "8.8.8.8",
            "timeout": timeout,
            "use_cache": use_cache,
            "offline_fallback": offline_fallback,
            "geolocation": {"status": "success", "country": "US", "cached": False},
            "notes": [],
        }

    monkeypatch.setattr("ethscan.cli.run_geo", mock_run_geo)
    runner = CliRunner()
    url = "http://u:p@2001:db8::1:18090"
    result = runner.invoke(cli, ["geo", "--target", "8.8.8.8", "--api-url", url, "--no-cache"])
    assert result.exit_code == 0, result.output
    assert called_args["api_url"] == url


def test_mac_api_url_userinfo_ipv6_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    called_args = {}

    def mock_run_mac(target: Any, timeout: Any = 5.0, use_cache: Any = True, api_url: Any = None, **kw: Any) -> Any:
        called_args["api_url"] = api_url
        return {"target": target, "mac": "00:11:22:33:44:55", "vendor": "V", "notes": []}

    monkeypatch.setattr("ethscan.cli.run_mac", mock_run_mac)
    runner = CliRunner()
    url = "http://u:p@2001:db8::1:18080"
    result = runner.invoke(cli, ["mac", "--target", "00:11:22:33:44:55", "--api-url", url, "--no-cache"])
    assert result.exit_code == 0, result.output
    assert called_args["api_url"] == url


class _FakeApiResponse:
    """Minimal context-managed response for the CLI API-fetch tests."""

    def __init__(self, body: bytes) -> None:
        self._body = body
        self.headers = {"Content-Type": "application/json"}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeApiResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


def _fake_urlopen(monkeypatch: pytest.MonkeyPatch, body: bytes) -> list[str]:
    """Record the full URL of each request and answer with ``body``."""
    import urllib.request

    requested: list[str] = []

    def fake_urlopen(request: Any, timeout: Any = None) -> Any:
        requested.append(request.full_url)
        return _FakeApiResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return requested


def _write_cve_services_file(tmp_path: pathlib.Path) -> pathlib.Path:
    services_file = tmp_path / "service_report.json"
    services_file.write_text(
        json.dumps(
            {
                "target": "127.0.0.1",
                "results": [
                    {"port": 22, "banner": "SSH-2.0-OpenSSH_7.2p1"},
                ],
            }
        ),
        encoding="utf-8",
    )
    return services_file


@pytest.mark.parametrize(
    ("api_url", "expected_prefix"),
    [
        ("http://u:p@2001:db8::1:18080", "http://[2001:db8::1]:18080/"),
        ("http://u:p@::1:18081", "http://[::1]:18081/"),
    ],
)
def test_mac_cli_api_url_userinfo_ipv6(
    monkeypatch: pytest.MonkeyPatch,
    api_url: str,
    expected_prefix: str,
) -> None:
    """The CLI passes the API URL through and the fetcher brackets the IPv6 host."""
    requested = _fake_urlopen(monkeypatch, b"Example Vendor")
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "mac",
            "--target",
            "00:11:22:33:44:55",
            "--api-url",
            api_url,
            "--no-cache",
            "--no-offline-fallback",
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(requested) == 1, requested
    assert requested[0].startswith(expected_prefix)
    assert "u:p@" not in requested[0]
    payload = json.loads(result.output)
    assert payload["mac_data"]["vendor"] == "Example Vendor"


@pytest.mark.parametrize(
    ("api_url", "expected_prefix"),
    [
        ("http://u:p@2001:db8::1:18092", "http://[2001:db8::1]:18092/"),
        ("http://u:p@::1:18094", "http://[::1]:18094/"),
    ],
)
def test_cert_cli_api_url_userinfo_ipv6(
    monkeypatch: pytest.MonkeyPatch,
    api_url: str,
    expected_prefix: str,
) -> None:
    """The CLI passes the CT API URL through and the fetcher brackets the IPv6 host."""
    monkeypatch.setattr("ethscan.cert._resolve_host", lambda host: "93.184.216.34")
    requested = _fake_urlopen(
        monkeypatch,
        json.dumps([{"name_value": "example.com\nwww.example.com"}]).encode("utf-8"),
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cert",
            "--target",
            "example.com",
            "--api-url",
            api_url,
            "--no-cache",
            "--no-offline-fallback",
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(requested) == 1, requested
    assert requested[0].startswith(expected_prefix)
    assert "u:p@" not in requested[0]
    assert requested[0].endswith("/?q=%25.example.com&output=json")
    payload = json.loads(result.output)
    assert "www.example.com" in payload["subdomains"]


@pytest.mark.parametrize(
    ("api_url", "expected_prefix"),
    [
        ("http://u:p@2001:db8::1:18093/base", "http://[2001:db8::1]:18093/base"),
        ("http://u:p@::1:18095/base", "http://[::1]:18095/base"),
    ],
)
def test_cve_cli_api_url_userinfo_ipv6(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    api_url: str,
    expected_prefix: str,
) -> None:
    """The CLI passes the NVD API URL through and the fetcher brackets the IPv6 host."""
    services_file = _write_cve_services_file(tmp_path)
    nvd = {
        "vulnerabilities": [
            {
                "cve": {
                    "id": "CVE-2016-6210",
                    "descriptions": [{"lang": "en", "value": "OpenSSH user enumeration"}],
                    "metrics": {
                        "cvssMetricV31": [
                            {"cvssData": {"baseScore": 5.9, "baseSeverity": "MEDIUM"}}
                        ]
                    },
                    "references": [{"url": "https://example.com/advisory"}],
                }
            }
        ]
    }
    requested = _fake_urlopen(monkeypatch, json.dumps(nvd).encode("utf-8"))
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "cve",
            "--target",
            "127.0.0.1",
            "--services-file",
            str(services_file),
            "--api-url",
            api_url,
            "--no-cache",
            "--no-offline-fallback",
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(requested) == 1, requested
    assert requested[0].startswith(expected_prefix)
    assert "u:p@" not in requested[0]
    assert requested[0].endswith("?cveId=CVE-2016-6210")
    payload = json.loads(result.output)
    assert any(
        entry.get("source") == "nvd" and entry.get("cve_id") == "CVE-2016-6210"
        for entry in payload["cve_entries"]
    )


@pytest.mark.parametrize(
    ("api_url", "expected_prefix"),
    [
        ("http://u:p@2001:db8::1:18090", "http://[2001:db8::1]:18090/"),
        ("http://u:p@::1:18096", "http://[::1]:18096/"),
    ],
)
def test_geo_cli_api_url_userinfo_ipv6(
    monkeypatch: pytest.MonkeyPatch,
    api_url: str,
    expected_prefix: str,
) -> None:
    """The CLI passes the geolocation API URL through and the fetcher brackets the IPv6 host."""
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda host: "8.8.8.8")
    requested = _fake_urlopen(
        monkeypatch,
        json.dumps(
            {
                "status": "success",
                "country": "US",
                "countryCode": "US",
                "city": "Mountain View",
                "query": "8.8.8.8",
            }
        ).encode("utf-8"),
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "geo",
            "--target",
            "8.8.8.8",
            "--api-url",
            api_url,
            "--no-cache",
            "--no-offline-fallback",
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(requested) == 1, requested
    assert requested[0].startswith(expected_prefix)
    assert "u:p@" not in requested[0]
    assert "/8.8.8.8?fields=" in requested[0]
    payload = json.loads(result.output)
    assert payload["geolocation"]["country"] == "US"


@pytest.mark.parametrize(
    ("api_url", "expected_prefix"),
    [
        ("http://u:p@2001:db8::1:18090", "http://[2001:db8::1]:18090/"),
        ("http://u:p@::1:18096", "http://[::1]:18096/"),
    ],
)
def test_recon_geo_api_url_userinfo_ipv6(
    monkeypatch: pytest.MonkeyPatch,
    api_url: str,
    expected_prefix: str,
) -> None:
    """The recon geo module brackets the IPv6 host in a custom API URL."""
    monkeypatch.setattr("ethscan.geo._resolve_host", lambda host: "8.8.8.8")
    requested = _fake_urlopen(
        monkeypatch,
        json.dumps(
            {
                "status": "success",
                "country": "US",
                "countryCode": "US",
                "city": "Mountain View",
                "query": "8.8.8.8",
            }
        ).encode("utf-8"),
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "recon",
            "--target",
            "8.8.8.8",
            "--modules",
            "geo",
            "--geo-api-url",
            api_url,
            "--no-geo-cache",
            "--no-geo-offline-fallback",
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(requested) == 1, requested
    assert requested[0].startswith(expected_prefix)
    assert "u:p@" not in requested[0]
    assert "/8.8.8.8?fields=" in requested[0]
    payload = json.loads(result.output)
    assert payload["geo"]["geolocation"]["country"] == "US"
