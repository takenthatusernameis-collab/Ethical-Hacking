#!/usr/bin/env python3
"""Verify that README command/option documentation matches the Click CLI.

Exit status is 0 when the README is in sync and 1 when any drift is found.
The same checks are mirrored by ``tests/test_readme_sync.py``; this script is
the standalone/manual equivalent and can be run from any working directory in
a checkout (``python /path/to/check_readme.py``).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import click  # noqa: E402

from ethscan.cli import cli  # noqa: E402

# Matches the bullet style used throughout the README:
#   - **<label>: `cmd` command ...
_COMMAND_BULLET = re.compile(
    r"^-\s+\*\*[^:]+:\s+`([a-z0-9]+)`\s+command",
    re.MULTILINE,
)

# Matches a long CLI option token such as ``--output-format`` inside a README
# bullet. Lowercase to match the toolkit's option naming convention.
_OPTION_TOKEN = re.compile(r"--[a-z0-9][a-z0-9-]*")

README_PATH = Path(__file__).resolve().parent / "README.md"


def readme_bullets(readme: str) -> dict[str, str]:
    """Map each documented command to its README bullet line."""
    bullets: dict[str, str] = {}
    for line in readme.splitlines():
        match = _COMMAND_BULLET.match(line)
        if match:
            bullets[match.group(1)] = line
    return bullets


def cli_options(command: click.Command) -> set[str]:
    """Every long option Click exposes for *command*, excluding ``--help``."""
    options: set[str] = set()
    for param in command.params:
        options.update(param.opts)
        options.update(param.secondary_opts)
    options.discard("--help")
    return {opt for opt in options if opt.startswith("--")}


def collect_drift(readme: str) -> list[str]:
    """Return a list of README/CLI drift problems (empty when in sync)."""
    bullets = readme_bullets(readme)
    commands = set(cli.commands)
    problems: list[str] = []

    for command in sorted(commands - bullets.keys()):
        problems.append(f"CLI command not documented in README: {command}")
    for command in sorted(bullets.keys() - commands):
        problems.append(f"README documents unknown CLI command: {command}")

    documented = {
        command: set(_OPTION_TOKEN.findall(line))
        for command, line in bullets.items()
    }
    for name, registered in cli.commands.items():
        missing = sorted(cli_options(registered) - documented.get(name, set()))
        if missing:
            problems.append(
                f"CLI options missing from README bullet for {name}: {missing}"
            )
    for name, options in documented.items():
        registered_command = cli.commands.get(name)
        if registered_command is None:
            continue  # unknown commands are covered by the presence check
        unknown = sorted(options - cli_options(registered_command))
        if unknown:
            problems.append(
                f"README documents options the CLI does not expose for {name}: "
                f"{unknown}"
            )
    return problems


def main() -> int:
    try:
        readme = README_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Error: cannot read {README_PATH}: {exc}", file=sys.stderr)
        return 2

    bullets = readme_bullets(readme)
    problems = collect_drift(readme)
    print(f"README commands: {len(bullets)}")
    print(f"CLI commands: {len(cli.commands)}")
    if problems:
        for problem in problems:
            print(f"DRIFT: {problem}")
        return 1
    print("No drift (README and CLI agree).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())