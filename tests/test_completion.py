"""Tests for the ethscan completion module."""


import csv
import io
import json
import os
from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner

from ethscan.cli import cli
from ethscan.completion import (
    DEFAULT_PROG_NAME,
    _available_shells,
    _completion_class_for,
    available_shells,
    format_completion_report_csv,
    format_completion_report_json,
    format_completion_report_markdown,
    format_install_report_csv,
    format_install_report_json,
    format_install_report_markdown,
    format_uninstall_report_csv,
    format_uninstall_report_json,
    format_uninstall_report_markdown,
    generate_completion_script,
    install_completion,
    run_completion,
    uninstall_completion,
)

# ---------------------------------------------------------------------------
# Public API helpers
# ---------------------------------------------------------------------------


def test_available_shells_returns_dict() -> None:
    shells = _available_shells()
    assert isinstance(shells, dict)
    assert "bash" in shells
    assert "zsh" in shells
    assert "fish" in shells


def test_available_shells_returns_tuple() -> None:
    shells = available_shells()
    assert isinstance(shells, tuple)
    assert "bash" in shells
    assert "zsh" in shells
    assert "fish" in shells


def test_default_prog_name_constant() -> None:
    assert DEFAULT_PROG_NAME == "ethscan"


# ---------------------------------------------------------------------------
# _completion_class_for
# ---------------------------------------------------------------------------


def test_completion_class_for_bash() -> None:
    from click.shell_completion import BashComplete

    assert _completion_class_for("bash") is BashComplete


def test_completion_class_for_zsh() -> None:
    from click.shell_completion import ZshComplete

    assert _completion_class_for("zsh") is ZshComplete


def test_completion_class_for_fish() -> None:
    from click.shell_completion import FishComplete

    assert _completion_class_for("fish") is FishComplete


def test_completion_class_for_unknown_raises() -> None:
    with pytest.raises(ValueError):
        _completion_class_for("__ethscan_unsupported_shell__")


# ---------------------------------------------------------------------------
# generate_completion_script
# ---------------------------------------------------------------------------


def _make_cli() -> click.Command:
    @click.group()
    def grp() -> None:
        pass

    @grp.command()
    @click.option("--target", required=True)
    def scan(target: str) -> None:
        pass

    return grp


def test_generate_completion_script_bash() -> None:
    cli_obj = _make_cli()
    script = generate_completion_script(cli_obj, "bash")
    assert "_ethscan_completion()" in script
    assert "_ethscan_completion_setup" in script
    assert "complete -o nosort -F" in script


def test_generate_completion_script_zsh() -> None:
    cli_obj = _make_cli()
    script = generate_completion_script(cli_obj, "zsh")
    assert "#compdef ethscan" in script
    assert "compdef" in script


def test_generate_completion_script_fish() -> None:
    cli_obj = _make_cli()
    script = generate_completion_script(cli_obj, "fish")
    assert "function _ethscan_completion" in script
    assert "complete --no-files" in script


def test_generate_completion_script_custom_prog_name() -> None:
    cli_obj = _make_cli()
    script = generate_completion_script(cli_obj, "bash", prog_name="mytool")
    assert "mytool" in script
    assert "_mytool_completion" in script


@pytest.mark.parametrize("prog_name", ["my-tool", "my.tool", "my-tool.v2"])
@pytest.mark.parametrize("shell", ["bash", "zsh", "fish"])
def test_generate_completion_script_uses_click_env_var_name(
    prog_name: str, shell: str
) -> None:
    """The completion env var must match the one click's runtime reads.

    Click derives the variable at runtime by replacing ``-`` and ``.`` with
    ``_`` before upper-casing (``click/core.py``).  A script that sets
    ``_MY-TOOL_COMPLETE`` can therefore never be triggered, so the emitted
    completion is dead code for any hyphenated or dotted program name.
    """
    cli_obj = _make_cli()
    script = generate_completion_script(cli_obj, shell, prog_name=prog_name)
    sanitized = prog_name.replace("-", "_").replace(".", "_")
    expected_var = f"_{sanitized.upper()}_COMPLETE"
    assert expected_var in script
    assert f"_{prog_name.upper()}_COMPLETE" not in script


def test_generate_completion_script_invalid_shell_raises() -> None:
    cli_obj = _make_cli()
    with pytest.raises(ValueError):
        generate_completion_script(cli_obj, "invalid")


# A program name is embedded unquoted in the generated script, so a name
# carrying whitespace, a control character, or a shell metacharacter would
# split or inject shell words/lines that run when the script is sourced.
_INVALID_PROG_NAMES = [
    "",
    " ",
    "a b",
    "a\nb",
    "a\tb",
    "a\x00b",
    "a\x7fb",
    "\udcff",
    "a;b",
    "a|b",
    "a&b",
    "a$b",
    "a`b`",
    "a'b",
    'a"b',
    "a\\b",
    "a(b)",
    "a=b",
    "-foo",
    "--bar",
]


@pytest.mark.parametrize("prog_name", _INVALID_PROG_NAMES)
def test_generate_completion_script_rejects_unusable_prog_name(prog_name: str) -> None:
    cli_obj = _make_cli()
    with pytest.raises(ValueError, match="Invalid program name"):
        generate_completion_script(cli_obj, "bash", prog_name=prog_name)


@pytest.mark.parametrize("prog_name", _INVALID_PROG_NAMES)
def test_run_completion_rejects_unusable_prog_name(prog_name: str) -> None:
    cli_obj = _make_cli()
    with pytest.raises(ValueError, match="Invalid program name"):
        run_completion(cli_obj, "bash", prog_name=prog_name)


def test_install_completion_rejects_unusable_prog_name() -> None:
    cli_obj = _make_cli()
    with pytest.raises(ValueError, match="Invalid program name"):
        install_completion(cli_obj, shell="bash", prog_name="x\nevil_cmd")


def test_generate_completion_script_accepts_path_prog_name() -> None:
    cli_obj = _make_cli()
    script = generate_completion_script(cli_obj, "bash", prog_name="/opt/my-tool")
    assert "_optmy_tool_completion" in script


# ---------------------------------------------------------------------------
# run_completion
# ---------------------------------------------------------------------------


def test_run_completion_bash() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "bash")
    assert result["shell"] == "bash"
    assert result["prog_name"] == DEFAULT_PROG_NAME
    assert "_ethscan_completion" in result["script"]


def test_run_completion_custom_prog_name() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "bash", prog_name="custom")
    assert result["prog_name"] == "custom"
    assert "_custom_completion" in result["script"]


def test_run_completion_invalid_shell_raises() -> None:
    cli_obj = _make_cli()
    with pytest.raises(ValueError):
        run_completion(cli_obj, "invalid")


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


def test_format_completion_report_json() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "bash")
    output = format_completion_report_json(result)

    parsed = json.loads(output)
    assert parsed["shell"] == "bash"
    assert parsed["prog_name"] == "ethscan"
    assert "_ethscan_completion" in parsed["script"]


def test_format_completion_report_json_custom_prog() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "bash", prog_name="mytool")
    output = format_completion_report_json(result)

    parsed = json.loads(output)
    assert parsed["prog_name"] == "mytool"


def test_format_completion_report_markdown_bash() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "bash")
    output = format_completion_report_markdown(result)
    assert "ethscan Shell Completion" in output
    assert "bash" in output
    assert "_ethscan_completion" in output
    assert "Installation" in output


def test_format_completion_report_markdown_zsh() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "zsh")
    output = format_completion_report_markdown(result)
    assert "zsh" in output
    assert "#compdef ethscan" in output


def test_format_completion_report_markdown_fish() -> None:
    cli_obj = _make_cli()
    result = run_completion(cli_obj, "fish")
    output = format_completion_report_markdown(result)
    assert "fish" in output
    assert "function _ethscan_completion" in output


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_completion_report_csv_basic() -> None:
    result = {
        "shell": "bash",
        "prog_name": "ethscan",
        "script": "# bash completion\ncomplete -o default -F _ethscan_completion ethscan",
    }
    output = format_completion_report_csv(result)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "shell,bash" in lines
    assert "prog_name,ethscan" in lines
    assert lines[4] == "script"
    assert "# bash completion" in lines[5]
    assert "complete -o default -F _ethscan_completion ethscan" in lines[6]


def test_format_completion_report_csv_empty() -> None:
    result: dict[str, str] = {"shell": "bash", "prog_name": "ethscan", "script": ""}
    output = format_completion_report_csv(result)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "shell,bash" in lines
    assert "prog_name,ethscan" in lines


def test_format_completion_report_csv_missing_fields() -> None:
    result: dict[str, str] = {}
    output = format_completion_report_csv(result)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "shell," in lines
    assert "prog_name," in lines


def test_format_completion_report_csv_escaping() -> None:
    result: dict[str, str] = {
        "shell": "bash",
        "prog_name": "ethscan",
        "script": "line,with,commas\nsecond,line",
    }
    output = format_completion_report_csv(result)
    assert '"line,with,commas"' in output


# ---------------------------------------------------------------------------
# CLI command
# ---------------------------------------------------------------------------


def _run_completion_cli(args: list[str]) -> Any:
    return CliRunner().invoke(cli, ["completion"] + args)


def test_completion_cli_positional_bash() -> None:
    """The documented `ethscan completion bash` form emits the raw bash script."""
    result = _run_completion_cli(["bash"])
    assert result.exit_code == 0, result.output
    assert "_ethscan_completion()" in result.output
    assert not result.output.lstrip().startswith("{")


def test_completion_cli_positional_zsh() -> None:
    result = _run_completion_cli(["zsh"])
    assert result.exit_code == 0, result.output
    assert "#compdef ethscan" in result.output
    assert not result.output.lstrip().startswith("{")


def test_completion_cli_positional_fish() -> None:
    result = _run_completion_cli(["fish"])
    assert result.exit_code == 0, result.output
    assert "function _ethscan_completion" in result.output
    assert not result.output.lstrip().startswith("{")


def test_completion_cli_default_shell() -> None:
    result = _run_completion_cli([])
    assert result.exit_code == 0, result.output
    assert "_ethscan_completion()" in result.output
    assert not result.output.lstrip().startswith("{")


def test_completion_cli_option_still_works() -> None:
    result = _run_completion_cli(["--shell", "zsh"])
    assert result.exit_code == 0, result.output
    assert "#compdef ethscan" in result.output


def test_completion_cli_option_overrides_positional() -> None:
    result = _run_completion_cli(["bash", "--shell", "zsh"])
    assert result.exit_code == 0, result.output
    assert "#compdef ethscan" in result.output


def test_completion_cli_invalid_shell_errors() -> None:
    result = _run_completion_cli(["powershell"])
    assert result.exit_code != 0
def test_completion_cli_output_format_json() -> None:
    result = _run_completion_cli(["bash", "--output-format", "json"])
    assert result.exit_code == 0, result.output
    assert '"shell": "bash"' in result.output
    assert '"script":' in result.output


def test_completion_cli_output_format_markdown() -> None:
    result = _run_completion_cli(["bash", "--output-format", "markdown"])
    assert result.exit_code == 0, result.output
    assert "ethscan Shell Completion" in result.output
    assert "## Script" in result.output


def test_completion_cli_output_format_csv() -> None:
    result = _run_completion_cli(["bash", "--output-format", "csv"])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[0] == "field,value"
    assert "shell,bash" in result.output


def test_completion_cli_deprecated_format_still_produces_report() -> None:
    result = _run_completion_cli(["bash", "--format", "json"])
    assert result.exit_code == 0, result.output
    assert '"shell": "bash"' in result.output


def test_completion_cli_out_writes_raw_script(tmp_path: Path) -> None:
    out = tmp_path / "comp.bash"
    result = _run_completion_cli(["bash", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert "Completion script written" in result.output
    content = out.read_text(encoding="utf-8")
    assert "_ethscan_completion()" in content
    assert not content.lstrip().startswith("{")


def test_completion_cli_out_with_output_format_writes_report(tmp_path: Path) -> None:
    out = tmp_path / "comp.json"
    result = _run_completion_cli(["bash", "--output-format", "json", "--out", str(out)])
    assert result.exit_code == 0, result.output

    parsed = json.loads(out.read_text(encoding="utf-8"))
    assert parsed["shell"] == "bash"
    assert "_ethscan_completion" in parsed["script"]


# ---------------------------------------------------------------------------
# Install completion
# ---------------------------------------------------------------------------


def _run_completion_install_cli(args: list[str]) -> Any:
    return CliRunner().invoke(cli, ["completion", "--install"] + args)


def _monkeypatch_home(monkeypatch: pytest.MonkeyPatch, fake_home: Path) -> None:
    """Monkeypatch os.path.expanduser to use a fake home directory."""
    import os

    original_expanduser = os.path.expanduser

    def fake_expanduser(path: str) -> str:
        if path.startswith("~/"):
            return str(fake_home / path[2:])
        if path == "~":
            return str(fake_home)
        return original_expanduser(path)

    monkeypatch.setattr(os.path, "expanduser", fake_expanduser)


def test_completion_install_auto_detect_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install with auto-detect shell (via SHELL env var) and JSON output."""
    # Set up a fake home directory and SHELL
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    # Run install with JSON output
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--output-format", "json"])
    assert result.exit_code == 0, result.output


    parsed = json.loads(result.output)
    assert parsed["shell"] == "bash"
    assert "script_path" in parsed
    assert "rc_file" in parsed
    assert "message" in parsed
    # Script file should exist
    script_path = Path(parsed["script_path"])
    assert script_path.exists()
    assert "_ethscan_completion" in script_path.read_text()


def test_completion_install_explicit_shell_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install with explicit --shell option and JSON output."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--shell", "zsh", "--output-format", "json"])
    assert result.exit_code == 0, result.output


    parsed = json.loads(result.output)
    assert parsed["shell"] == "zsh"
    assert "script_path" in parsed
    assert "rc_file" in parsed
    assert parsed["installed"] is True
    # Script file should exist
    script_path = Path(parsed["script_path"])
    assert script_path.exists()
    assert "compdef" in script_path.read_text()


def test_completion_install_fish(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install for fish shell."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--shell", "fish", "--output-format", "json"])
    assert result.exit_code == 0, result.output


    parsed = json.loads(result.output)
    assert parsed["shell"] == "fish"
    assert "script_path" in parsed
    assert "completions/ethscan.fish" in parsed["script_path"]
    assert parsed["installed"] is True


def test_completion_install_already_installed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install when already installed (idempotent)."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    runner = CliRunner()
    # First install
    result1 = runner.invoke(cli, ["completion", "--install", "--output-format", "json"])
    assert result1.exit_code == 0, result1.output

    parsed1 = json.loads(result1.output)
    assert parsed1["installed"] is True

    # Second install should report already_installed
    result2 = runner.invoke(cli, ["completion", "--install", "--output-format", "json"])
    assert result2.exit_code == 0, result2.output
    parsed2 = json.loads(result2.output)
    assert parsed2["installed"] is False
    assert parsed2["already_installed"] is True


def test_completion_install_ignores_commented_source_line(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A commented-out source line does not count as installed.

    Regression: the already-installed check was a substring test, so an RC
    file holding ``# source ~/.ethscan_complete.bash`` (the user disabled
    completion by commenting the line) was reported as already installed
    and nothing was appended -- the install silently did nothing while
    claiming success.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    (fake_home / ".bashrc").write_text(
        "# source ~/.ethscan_complete.bash\n", encoding="utf-8"
    )
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["installed"] is True
    assert parsed["already_installed"] is False

    rc_lines = (fake_home / ".bashrc").read_text(encoding="utf-8").splitlines()
    assert rc_lines[0] == "# source ~/.ethscan_complete.bash"
    assert "source ~/.ethscan_complete.bash" in rc_lines

    result2 = runner.invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result2.exit_code == 0, result2.output
    assert json.loads(result2.output)["already_installed"] is True


def test_completion_install_ignores_longer_filename_with_same_prefix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A source line for a longer filename sharing the prefix is not a match.

    Regression (same substring check): ``source ~/.ethscan_complete.bash.bak``
    contains the expected source line as a prefix, so the old check reported
    already-installed even though the real script is never sourced.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    (fake_home / ".bashrc").write_text(
        "source ~/.ethscan_complete.bash.bak\n", encoding="utf-8"
    )
    _monkeypatch_home(monkeypatch, fake_home)

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["installed"] is True
    assert parsed["already_installed"] is False

    rc_lines = (fake_home / ".bashrc").read_text(encoding="utf-8").splitlines()
    assert "source ~/.ethscan_complete.bash" in rc_lines


def test_completion_install_recognizes_indented_source_line(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An indented source line with trailing whitespace counts as installed.

    Pins the other side of the line-exact check: surrounding whitespace is
    ignored, so a genuinely sourced line is not appended a second time.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    original = "  source ~/.ethscan_complete.bash  \n"
    (fake_home / ".bashrc").write_text(original, encoding="utf-8")
    _monkeypatch_home(monkeypatch, fake_home)

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["installed"] is False
    assert parsed["already_installed"] is True
    assert (fake_home / ".bashrc").read_text(encoding="utf-8") == original


def test_completion_install_same_prog_rerun_updates_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A byte-identical re-run reports no script update and rewrites nothing.

    Pins the honest contract: ``script_updated`` is False and the plain
    "was already installed" message is used only when the generated script
    already matches the file on disk -- the file (bytes and mtime) and the
    RC file are left untouched.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    args = ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    result1 = runner.invoke(cli, args)
    assert result1.exit_code == 0, result1.output
    parsed1 = json.loads(result1.output)
    assert parsed1["installed"] is True
    assert parsed1["already_installed"] is False
    assert parsed1["script_updated"] is True
    assert parsed1["message"] == "Completion for bash installed successfully."

    script_path = Path(parsed1["script_path"])
    script_bytes = script_path.read_bytes()
    rc_bytes = (fake_home / ".bashrc").read_bytes()
    # Pin an old mtime so a rewrite this run would be observable.
    os.utime(script_path, ns=(1_000_000_000, 1_000_000_000))
    pinned_mtime_ns = script_path.stat().st_mtime_ns

    result2 = runner.invoke(cli, args)
    assert result2.exit_code == 0, result2.output
    parsed2 = json.loads(result2.output)
    assert parsed2["installed"] is False
    assert parsed2["already_installed"] is True
    assert parsed2["script_updated"] is False
    assert parsed2["message"] == "Completion for bash was already installed."
    assert script_path.read_bytes() == script_bytes
    assert script_path.stat().st_mtime_ns == pinned_mtime_ns
    assert (fake_home / ".bashrc").read_bytes() == rc_bytes


def test_completion_install_changed_prog_name_reports_script_regenerated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Re-running with a different ``--prog-name`` regenerates the script.

    Regression: the script was silently overwritten for the new program
    name while the report claimed ``installed: false`` /
    ``already_installed: true`` / "was already installed" -- as if nothing
    had changed. The RC file (already sourcing the script) is untouched,
    but ``script_updated`` and the message must say the script was
    regenerated; a third identical run then reports no update.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result1 = runner.invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result1.exit_code == 0, result1.output
    parsed1 = json.loads(result1.output)
    assert parsed1["installed"] is True
    script_path = Path(parsed1["script_path"])
    first_bytes = script_path.read_bytes()
    assert b"_ethscan_completion" in first_bytes
    rc_bytes = (fake_home / ".bashrc").read_bytes()

    result2 = runner.invoke(
        cli,
        [
            "completion",
            "--install",
            "--shell",
            "bash",
            "--prog-name",
            "myprog",
            "--output-format",
            "json",
        ],
    )
    assert result2.exit_code == 0, result2.output
    parsed2 = json.loads(result2.output)
    assert parsed2["installed"] is False
    assert parsed2["already_installed"] is True
    assert parsed2["script_updated"] is True
    assert parsed2["message"] == (
        "Completion for bash was already installed; "
        "the completion script was regenerated."
    )
    second_bytes = script_path.read_bytes()
    assert second_bytes != first_bytes
    assert b"_myprog_completion" in second_bytes
    # The RC file still holds exactly one source line, byte-identical.
    assert (fake_home / ".bashrc").read_bytes() == rc_bytes
    assert rc_bytes.decode().count("source ~/.ethscan_complete.bash") == 1

    result3 = runner.invoke(
        cli,
        [
            "completion",
            "--install",
            "--shell",
            "bash",
            "--prog-name",
            "myprog",
            "--output-format",
            "json",
        ],
    )
    assert result3.exit_code == 0, result3.output
    parsed3 = json.loads(result3.output)
    assert parsed3["installed"] is False
    assert parsed3["already_installed"] is True
    assert parsed3["script_updated"] is False
    assert parsed3["message"] == "Completion for bash was already installed."
    assert script_path.read_bytes() == second_bytes


def test_completion_install_honors_config_file_fmt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A config-file ``fmt`` (click DEFAULT_MAP) selects the install report
    format.

    Unlike ``config --init`` (which writes a sample and emits no report),
    completion install actually produces a formatted report, so a
    config-file ``fmt`` is honored there. This is the deliberate asymmetry:
    see ``fmt_explicit`` in the ``config`` and ``completion`` handlers of
    ethscan/cli.py.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ethscan.yaml").write_text("defaults:\n  fmt: csv\n")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--shell", "bash"])
    assert result.exit_code == 0, result.output
    rows = list(csv.reader(io.StringIO(result.output)))
    assert rows[0] == ["field", "value"]
    row = {k: v for k, v in rows[1:]}
    assert row["shell"] == "bash"
    assert row["installed"] == "true"


def test_completion_install_writes_through_symlinked_script_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A symlinked completion script path is resolved and its target is
    updated in place; the link itself is preserved (never detached).

    Mirrors the ethscan.fileio.write_text symlink fix: writing through a
    symlink must not replace the link and leave the original target stale.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    target = fake_home / "completions" / "target.bash"
    target.parent.mkdir(parents=True)
    target.write_text("# placeholder\n", encoding="utf-8")
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.symlink_to(target)

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["script_updated"] is True
    assert parsed["installed"] is True

    # The symlink is preserved and now points at a target holding the script.
    assert script_path.is_symlink()
    assert os.readlink(script_path) == str(target)
    assert "_ethscan_completion" in target.read_text(encoding="utf-8")
    # The placeholder is gone; the target content is the generated script.
    assert target.read_text(encoding="utf-8") != "# placeholder\n"


def test_completion_install_creates_target_for_dangling_symlinked_script(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A dangling symlinked script path gets its target created; exit 0.

    Before the fix, ``script_path.write_text`` followed the dangling link
    and raised FileNotFoundError (CLI exit 2). Now the target is created
    and the link is preserved.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    target = fake_home / "completions" / "target.bash"
    target.parent.mkdir(parents=True)
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.symlink_to(target)  # target does not exist

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["script_updated"] is True
    assert parsed["installed"] is True

    assert script_path.is_symlink()
    assert target.exists()
    assert "_ethscan_completion" in target.read_text(encoding="utf-8")


def test_completion_install_creates_missing_parent_for_symlinked_script(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A symlinked script path whose target's parent directory does not exist
    still installs: the parent is created and the target is written through
    the link, which is preserved.

    Before the fix, ``script_path.write_text`` could not create the missing
    parent and raised FileNotFoundError (CLI exit 2). Now
    ``ethscan.fileio.write_text`` creates the parent (like every other
    writer in the codebase) and writes through the symlink.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    target = fake_home / "deep" / "nested" / "target.bash"  # parent does not exist
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.symlink_to(target)

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["script_updated"] is True
    assert parsed["installed"] is True

    assert script_path.is_symlink()
    assert target.exists()
    assert "_ethscan_completion" in target.read_text(encoding="utf-8")


def test_completion_install_appends_through_symlinked_rc_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A symlinked RC file has the source line appended to its target.

    The RC append follows the symlink (opens the target), so a linked RC
    file is updated in place and the link is preserved.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    rc_target = fake_home / "real_bashrc"
    rc_target.write_text("# existing\n", encoding="utf-8")
    rc_path = fake_home / ".bashrc"
    rc_path.symlink_to(rc_target)

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["installed"] is True

    assert rc_path.is_symlink()
    lines = rc_target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# existing"
    assert "source ~/.ethscan_complete.bash" in lines


def test_completion_install_symlinked_script_to_directory_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A symlink whose target is a directory is rejected as a usage error.

    Mirrors ethscan.fileio._atomic_write: a symlink to a directory raises
    IsADirectoryError naming the link, which the CLI reports as exit 2.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    dir_target = fake_home / "a_dir"
    dir_target.mkdir()
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.symlink_to(dir_target)

    result = CliRunner().invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 2
    assert "Is a directory" in result.output or "directory" in result.output.lower()
    # The symlink and its directory target are left untouched.
    assert script_path.is_symlink()
    assert dir_target.is_dir()


def test_completion_install_script_updated_in_markdown_and_csv_reports(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The markdown/CSV install reports carry the ``script_updated`` field."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result1 = runner.invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result1.exit_code == 0, result1.output

    result2 = runner.invoke(
        cli,
        [
            "completion",
            "--install",
            "--shell",
            "bash",
            "--prog-name",
            "myprog",
            "--output-format",
            "markdown",
        ],
    )
    assert result2.exit_code == 0, result2.output
    assert "- **Script Updated:** Yes" in result2.output
    assert "the completion script was regenerated." in result2.output

    result3 = runner.invoke(
        cli,
        [
            "completion",
            "--install",
            "--shell",
            "bash",
            "--prog-name",
            "myprog",
            "--output-format",
            "csv",
        ],
    )
    assert result3.exit_code == 0, result3.output
    assert "script_updated,false" in result3.output.splitlines()


def test_completion_install_rejects_leading_hyphen_prog_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A leading hyphen is refused before any script or RC file is written.

    ``--prog-name=-foo`` is accepted by Click but cannot be embedded in the
    generated ``complete`` command: bash parses the leading hyphen as an
    option and the generated script fails when sourced. Regression for the
    install path that previously exited 0 and wrote a broken script.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "completion",
            "--install",
            "--shell",
            "bash",
            "--prog-name=-foo",
            "--output-format",
            "json",
        ],
    )
    assert result.exit_code == 2, result.output
    assert "Invalid program name" in result.output
    assert not (fake_home / ".ethscan_complete.bash").exists()
    assert not (fake_home / ".bashrc").exists()


def test_completion_install_invalid_shell(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install with invalid shell."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--shell", "powershell", "--output-format", "json"])
    assert result.exit_code != 0
    assert "Unsupported shell" in result.output or "not one of" in result.output


def test_completion_install_rc_file_is_directory_is_usage_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An RC path that is a directory is refused as a usage error (exit 2).

    Regression: ``install_completion`` raised ``IsADirectoryError`` from
    reading the RC file and only ``ValueError`` was converted, so the CLI
    leaked a raw traceback. An unusable install path must follow the same
    usage-error contract as an unusable ``--out``/``--init`` path.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    (fake_home / ".bashrc").mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    result = CliRunner().invoke(cli, ["completion", "--install", "--shell", "bash"])
    assert result.exit_code == 2, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "Traceback" not in result.output
    assert ".bashrc" in result.output


def test_completion_install_non_utf8_rc_file_succeeds(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An RC file with non-UTF-8 bytes installs instead of failing to decode.

    Regression: ``install_completion`` read the RC file with strict locale
    decoding, so a latin-1 byte in ``~/.bashrc`` made ``completion --install``
    exit 2 with a codec error (and left the completion script already
    written). The install must succeed, preserve the existing bytes exactly,
    and append only the source line. A second install reports
    ``already_installed``.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    (fake_home / ".bashrc").write_bytes(b"# caf\xff latin-1 comment\n")
    _monkeypatch_home(monkeypatch, fake_home)

    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["installed"] is True
    assert parsed["already_installed"] is False

    rc_bytes = (fake_home / ".bashrc").read_bytes()
    assert rc_bytes.startswith(b"# caf\xff latin-1 comment\n")
    assert b"source ~/.ethscan_complete.bash" in rc_bytes

    result2 = runner.invoke(
        cli, ["completion", "--install", "--shell", "bash", "--output-format", "json"]
    )
    assert result2.exit_code == 0, result2.output
    assert json.loads(result2.output)["already_installed"] is True


def test_completion_install_script_path_is_directory_is_usage_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A script path that is a directory is refused as a usage error (exit 2).

    Regression: writing the completion script raised ``IsADirectoryError``
    past the CLI's ``ValueError`` handler as a raw traceback.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    (fake_home / ".ethscan_complete.bash").mkdir()
    _monkeypatch_home(monkeypatch, fake_home)

    result = CliRunner().invoke(cli, ["completion", "--install", "--shell", "bash"])
    assert result.exit_code == 2, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "Traceback" not in result.output
    assert ".ethscan_complete.bash" in result.output


def test_completion_install_markdown_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install with markdown output."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--output-format", "markdown"])
    assert result.exit_code == 0, result.output
    assert "ethscan Completion Installation" in result.output
    assert "bash" in result.output


def test_completion_install_csv_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install with CSV output."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--output-format", "csv"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == "field,value"
    assert "shell,bash" in lines


def test_completion_install_with_out_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install with --out file."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    out_file = tmp_path / "install_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--output-format", "json", "--out", str(out_file)])
    assert result.exit_code == 0, result.output
    assert "Completion install report written" in result.output

    parsed = json.loads(out_file.read_text())
    assert parsed["shell"] == "bash"


def test_completion_install_default_output_is_human_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--install`` with no format emits the human-readable message, not JSON.

    Regression: previously the deprecated ``--format`` default of "json" leaked
    into the install path, so ``ethscan completion --install`` printed a JSON
    report instead of the documented "Completion for X installed" message.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "Completion for bash installed successfully."


def test_completion_install_out_default_writes_human_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--install --out`` with no format writes the human-readable message.

    Regression: previously ``--install --out FILE`` (no format) wrote the
    install report JSON into the file, because the install path's default
    output was the structured report while the non-install path's default was
    the raw script. ``--out`` is a structured-output opt-in, so with no format
    selected the file should hold the same human-readable message that would
    otherwise have been echoed to stdout.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    out_file = tmp_path / "install.txt"
    runner = CliRunner()
    result = runner.invoke(
        cli, ["completion", "--install", "--out", str(out_file)]
    )
    assert result.exit_code == 0, result.output
    assert "Completion install report written" in result.output
    assert out_file.read_text().strip() == "Completion for bash installed successfully."


def test_completion_install_out_explicit_format_writes_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--install --out FILE --output-format json`` writes the JSON report."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    out_file = tmp_path / "install.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "completion",
            "--install",
            "--output-format",
            "json",
            "--out",
            str(out_file),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Completion install report written" in result.output
    parsed = json.loads(out_file.read_text())
    assert parsed["shell"] == "bash"
    assert "message" in parsed


def test_completion_install_explicit_format_alias_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--install --format json`` (deprecated alias, explicit) still emits JSON."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--format", "json"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["shell"] == "bash"
    assert parsed["installed"] is True


def test_completion_install_explicit_positional_bash_overrides_detection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An explicit positional shell must be honored, not treated as auto-detect.

    Repro: with $SHELL pointing to zsh, `completion bash --install` must
    install for bash rather than auto-detecting zsh.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/zsh")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "bash", "--install"])
    assert result.exit_code == 0, result.output
    assert "bash" in result.output
    assert "zsh" not in result.output


def test_completion_install_no_shell_auto_detects_from_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without an explicit shell, --install should auto-detect from $SHELL."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/zsh")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install"])
    assert result.exit_code == 0, result.output
    assert "zsh" in result.output
    assert "bash" not in result.output


def test_completion_install_no_shell_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test --install when SHELL env var is not set and no --shell given."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.delenv("SHELL", raising=False)

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--install", "--output-format", "json"])
    assert result.exit_code != 0
    assert "Could not detect shell" in result.output


# ---------------------------------------------------------------------------
# Uninstall completion
# ---------------------------------------------------------------------------


def _run_completion_uninstall_cli(args: list[str]) -> Any:
    return CliRunner().invoke(cli, ["completion", "--uninstall"] + args)


def test_format_install_report_json() -> None:
    result = {
        "shell": "bash",
        "script_path": "~/.ethscan_complete.bash",
        "rc_file": "~/.bashrc",
        "installed": True,
        "already_installed": False,
        "script_updated": True,
        "message": "Completion for bash installed successfully.",
    }
    output = format_install_report_json(result)
    parsed = json.loads(output)
    assert parsed["shell"] == "bash"
    assert parsed["installed"] is True
    assert parsed["script_updated"] is True


def test_format_install_report_markdown() -> None:
    result = {
        "shell": "zsh",
        "script_path": "~/.ethscan_complete.zsh",
        "rc_file": "~/.zshrc",
        "installed": False,
        "already_installed": True,
        "script_updated": False,
        "message": "Completion for zsh was already installed.",
    }
    output = format_install_report_markdown(result)
    assert "ethscan Completion Installation" in output
    assert "- **Installed:** No" in output
    assert "- **Already Installed:** Yes" in output
    assert "- **Script Updated:** No" in output


def test_format_install_report_csv() -> None:
    result = {
        "shell": "fish",
        "script_path": "~/.config/fish/completions/ethscan.fish",
        "rc_file": "~/.config/fish/config.fish",
        "installed": True,
        "already_installed": False,
        "script_updated": True,
        "message": "Completion for fish installed successfully.",
    }
    output = format_install_report_csv(result)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "shell,fish" in lines
    assert "installed,true" in lines
    assert "script_updated,true" in lines


def test_format_uninstall_report_json() -> None:
    result = {
        "shell": "bash",
        "script_path": "~/.ethscan_complete.bash",
        "rc_file": "~/.bashrc",
        "uninstalled": True,
        "already_uninstalled": False,
        "script_removed": True,
        "message": "Completion for bash uninstalled successfully.",
    }
    output = format_uninstall_report_json(result)
    parsed = json.loads(output)
    assert parsed["shell"] == "bash"
    assert parsed["uninstalled"] is True
    assert parsed["script_removed"] is True


def test_format_uninstall_report_markdown() -> None:
    result = {
        "shell": "zsh",
        "script_path": "~/.ethscan_complete.zsh",
        "rc_file": "~/.zshrc",
        "uninstalled": False,
        "already_uninstalled": True,
        "script_removed": False,
        "message": "Completion for zsh was not installed.",
    }
    output = format_uninstall_report_markdown(result)
    assert "ethscan Completion Uninstallation" in output
    assert "- **Uninstalled:** No" in output
    assert "- **Already Uninstalled:** Yes" in output
    assert "- **Script Removed:** No" in output


def test_format_uninstall_report_csv() -> None:
    result = {
        "shell": "fish",
        "script_path": "~/.config/fish/completions/ethscan.fish",
        "rc_file": "~/.config/fish/config.fish",
        "uninstalled": True,
        "already_uninstalled": False,
        "script_removed": True,
        "message": "Completion for fish uninstalled successfully.",
    }
    output = format_uninstall_report_csv(result)
    lines = output.splitlines()
    assert lines[0] == "field,value"
    assert "shell,fish" in lines
    assert "uninstalled,true" in lines
    assert "script_removed,true" in lines


def test_uninstall_completion_removes_script_and_rc_line(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.write_text("#!/bin/bash\n_ethscan_completion()\n", encoding="utf-8")
    rc = fake_home / ".bashrc"
    rc.write_text("# other comment\nsource ~/.ethscan_complete.bash\n# more\n", encoding="utf-8")

    result = uninstall_completion(shell="bash", prog_name="ethscan")

    assert result["shell"] == "bash"
    assert result["script_removed"] is True
    assert result["uninstalled"] is True
    assert result["already_uninstalled"] is False
    assert not script_path.exists()
    remaining = rc.read_text(encoding="utf-8").splitlines()
    assert remaining == ["# other comment", "# more"]
    assert "source ~/.ethscan_complete.bash" not in "\n".join(remaining)


def test_uninstall_completion_already_uninstalled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    rc = fake_home / ".bashrc"
    rc.write_text("# unrelated only\n", encoding="utf-8")

    result = uninstall_completion(shell="bash", prog_name="ethscan")

    assert result["already_uninstalled"] is True
    assert result["uninstalled"] is False
    assert result["script_removed"] is False
    assert rc.read_text(encoding="utf-8") == "# unrelated only\n"


def test_uninstall_completion_script_removed_false_when_no_script(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    rc = fake_home / ".bashrc"
    rc.write_text("source ~/.ethscan_complete.bash\n", encoding="utf-8")

    result = uninstall_completion(shell="bash", prog_name="ethscan")

    assert result["script_removed"] is False
    assert result["uninstalled"] is True
    assert result["already_uninstalled"] is False
    assert "source ~/.ethscan_complete.bash" not in rc.read_text(encoding="utf-8")


def test_uninstall_completion_unsupported_shell_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported shell"):
        uninstall_completion(shell="powershell", prog_name="ethscan")


def test_uninstall_completion_cannot_detect_shell_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SHELL", raising=False)
    with pytest.raises(ValueError, match="Could not detect shell"):
        uninstall_completion(shell=None, prog_name="ethscan")


def test_completion_uninstall_auto_detect_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.write_text("#!/bin/bash\n_ethscan_completion()\n", encoding="utf-8")
    rc = fake_home / ".bashrc"
    rc.write_text("# other\nsource ~/.ethscan_complete.bash\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["shell"] == "bash"
    assert parsed["uninstalled"] is True
    assert parsed["script_removed"] is True
    assert not script_path.exists()
    assert "source ~/.ethscan_complete.bash" not in rc.read_text(encoding="utf-8")


def test_completion_uninstall_explicit_shell_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    script_path = fake_home / ".ethscan_complete.zsh"
    script_path.write_text("# zsh comp\n", encoding="utf-8")
    rc = fake_home / ".zshrc"
    rc.write_text("source ~/.ethscan_complete.zsh\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--shell", "zsh", "--output-format", "json"])
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["shell"] == "zsh"
    assert parsed["uninstalled"] is True
    assert parsed["script_removed"] is True
    assert not script_path.exists()


def test_completion_uninstall_fish(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    script_path = fake_home / ".config/fish/completions/ethscan.fish"
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text("complete ethscan\n", encoding="utf-8")
    rc = fake_home / ".config/fish/config.fish"
    rc.parent.mkdir(parents=True, exist_ok=True)
    rc.write_text("source ~/.config/fish/completions/ethscan.fish\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--shell", "fish", "--output-format", "json"])
    assert result.exit_code == 0, result.output

    parsed = json.loads(result.output)
    assert parsed["shell"] == "fish"
    assert parsed["uninstalled"] is True
    assert parsed["script_removed"] is True
    assert not script_path.exists()


def test_completion_uninstall_already_uninstalled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    rc = fake_home / ".bashrc"
    rc.write_text("# unrelated only\n", encoding="utf-8")

    runner = CliRunner()
    result1 = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result1.exit_code == 0, result1.output
    assert json.loads(result1.output)["already_uninstalled"] is True
    assert json.loads(result1.output)["uninstalled"] is False

    result2 = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result2.exit_code == 0, result2.output
    assert json.loads(result2.output)["already_uninstalled"] is True


def test_uninstall_completion_rc_source_line_no_trailing_newline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An RC file holding the source line without a trailing newline still
    has it removed, exercising the ``rc_content.endswith("\\n")`` false path.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    rc = fake_home / ".bashrc"
    rc.write_text("source ~/.ethscan_complete.bash", encoding="utf-8")

    result = uninstall_completion(shell="bash", prog_name="ethscan")

    assert result["uninstalled"] is True
    assert result["already_uninstalled"] is False
    assert result["script_removed"] is False
    assert rc.read_text(encoding="utf-8") == ""


def test_completion_uninstall_rc_line_removed_others_preserved(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.write_text("#!/bin/bash\n", encoding="utf-8")
    rc = fake_home / ".bashrc"
    rc.write_text("# keep me\nsource ~/.ethscan_complete.bash\n# keep me too\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["uninstalled"] is True
    assert parsed["script_removed"] is True

    remaining = rc.read_text(encoding="utf-8").splitlines()
    assert remaining == ["# keep me", "# keep me too"]
    assert "source ~/.ethscan_complete.bash" not in "\n".join(remaining)


def test_completion_uninstall_script_removed_false_when_no_script(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    rc = fake_home / ".bashrc"
    rc.write_text("source ~/.ethscan_complete.bash\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["script_removed"] is False
    assert parsed["uninstalled"] is True
    assert parsed["already_uninstalled"] is False


def test_completion_uninstall_preserves_crlf_line_endings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Removing the source line leaves CRLF line endings intact.

    Regression: the RC was read as text (universal newlines) and rewritten
    with LF, silently converting a CRLF ``.bashrc`` to LF.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    rc = fake_home / ".bashrc"
    rc.write_bytes(b"# keep me\r\nsource ~/.ethscan_complete.bash\r\n# keep me too\r\n")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["uninstalled"] is True
    assert parsed["script_removed"] is False

    assert rc.read_bytes() == b"# keep me\r\n# keep me too\r\n"


def test_completion_uninstall_preserves_non_utf8_bytes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Removing the source line preserves non-UTF-8 bytes in the RC.

    Regression: the RC was decoded with errors="replace" and rewritten,
    replacing latin-1 bytes with U+FFFD.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    rc = fake_home / ".bashrc"
    rc.write_bytes(b"# caf\xe9 comment\r\nsource ~/.ethscan_complete.bash\r\n")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["uninstalled"] is True

    assert rc.read_bytes() == b"# caf\xe9 comment\r\n"


def test_completion_uninstall_leaves_rc_untouched_without_source_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without the source line the RC file is not rewritten at all.

    Pins the no-op path: an already-uninstalled RC keeps its exact bytes
    (CRLF and non-UTF-8 included) and mtime rather than being normalized.
    """
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    rc = fake_home / ".bashrc"
    original = b"# caf\xe9\r\nsource other\r\n"
    rc.write_bytes(original)
    os.utime(rc, ns=(1_000_000_000, 1_000_000_000))

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code == 0, result.output
    parsed = json.loads(result.output)
    assert parsed["uninstalled"] is False
    assert parsed["already_uninstalled"] is True

    assert rc.read_bytes() == original
    assert rc.stat().st_mtime_ns == 1_000_000_000


def test_completion_uninstall_explicit_positional_overrides_detection(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/zsh")
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.write_text("#!/bin/bash\n", encoding="utf-8")
    rc = fake_home / ".bashrc"
    rc.write_text("source ~/.ethscan_complete.bash\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "bash", "--uninstall"])
    assert result.exit_code == 0, result.output
    assert "bash" in result.output
    assert "zsh" not in result.output


def test_completion_uninstall_no_shell_auto_detects_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/zsh")
    script_path = fake_home / ".ethscan_complete.zsh"
    script_path.write_text("# zsh\n", encoding="utf-8")
    rc = fake_home / ".zshrc"
    rc.write_text("source ~/.ethscan_complete.zsh\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall"])
    assert result.exit_code == 0, result.output
    assert "zsh" in result.output
    assert "bash" not in result.output


def test_completion_uninstall_no_shell_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.delenv("SHELL", raising=False)

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json"])
    assert result.exit_code != 0
    assert "Could not detect shell" in result.output


def test_completion_uninstall_invalid_shell(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--shell", "powershell", "--output-format", "json"])
    assert result.exit_code != 0
    assert "Unsupported shell" in result.output or "not one of" in result.output


def test_completion_uninstall_markdown_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.write_text("#!/bin/bash\n", encoding="utf-8")
    rc = fake_home / ".bashrc"
    rc.write_text("source ~/.ethscan_complete.bash\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "markdown"])
    assert result.exit_code == 0, result.output
    assert "ethscan Completion Uninstallation" in result.output
    assert "bash" in result.output


def test_completion_uninstall_csv_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    script_path = fake_home / ".ethscan_complete.bash"
    script_path.write_text("#!/bin/bash\n", encoding="utf-8")
    rc = fake_home / ".bashrc"
    rc.write_text("source ~/.ethscan_complete.bash\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "csv"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == "field,value"
    assert "shell,bash" in lines
    assert "uninstalled,true" in lines


def test_completion_uninstall_with_out_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    out_file = tmp_path / "uninstall_report.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json", "--out", str(out_file)])
    assert result.exit_code == 0, result.output
    assert "Completion uninstall report written" in result.output
    parsed = json.loads(out_file.read_text())
    assert parsed["shell"] == "bash"


def test_completion_uninstall_default_output_is_human_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "Completion for bash uninstalled successfully."


def test_completion_uninstall_out_default_writes_human_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    out_file = tmp_path / "uninstall.txt"
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--out", str(out_file)])
    assert result.exit_code == 0, result.output
    assert "Completion uninstall report written" in result.output
    assert out_file.read_text().strip() == "Completion for bash uninstalled successfully."


def test_completion_uninstall_out_explicit_format_writes_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _monkeypatch_home(monkeypatch, fake_home)
    monkeypatch.setenv("SHELL", "/bin/bash")
    out_file = tmp_path / "uninstall.json"
    runner = CliRunner()
    result = runner.invoke(cli, ["completion", "--uninstall", "--output-format", "json", "--out", str(out_file)])
    assert result.exit_code == 0, result.output
    assert "Completion uninstall report written" in result.output
    parsed = json.loads(out_file.read_text())
    assert parsed["shell"] == "bash"
    assert "message" in parsed


def test_completion_install_and_uninstall_together_exit_2() -> None:
    result = CliRunner().invoke(cli, ["completion", "--install", "--uninstall"])
    assert result.exit_code == 2, result.output
    assert "Cannot use --install and --uninstall together" in result.output
