"""Tests for the version module."""

from __future__ import annotations

import subprocess
import types
import sys
from importlib import metadata
from typing import Any, cast

from unittest.mock import MagicMock

import pytest

from ethscan.version import (
    _collect_version_data,
    _get_git_info,
    format_version_report_csv,
    format_version_report_json,
    format_version_report_markdown,
    get_version_data,
)


def test_collect_version_data_structure() -> None:
    """Test that version data has the expected structure."""
    data = _collect_version_data()
    assert isinstance(data, dict)
    assert "version" in data
    assert "python" in data
    assert "platform" in data
    assert "architecture" in data
    assert "dependencies" in data
    assert "config_file" in data
    assert "cache_directory" in data
    assert isinstance(data["dependencies"], dict)
    assert "click" in data["dependencies"]
    assert "pyyaml" in data["dependencies"]
    assert "dnspython" in data["dependencies"]


def test_collect_version_data_git_info() -> None:
    """Test that git info is included when available."""
    data = _collect_version_data()
    # Git info may or may not be available depending on environment
    if "git" in data:
        git_info = data["git"]
        assert isinstance(git_info, dict)
        assert "commit" in git_info
        assert "commit_date" in git_info
        assert len(git_info["commit"]) == 40  # Full SHA-1 hash
        assert git_info["commit_date"]


def test_format_version_report_json() -> None:
    """Test JSON formatter."""
    data = _collect_version_data()
    output = format_version_report_json(data)
    assert output.startswith("{")
    assert not output.endswith("\n")
    assert '"version":' in output
    assert '"python":' in output


def test_format_version_report_markdown() -> None:
    """Test Markdown formatter."""
    data = _collect_version_data()
    output = format_version_report_markdown(data)
    assert output.startswith("# ethscan Version Report")
    assert "**Version:**" in output
    assert "## Dependencies" in output
    assert "## Configuration" in output
    # Git section may or may not be present
    if "git" in data:
        assert "## Git" in output
        assert "**Commit:**" in output
        assert "**Commit Date:**" in output


def test_format_version_report_csv() -> None:
    """Test CSV formatter."""
    data = _collect_version_data()
    output = format_version_report_csv(data)
    lines = output.strip().splitlines()
    assert lines[0] == "key,value"
    # Check for required fields
    keys = {line.split(",")[0] for line in lines[1:]}
    assert "version" in keys
    assert "python" in keys
    assert "platform" in keys
    assert "architecture" in keys
    assert "config_file" in keys
    assert "cache_directory" in keys
    # Git fields may or may not be present
    if "git" in data:
        assert "git.commit" in keys
        assert "git.commit_date" in keys


def test_formatters_handle_hostile_input() -> None:
    """Test that formatters handle hostile input gracefully."""
    # All formatters should handle non-dict input
    for formatter in [format_version_report_json, format_version_report_markdown, format_version_report_csv]:
        result = formatter("not a dict")
        assert isinstance(result, str)
        assert result != ""

    result = formatter(None)
    assert isinstance(result, str)
    assert result != ""

    result = formatter([1, 2, 3])
    assert isinstance(result, str)
    assert result != ""


def test_formatters_handle_hostile_nested_fields() -> None:
    """A hostile ``dependencies``/``git`` value must not crash the formatters.

    The version formatters read ``dependencies`` and ``git`` as nested dicts.
    A report whose one of those fields is a non-mapping (a str, list, number,
    bytes, None, NaN) must still render as a string, matching the repo-wide
    formatter hostile contract enforced by
    ``tests/test_all_formatters_hostile_contract.py``.
    """
    hostile_values: list[object] = [None, 1, "x", [], b"bytes", float("nan")]
    formatters = [
        format_version_report_json,
        format_version_report_markdown,
        format_version_report_csv,
    ]
    for field in ("dependencies", "git"):
        for hostile in hostile_values:
            data = {"version": "0.1.0", field: hostile}
            for formatter in formatters:
                result = formatter(data)
                assert isinstance(result, str), (
                    f"{formatter.__name__} returned {type(result).__name__} "
                    f"for {field}={hostile!r}"
                )
                assert result != ""


def test_get_version_data_returns_collect_result() -> None:
    """Test that get_version_data delegates to _collect_version_data."""
    data = get_version_data()
    assert isinstance(data, dict)
    assert "version" in data


def test_get_git_info_nonzero_returncode_omits_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nonzero git return code omits the commit key."""
    mock_result = MagicMock()
    mock_result.returncode = 1
    mock_result.stdout = "deadbeef"
    monkeypatch.setattr("ethscan.version.subprocess.run", lambda *a, **k: mock_result)
    info = _get_git_info()
    assert "commit" not in info


def test_get_git_info_nonzero_returncode_omits_commit_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nonzero git return code omits the commit_date key."""
    mock_result = MagicMock()
    mock_result.returncode = 2
    mock_result.stdout = "2024-01-01"
    monkeypatch.setattr("ethscan.version.subprocess.run", lambda *a, **k: mock_result)
    info = _get_git_info()
    assert "commit_date" not in info


def test_get_git_info_subprocess_error_omits_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    """subprocess.SubprocessError is swallowed and commit is omitted."""
    def _raise(*a: Any, **k: Any) -> None:
        raise subprocess.SubprocessError("boom")
    monkeypatch.setattr("ethscan.version.subprocess.run", _raise)
    info = _get_git_info()
    assert "commit" not in info
    assert "commit_date" not in info


def test_get_git_info_oserror_omits_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    """OSError is swallowed and commit is omitted."""
    def _raise(*a: Any, **k: Any) -> None:
        raise OSError("no git")
    monkeypatch.setattr("ethscan.version.subprocess.run", _raise)
    info = _get_git_info()
    assert "commit" not in info
    assert "commit_date" not in info


def test_get_git_info_zero_returncode_includes_commit_and_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """Returncode 0 includes the stripped commit and commit_date.

    The nonzero/exception paths below were mocked, but the success
    assignments were only covered when the ambient checkout had a ``.git``
    directory: a full-suite run from an extracted sdist (no ``.git``)
    reproduced them as the sole coverage misses. Mocking returncode 0 makes
    the 100% gate independent of the environment.
    """
    def _fake_run(*a: Any, **k: Any) -> MagicMock:
        result = MagicMock()
        result.returncode = 0
        command = a[0] if a else k.get("args", [])
        result.stdout = "a" * 40 + "\n" if "rev-parse" in command else "2024-01-01 00:00:00 +0000\n"
        return result

    monkeypatch.setattr("ethscan.version.subprocess.run", _fake_run)
    info = _get_git_info()
    assert info == {"commit": "a" * 40, "commit_date": "2024-01-01 00:00:00 +0000"}


def test_collect_version_data_omits_git_key_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty git info omits the git key from version data."""
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert "git" not in data


def test_collect_version_data_includes_git_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-empty git info includes the git key."""
    monkeypatch.setattr(
        "ethscan.version._get_git_info",
        lambda: {"commit": "abc", "commit_date": "2024"},
    )
    data = _collect_version_data()
    assert data["git"] == {"commit": "abc", "commit_date": "2024"}


def test_collect_version_data_click_package_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """click package metadata missing falls back to 'unknown'."""
    def _raise(*a: Any, **k: Any) -> None:
        raise metadata.PackageNotFoundError("click")
    monkeypatch.setattr("ethscan.version.metadata.version", _raise)
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["click"] == "unknown"


def test_collect_version_data_click_version_matches_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    """click version is read from package metadata, not the deprecated __version__."""
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["click"] == metadata.version("click")


def test_collect_version_data_yaml_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """yaml ImportError falls back to 'unknown'."""
    monkeypatch.setitem(sys.modules, "yaml", None)
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["pyyaml"] == "unknown"


def test_collect_version_data_dns_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """dns ImportError falls back to 'not installed'."""
    monkeypatch.setitem(sys.modules, "dns", None)
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["dnspython"] == "not installed"


def test_collect_version_data_dns_no_version_info(monkeypatch: pytest.MonkeyPatch) -> None:
    """dns with no version information falls back to 'not installed'."""
    module = MagicMock(spec=[])  # no __version__ and no version submodule
    monkeypatch.setitem(sys.modules, "dns", module)
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["dnspython"] == "not installed"


def test_collect_version_data_dns_version_module_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dnspython exposes its version via dns.version.version, not dns.__version__."""
    fake_version = MagicMock()
    fake_version.version = "2.9.2"
    fake_dns = MagicMock(spec=["version"])
    fake_dns.version = fake_version
    monkeypatch.setitem(sys.modules, "dns", fake_dns)
    monkeypatch.setitem(sys.modules, "dns.version", fake_version)
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["dnspython"] == "2.9.2"
    assert not hasattr(fake_dns, "__version__")


def test_format_version_report_json_handles_empty_git() -> None:
    """JSON formatter omits git when absent."""
    data = _collect_version_data()
    data.pop("git", None)
    output = format_version_report_json(data)
    assert '"git"' not in output


def test_format_version_report_csv_handles_empty_git() -> None:
    """CSV formatter omits git rows when absent."""
    data = _collect_version_data()
    data.pop("git", None)
    output = format_version_report_csv(data)
    assert "git.commit" not in output
    assert "git.commit_date" not in output


def test_format_version_report_csv_has_no_trailing_newline() -> None:
    """CSV formatter strips the trailing newline like every other CSV helper.

    ``csv.writer`` terminates each row with ``\r\n``; all sibling
    ``format_*_report_csv`` helpers return ``...getvalue().rstrip("\r\n")`` so
    the returned string carries no trailing newline. ``version`` was the lone
    outlier, so pin the shared contract to prevent a regression.
    """
    data = _collect_version_data()
    output = format_version_report_csv(data)
    assert not output.endswith("\n")
    assert not output.endswith("\r")
    # The stripped output is exactly the raw CSV minus its final terminator.
    assert output == output.rstrip("\r\n")


def test_format_version_report_json_has_no_trailing_newline() -> None:
    """JSON formatter returns bare ``json.dumps`` like every other JSON helper.

    All sibling ``format_*_report_json`` helpers return ``json.dumps(...)``
    with no trailing newline; ``version`` was the lone outlier (it appended
    ``+ "\\n"``). Pin the shared contract to prevent a regression.
    """
    data = _collect_version_data()
    output = format_version_report_json(data)
    assert not output.endswith("\n")
    assert not output.endswith("\r")
    assert output == output.rstrip("\n")


def test_format_version_report_markdown_handles_empty_git() -> None:
    """Markdown formatter omits Git section when absent."""
    data = _collect_version_data()
    data.pop("git", None)
    output = format_version_report_markdown(data)
    assert "## Git" not in output


def test_collect_version_data_dns_version_precedence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dns.version.version takes precedence over a stale dns.__version__."""
    fake_version = cast(Any, types.ModuleType("dns.version"))
    fake_version.version = "2.9.2"
    fake_dns = cast(Any, types.ModuleType("dns"))
    fake_dns.__version__ = "9.9.9"
    fake_dns.version = fake_version
    monkeypatch.setitem(sys.modules, "dns", fake_dns)
    monkeypatch.setitem(sys.modules, "dns.version", fake_version)
    monkeypatch.setattr("ethscan.version._get_git_info", lambda: {})
    data = _collect_version_data()
    assert data["dependencies"]["dnspython"] == "2.9.2"
    assert fake_dns.__version__ == "9.9.9"
