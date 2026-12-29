from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from click.testing import CliRunner, Result

from ethscan.cli import cli

_MD5_PASSWORD = "5f4dcc3b5aa765d61d8327deb882cf99"


def _run(args: list[str], stdin: str = "") -> Result:
    return CliRunner().invoke(cli, args, input=stdin)


def _json_report(result: Result) -> dict[str, Any]:
    assert result.exit_code == 0, result.output
    data: Any = json.loads(result.output)
    assert isinstance(data, dict)
    return data


def test_audit_json_empty_stdin_is_valid_json() -> None:
    data = _json_report(_run(["audit", "--output-format", "json"]))
    assert data["passwords_audited"] == 0
    assert data["results"] == []


def test_audit_json_empty_file_is_valid_json(tmp_path: Path) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_text("")
    data = _json_report(
        _run(["audit", "--file", str(empty), "--output-format", "json"])
    )
    assert data["passwords_audited"] == 0
    assert data["results"] == []


def test_hash_json_empty_stdin_is_valid_json() -> None:
    data = _json_report(_run(["hash", "--output-format", "json"]))
    assert data["passwords_hashed"] == 0
    assert data["results"] == []


def test_hash_json_empty_file_is_valid_json(tmp_path: Path) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_text("")
    data = _json_report(
        _run(["hash", "--file", str(empty), "--output-format", "json"])
    )
    assert data["passwords_hashed"] == 0
    assert data["results"] == []


def test_audit_markdown_empty() -> None:
    result = _run(["audit", "--output-format", "markdown"])
    assert result.exit_code == 0
    assert "**Passwords Audited:** 0" in result.output


def test_audit_csv_empty_has_header() -> None:
    result = _run(["audit", "--output-format", "csv"])
    assert result.exit_code == 0
    assert result.output.startswith(
        "password,length,entropy,common,patterns,too_short,score,verdict,salt,pepper\n"
    )


def test_hash_csv_empty_has_header() -> None:
    result = _run(["hash", "--output-format", "csv"])
    assert result.exit_code == 0
    assert result.output.startswith(
        "password,hash,algorithm,salt,pepper,iterations,error\n"
    )


def test_hash_markdown_empty() -> None:
    result = _run(["hash", "--output-format", "markdown"])
    assert result.exit_code == 0
    assert "**Passwords Hashed:** 0" in result.output


def test_hash_check_json_empty_reports_missing_password() -> None:
    data = _json_report(
        _run(
            [
                "hash",
                "--check",
                _MD5_PASSWORD,
                "--output-format",
                "json",
            ]
        )
    )
    assert data["match"] is None
    assert data["computed"] is None
    assert data["error"] == "No passwords provided."


def test_hash_check_markdown_empty() -> None:
    result = _run(
        ["hash", "--check", _MD5_PASSWORD, "--output-format", "markdown"]
    )
    assert result.exit_code == 0
    assert "Password Check Report" in result.output
    assert "UNKNOWN" in result.output


def test_hash_check_csv_empty_has_header() -> None:
    result = _run(["hash", "--check", _MD5_PASSWORD, "--output-format", "csv"])
    assert result.exit_code == 0
    assert result.output.startswith(
        "password,digest,algorithm,salt,pepper,iterations,computed,match,error\n"
    )


def test_explicit_format_alias_matches_output_format() -> None:
    hash_data = _json_report(_run(["hash", "--format", "json"]))
    assert hash_data["passwords_hashed"] == 0
    audit_result = _run(["audit", "--format", "markdown"])
    assert audit_result.exit_code == 0
    assert "**Passwords Audited:** 0" in audit_result.output


def test_default_without_format_flag_keeps_text() -> None:
    assert _run(["hash"]).output == "No passwords provided.\n"
    assert _run(["audit"]).output == "No passwords provided.\n"


def test_out_with_no_input_is_usage_error(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    hash_result = _run(["hash", "--out", str(out)])
    assert hash_result.exit_code == 2
    assert "--out cannot be used with no input" in hash_result.output
    assert not out.exists()

    audit_result = _run(
        ["audit", "--out", str(out), "--output-format", "json"]
    )
    assert audit_result.exit_code == 2
    assert "--out cannot be used with no input" in audit_result.output
    assert not out.exists()


def test_non_empty_input_still_json() -> None:
    data = _json_report(
        _run(["hash", "--password", "password", "--output-format", "json"])
    )
    assert data["passwords_hashed"] == 1
    results = data["results"]
    assert isinstance(results, list) and len(results) == 1
    first = results[0]
    assert isinstance(first, dict)
    assert first.get("hash") == _MD5_PASSWORD

    audit_data = _json_report(
        _run(["audit", "--output-format", "json"], stdin="password\n")
    )
    assert audit_data["passwords_audited"] == 1
    assert isinstance(audit_data["results"], list)
    assert len(audit_data["results"]) == 1