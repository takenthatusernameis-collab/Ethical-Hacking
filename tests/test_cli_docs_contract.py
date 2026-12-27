"""Executable contract checks for the README specification.

``check_readme.py`` verifies that every README command exists in the CLI and
vice versa, but it does not check options. These tests close that gap in both
directions and pin the package to the minimum Python version declared in
``pyproject.toml``.

The README is a development-time document next to the source tree. When the
package is installed without it (for example from a bare wheel), the README
contract tests skip; the Python contract test still runs against the installed
package source.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from click import Command, Group

import ethscan
from ethscan.cli import cli

_FLAG_RE = re.compile(r"--[a-z0-9][a-z0-9-]*")
_COMMAND_BULLET_RE = re.compile(
    r"^- \*\*[^:\n]+:\s+`([a-z0-9]+)`\s+command", re.MULTILINE
)
_BACKTICK_RE = re.compile(r"`([^`]+)`")

#: APIs introduced after the declared minimum (Python 3.10).
_FORBIDDEN_APIS: dict[tuple[str, str | None], str] = {
    ("tomllib", None): "tomllib",
    ("datetime", "UTC"): "datetime.UTC",
    ("typing", "Self"): "typing.Self",
    ("typing", "override"): "typing.override",
    ("asyncio", "TaskGroup"): "asyncio.TaskGroup",
}


def _readme_text() -> str:
    readme = Path(__file__).resolve().parents[1] / "README.md"
    if not readme.is_file():
        pytest.skip(f"README.md not found at {readme}; docs contract not applicable")
    return readme.read_text(encoding="utf-8")


def _command_flags(command: Command) -> set[str]:
    flags: set[str] = set()
    for param in command.params:
        opts = list(getattr(param, "opts", ()) or ())
        opts += list(getattr(param, "secondary_opts", ()) or ())
        flags.update(opt for opt in opts if opt.startswith("--"))
    return flags


def _all_flags() -> dict[str, set[str]]:
    assert isinstance(cli, Group)
    flags = {"__global__": _command_flags(cli)}
    for name, command in cli.commands.items():
        flags[name] = _command_flags(command)
    return flags


def _attribute(line: str, commands: set[str]) -> str | None:
    tokens = _BACKTICK_RE.findall(line)
    for token in tokens:
        if token in commands:
            return token
    for token in tokens:
        words = token.split()
        if words and words[0] in commands:
            return words[0]
    return None


def _readme_contract(
    text: str,
) -> tuple[set[str], dict[str, set[str]]]:
    commands = set(cli.commands)
    readme_commands = set(_COMMAND_BULLET_RE.findall(text))
    documented: dict[str, set[str]] = {name: set() for name in commands}
    for line in text.splitlines():
        if not line.startswith("- **"):
            continue
        owner = _attribute(line, commands)
        if owner is None:
            continue
        documented[owner].update(_FLAG_RE.findall(line))
    return readme_commands, documented


@pytest.fixture(scope="module")
def contract() -> tuple[set[str], dict[str, set[str]], dict[str, set[str]]]:
    text = _readme_text()
    readme_commands, documented = _readme_contract(text)
    return readme_commands, documented, _all_flags()


def test_readme_commands_match_cli(
    contract: tuple[set[str], dict[str, set[str]], dict[str, set[str]]],
) -> None:
    readme_commands, _, _ = contract
    assert readme_commands == set(cli.commands)


def test_readme_flags_exist_on_cli(
    contract: tuple[set[str], dict[str, set[str]], dict[str, set[str]]],
) -> None:
    _, documented, flags = contract
    global_flags = flags["__global__"]
    missing = {
        command: sorted(flag for flag in documented[command] if flag not in flags[command] and flag not in global_flags)
        for command in documented
    }
    missing = {command: sorted(set(values)) for command, values in missing.items() if values}
    assert not missing, f"README flags missing from the CLI: {missing}"


def test_cli_flags_documented_in_readme(
    contract: tuple[set[str], dict[str, set[str]], dict[str, set[str]]],
) -> None:
    _, documented, flags = contract
    global_flags = flags["__global__"]
    undocumented = {
        command: sorted(
            flag
            for flag in flags[command] - global_flags
            if flag not in documented[command]
        )
        for command in flags
        if command != "__global__"
    }
    undocumented = {
        command: sorted(set(values))
        for command, values in undocumented.items()
        if values
    }
    assert not undocumented, f"CLI flags missing from the README: {undocumented}"


def test_global_flags_documented_somewhere(
    contract: tuple[set[str], dict[str, set[str]], dict[str, set[str]]],
) -> None:
    _, documented, flags = contract
    covered = set().union(*documented.values())
    missing = sorted(
        flag
        for flag in flags["__global__"]
        if flag not in {"--help", "--version"} and flag not in covered
    )
    assert not missing, f"Global CLI flags missing from the README: {missing}"


def _package_source() -> Path:
    origin = ethscan.__file__
    assert origin is not None
    return Path(origin).resolve().parent


def _minimum_python_issues() -> list[str]:
    issues: list[str] = []
    for path in sorted(_package_source().glob("*.py")):
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path), feature_version=(3, 10))
        except SyntaxError as exc:
            issues.append(f"{path.name}:{exc.lineno}: {exc.msg}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if (alias.name, None) in _FORBIDDEN_APIS:
                        issues.append(f"{path.name}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module and (node.module, None) in _FORBIDDEN_APIS:
                    issues.append(f"{path.name}:{node.lineno}: from {node.module} import ...")
                for alias in node.names:
                    if (node.module, alias.name) in _FORBIDDEN_APIS:
                        issues.append(
                            f"{path.name}:{node.lineno}: "
                            f"from {node.module} import {alias.name}"
                        )
            elif isinstance(node, ast.Attribute):
                value = node.value
                if (
                    isinstance(value, ast.Name)
                    and (value.id, node.attr) in _FORBIDDEN_APIS
                ):
                    issues.append(f"{path.name}:{node.lineno}: {value.id}.{node.attr}")
    return issues


def test_package_source_matches_declared_minimum_python() -> None:
    issues = _minimum_python_issues()
    assert not issues, (
        "code uses syntax or APIs newer than the declared minimum Python 3.10: "
        f"{issues}"
    )