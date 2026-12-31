"""Regression tests locking the deliberate ``config --set`` / ``--validate`` contract.

``config --set`` is a permissive writer: it accepts any JSON value and exits 0
for a writable config. ``config --validate`` is the gate that reports invalid
configured values (exit 1). These tests pin that split so a later change cannot
silently make --set reject values (which would break the round-trip contract
covered by tests/test_config_set_roundtrip_fuzz.py) or let --validate miss a
value it currently rejects.
"""

from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from ethscan import cli


def _isolate_config_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")


def _invoke(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *args: str,
) -> Result:
    _isolate_config_home(monkeypatch, tmp_path)
    return CliRunner().invoke(
        cli.cli, ["config", "--config", str(tmp_path / "cfg.yaml"), *args]
    )


def _no_backup(tmp_path: Path) -> bool:
    return not any(child.suffix == ".bak" for child in tmp_path.iterdir())


def test_set_permissive_writer_accepts_invalid_default_format(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("defaults:\n  format: json\n")
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg), "--set", "defaults.format=bogus"],
    )
    assert result.exit_code == 0, result.output
    assert "bogus" in cfg.read_text()


def test_set_permissive_writer_accepts_invalid_default_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg), "--set", "defaults.timeout=notanumber"],
    )
    assert result.exit_code == 0, result.output
    assert "notanumber" in cfg.read_text()


def test_set_permissive_writer_accepts_invalid_command_ports(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("commands:\n  scan:\n    ports: common\n")
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg), "--set", "commands.scan.ports=notaport"],
    )
    assert result.exit_code == 0, result.output
    assert "notaport" in cfg.read_text()


def test_set_writes_and_then_validate_rejects(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """--set succeeds, then --validate flags the same invalid value (exit 1)."""
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("defaults:\n  format: json\n")
    set_result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg), "--set", "defaults.format=bogus"]
    )
    assert set_result.exit_code == 0, set_result.output
    validate = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg), "--validate", "--format", "json"],
    )
    assert validate.exit_code == 1, validate.output
    assert "Invalid value for 'format'" in validate.output


def test_set_still_refuses_unparseable_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("defaults:\n  timeout: [\n")
    before = cfg.read_bytes()
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg), "--set", "defaults.timeout=9"]
    )
    assert result.exit_code == 2, result.output
    assert cfg.read_bytes() == before
    assert _no_backup(tmp_path)


def test_set_valid_value_still_writes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("defaults:\n  timeout: 5.0\n")
    before = cfg.read_bytes()
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg), "--set", "defaults.timeout=9"]
    )
    assert result.exit_code == 0, result.output
    assert cfg.read_bytes() != before
