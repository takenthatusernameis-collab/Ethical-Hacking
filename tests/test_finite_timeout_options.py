"""Regression guard: non-finite timeout values are usage errors.

Every timeout option is declared with a lower bound (``x>=0.001``), but
click's range check compares with ``<``/``>``: every comparison with NaN
is false and ``+inf`` satisfies any lower bound, so ``--timeout nan`` and
``--timeout inf`` were accepted. They reached the socket layer (which
reported errors such as ``Invalid value NaN (not a number)`` and
``timestamp out of range for platform time_t``) and were echoed into the
JSON report as the bare literals ``NaN``/``Infinity``, which are not
valid JSON.

The bounded float options now use ``_FiniteFloatRange``, which refuses
non-finite values after the range check. This module walks every such
option on the command line, and also through a config file, whose values
are checked through the same converter.
"""
from __future__ import annotations

import click
import pytest
import yaml
from click.testing import CliRunner
from pathlib import Path

import ethscan.cli as cli_module
from ethscan.cli import cli

#: Spellings that ``float()`` turns into a non-finite value. ``-inf`` is
#: already refused by the lower bound; it is included so every spelling
#: is pinned to a usage error.
NONFINITE_TOKENS = ("nan", "inf", "-inf", "1e400")

FINITE_MESSAGE = "is not a finite number"
RANGE_MESSAGE = "is not in the range x>=0.001"


def _bounded_float_pairs() -> list[tuple[str, str]]:
    """Return ``(command, option_flag)`` for every bounded float option."""
    pairs: list[tuple[str, str]] = []
    for name, command in cli.commands.items():
        for param in command.params:
            if not isinstance(param.type, click.FloatRange):
                continue
            if param.type.min != 0.001 or not param.opts:
                continue
            pairs.append((name, param.opts[0]))
    return sorted(pairs)


def test_every_bounded_float_option_uses_the_finite_range() -> None:
    """No bounded float option may fall back to plain ``FloatRange``."""
    pairs = _bounded_float_pairs()
    # Guard the enumeration itself: 43 ``--timeout`` options plus
    # ``--http-timeout`` and ``--service-timeout`` at the time of writing.
    assert len(pairs) >= 45, f"only found {len(pairs)} bounded float options"
    for name, _flag in pairs:
        command = cli.commands[name]
        for param in command.params:
            if isinstance(param.type, click.FloatRange) and param.type.min == 0.001:
                assert isinstance(param.type, cli_module._FiniteFloatRange), (
                    f"{name} {param.opts[0]} accepts non-finite values"
                )


def test_finite_float_range_convert() -> None:
    """The converter accepts finite in-range values and refuses the rest."""
    converter = cli_module._FiniteFloatRange(min=0.001)
    assert converter.convert("0.001", None, None) == 0.001
    assert converter.convert("2.5", None, None) == 2.5
    assert converter.convert(2.5, None, None) == 2.5
    for token in NONFINITE_TOKENS:
        with pytest.raises(click.UsageError):
            converter.convert(token, None, None)
    for value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(click.UsageError):
            converter.convert(value, None, None)
    # The documented lower bound still applies to finite values.
    with pytest.raises(click.UsageError, match="is not in the range"):
        converter.convert("0", None, None)


def _expected_message(token: str) -> str:
    """The refusal a non-finite token gets: ``-inf`` trips the bound first."""
    return RANGE_MESSAGE if token == "-inf" else FINITE_MESSAGE


def test_nonfinite_timeout_option_is_a_usage_error() -> None:
    """A non-finite timeout is refused before the command runs (exit 2)."""
    runner = CliRunner()
    for command, option in _bounded_float_pairs():
        for token in NONFINITE_TOKENS:
            result = runner.invoke(
                cli, [command, "--target", "127.0.0.1", option, token]
            )
            where = f"{command} {option} {token}"
            assert result.exit_code == 2, (
                f"{where}: expected exit code 2, got {result.exit_code}\n"
                f"{result.output}"
            )
            assert isinstance(result.exception, SystemExit), (
                f"{where}: leaked {result.exception!r} instead of a usage error"
            )
            assert "Traceback (most recent call last)" not in result.output, (
                f"{where}: leaked a traceback\n{result.output}"
            )
            assert f"Error: Invalid value for '{option}':" in result.output, (
                f"{where}: wrong option named\n{result.output}"
            )
            assert _expected_message(token) in result.output, (
                f"{where}: wrong refusal message\n{result.output}"
            )


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_timeout_in_config_file_is_a_usage_error(tmp_path: Path, value: float) -> None:
    """A non-finite timeout from the config file is refused the same way."""
    path = tmp_path / "ethscan.yaml"
    path.write_text(
        yaml.safe_dump({"commands": {"ping": {"timeout": value}}}),
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        cli,
        [
            "--config",
            str(path),
            "ping",
            "--target",
            "127.0.0.1",
            "--count",
            "1",
        ],
    )
    assert result.exit_code == 2, (
        f"config timeout {value!r}: expected exit code 2, got "
        f"{result.exit_code}\n{result.output}"
    )
    assert "Traceback (most recent call last)" not in result.output, (
        f"config timeout {value!r}: leaked a traceback\n{result.output}"
    )
    assert "is not a finite number" in result.output or (
        "is not in the range" in result.output
    ), f"config timeout {value!r}: wrong refusal message\n{result.output}"
    assert "config file" in result.output, (
        f"config timeout {value!r}: did not name the config file\n{result.output}"
    )
