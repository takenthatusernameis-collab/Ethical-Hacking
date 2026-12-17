#!/usr/bin/env python3
"""Independent oracle verification for ethscan.completion pure helpers.

This script verifies the pure helpers in ethscan.completion against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- format_completion_report_json
- format_completion_report_markdown
- format_completion_report_csv
- format_install_report_json
- format_install_report_markdown
- format_install_report_csv
- format_uninstall_report_json
- format_uninstall_report_markdown
- format_uninstall_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``generate_completion_script``,
``run_completion`` and ``install_completion`` depend on click internals
and/or filesystem I/O and are therefore out of scope for an offline oracle.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from typing import Any, Callable

from ethscan.completion import (
    format_completion_report_csv,
    format_completion_report_json,
    format_completion_report_markdown,
    format_install_report_csv,
    format_install_report_json,
    format_install_report_markdown,
    format_uninstall_report_csv,
    format_uninstall_report_json,
    format_uninstall_report_markdown,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of ethscan.fileio.sanitize_csv_cell.

    Neutralises CSV formula injection (CWE-1236): string cells whose first
    character is one of = + - @ TAB CR are prefixed with a single quote unless
    they are purely numeric (float-parseable). Non-string values are unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if stripped and stripped[0] in ("=", "+", "-", "@", "\t", "\r", "\n", "\x00",
                                   "＝", "＋", "－", "＠"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def _oracle_csv_row(writer: Any, row: list[object]) -> None:
    """Write one CSV row, sanitizing every cell (mirrors SanitizingCSVWriter)."""
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in row])


def oracle_format_completion_report_json(result: object) -> str:
    """Oracle for format_completion_report_json using stdlib only.

    Mirrors the implementation: json.dumps(result, indent=2, default=str) with
    no coercion of non-dict input.
    """
    return json.dumps(result, indent=2, default=str)


def oracle_format_completion_report_markdown(result: object) -> str:
    """Oracle for format_completion_report_markdown using stdlib only."""
    if not isinstance(result, dict):
        result = {}
    script = result.get("script", "")
    lines = [
        "# ethscan Shell Completion",
        "",
        f"- **Shell:** {result.get('shell', '')}",
        f"- **Program:** {result.get('prog_name', '')}",
        "",
        "## Script",
        "",
        "```",
        f"{script}".rstrip(),
        "```",
        "",
        "## Installation",
        "",
        "Save the script above to a file and source it in your shell:",
        "",
        "```bash",
        "# bash",
        "ethscan completion bash > ~/.ethscan_complete.bash",
        "source ~/.ethscan_complete.bash",
        "```",
        "",
        "```zsh",
        "# zsh",
        "ethscan completion zsh > ~/.ethscan_complete.zsh",
        "source ~/.ethscan_complete.zsh",
        "```",
        "",
        "```fish",
        "# fish",
        "ethscan completion fish > ~/.config/fish/completions/ethscan.fish",
        "```",
        "",
    ]
    return "\n".join(lines)


def oracle_format_completion_report_csv(result: object) -> str:
    """Oracle for format_completion_report_csv using stdlib only.

    Coerces non-dict input to {}, then writes field/value rows plus one row per
    script line, sanitizing every cell (mirrors SanitizingCSVWriter).
    """
    if not isinstance(result, dict):
        result = {}
    script = result.get("script", "")
    if not isinstance(script, str):
        script = ""
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, ["field", "value"])
    _oracle_csv_row(writer, ["shell", result.get("shell", "")])
    _oracle_csv_row(writer, ["prog_name", result.get("prog_name", "")])
    _oracle_csv_row(writer, [])
    _oracle_csv_row(writer, ["script"])
    for line in script.splitlines():
        _oracle_csv_row(writer, [line])
    return output.getvalue().rstrip("\r\n")


def oracle_format_install_report_json(result: object) -> str:
    """Oracle for format_install_report_json using stdlib only."""
    return json.dumps(result, indent=2, default=str)


def oracle_format_install_report_markdown(result: object) -> str:
    """Oracle for format_install_report_markdown using stdlib only."""
    if not isinstance(result, dict):
        result = {}
    lines = [
        "# ethscan Completion Installation",
        "",
        f"- **Shell:** {result.get('shell', '')}",
        f"- **Script Path:** {result.get('script_path', '')}",
        f"- **RC File:** {result.get('rc_file', '')}",
        f"- **Installed:** {'Yes' if result.get('installed') else 'No'}",
        f"- **Already Installed:** {'Yes' if result.get('already_installed') else 'No'}",
        f"- **Script Updated:** {'Yes' if result.get('script_updated') else 'No'}",
        "",
        "## Message",
        "",
        f"{result.get('message', '')}",
        "",
    ]
    return "\n".join(lines)


def oracle_format_install_report_csv(result: object) -> str:
    """Oracle for format_install_report_csv using stdlib only.

    Coerces non-dict input to {}, then writes field/value rows, sanitizing
    every cell (mirrors SanitizingCSVWriter).
    """
    if not isinstance(result, dict):
        result = {}
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, ["field", "value"])
    _oracle_csv_row(writer, ["shell", result.get("shell", "")])
    _oracle_csv_row(writer, ["script_path", result.get("script_path", "")])
    _oracle_csv_row(writer, ["rc_file", result.get("rc_file", "")])
    _oracle_csv_row(writer, ["installed", "true" if result.get("installed") else "false"])
    _oracle_csv_row(writer, ["already_installed", "true" if result.get("already_installed") else "false"])
    _oracle_csv_row(writer, ["script_updated", "true" if result.get("script_updated") else "false"])
    _oracle_csv_row(writer, ["message", result.get("message", "")])
    return output.getvalue().rstrip("\r\n")


def oracle_format_uninstall_report_json(result: object) -> str:
    """Oracle for format_uninstall_report_json using stdlib only."""
    return json.dumps(result, indent=2, default=str)


def oracle_format_uninstall_report_markdown(result: object) -> str:
    """Oracle for format_uninstall_report_markdown using stdlib only."""
    if not isinstance(result, dict):
        result = {}
    lines = [
        "# ethscan Completion Uninstallation",
        "",
        f"- **Shell:** {result.get('shell', '')}",
        f"- **Script Path:** {result.get('script_path', '')}",
        f"- **RC File:** {result.get('rc_file', '')}",
        f"- **Uninstalled:** {'Yes' if result.get('uninstalled') else 'No'}",
        f"- **Already Uninstalled:** {'Yes' if result.get('already_uninstalled') else 'No'}",
        f"- **Script Removed:** {'Yes' if result.get('script_removed') else 'No'}",
        "",
        "## Message",
        "",
        f"{result.get('message', '')}",
        "",
    ]
    return "\n".join(lines)


def oracle_format_uninstall_report_csv(result: object) -> str:
    """Oracle for format_uninstall_report_csv using stdlib only.

    Coerces non-dict input to {}, then writes field/value rows, sanitizing
    every cell (mirrors SanitizingCSVWriter).
    """
    if not isinstance(result, dict):
        result = {}
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, ["field", "value"])
    _oracle_csv_row(writer, ["shell", result.get("shell", "")])
    _oracle_csv_row(writer, ["script_path", result.get("script_path", "")])
    _oracle_csv_row(writer, ["rc_file", result.get("rc_file", "")])
    _oracle_csv_row(writer, ["uninstalled", "true" if result.get("uninstalled") else "false"])
    _oracle_csv_row(writer, ["already_uninstalled", "true" if result.get("already_uninstalled") else "false"])
    _oracle_csv_row(writer, ["script_removed", "true" if result.get("script_removed") else "false"])
    _oracle_csv_row(writer, ["message", result.get("message", "")])
    return output.getvalue().rstrip("\r\n")


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────


_HOSTILE_SCALARS: list[object] = [
    None,
    0,
    1,
    -7,
    3.14,
    True,
    False,
    "",
    "text",
    "1.1.1.1",
    "=cmd",
    "+cmd",
    "-1",
    "@x",
    "\ttab",
    "\rcr",
    "a,b",
    '"quoted"',
    "line\nbreak",
    b"bytes",
    bytearray(b"ab"),
    float("nan"),
    float("inf"),
    float("-inf"),
    [],
    {},
    [1, 2],
    {"k": "v"},
]


def generate_hostile_top_level_values() -> list[object]:
    """Hostile non-dict top-level values for every formatter."""
    return [
        None,
        0,
        1,
        -3,
        3.14,
        True,
        False,
        "report",
        b"bytes",
        [1, 2],
        float("nan"),
        float("inf"),
        bytearray(b"ab"),
        {"version": "1.0.0"},  # well-formed but not a completion/install shape
    ]


_COMPLETION_SCALAR_FIELDS = ("shell", "prog_name", "script")
_INSTALL_SCALAR_FIELDS = (
    "shell",
    "script_path",
    "rc_file",
    "installed",
    "already_installed",
    "script_updated",
    "message",
)

_UNINSTALL_SCALAR_FIELDS = (
    "shell",
    "script_path",
    "rc_file",
    "uninstalled",
    "already_uninstalled",
    "script_removed",
    "message",
)


def generate_hostile_completion_reports() -> list[object]:
    """Hostile completion report dicts (keys: shell, prog_name, script)."""
    reports: list[object] = []
    reports.extend(generate_hostile_top_level_values())

    base: dict[str, object] = {
        "shell": "bash",
        "prog_name": "ethscan",
        "script": "_ETHSCAN_COMPLETE=...\ncomplete -o default ...",
    }

    # One hostile scalar field at a time.
    for field in _COMPLETION_SCALAR_FIELDS:
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # Minimal / partial dicts.
    reports.extend([
        {},
        {"shell": "zsh"},
        {"script": None},
        {"shell": "", "prog_name": "", "script": ""},
    ])

    return reports


def generate_hostile_install_reports() -> list[object]:
    """Hostile install report dicts (keys: shell, script_path, rc_file, installed, already_installed, message)."""
    reports: list[object] = []
    reports.extend(generate_hostile_top_level_values())

    base: dict[str, object] = {
        "shell": "fish",
        "script_path": "~/.config/fish/completions/ethscan.fish",
        "rc_file": "~/.config/fish/config.fish",
        "installed": True,
        "already_installed": False,
        "script_updated": True,
        "message": "Completion for fish installed successfully.",
    }

    # One hostile scalar field at a time.
    for field in _INSTALL_SCALAR_FIELDS:
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # Minimal / partial dicts.
    reports.extend([
        {},
        {"shell": "bash", "installed": False},
        {"message": None},
        {"installed": None, "already_installed": None, "message": None},
    ])

    return reports


def generate_hostile_uninstall_reports() -> list[object]:
    """Hostile uninstall report dicts (keys: shell, script_path, rc_file, uninstalled, already_uninstalled, script_removed, message)."""
    reports: list[object] = []
    reports.extend(generate_hostile_top_level_values())

    base: dict[str, object] = {
        "shell": "bash",
        "script_path": "~/.ethscan_complete.bash",
        "rc_file": "~/.bashrc",
        "uninstalled": True,
        "already_uninstalled": False,
        "script_removed": True,
        "message": "Completion for bash uninstalled successfully.",
    }

    # One hostile scalar field at a time.
    for field in _UNINSTALL_SCALAR_FIELDS:
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # Minimal / partial dicts.
    reports.extend([
        {},
        {"shell": "zsh", "uninstalled": False},
        {"message": None},
        {"uninstalled": None, "already_uninstalled": None, "message": None},
    ])

    return reports


# Randomized reports over hostile field pools.
def generate_randomized_reports() -> list[object]:
    rng = random.Random(20261205)
    reports: list[object] = []
    for _ in range(2000):
        report: dict[str, object] = {}
        for field in _COMPLETION_SCALAR_FIELDS:
            if rng.random() < 0.8:
                report[field] = rng.choice(_HOSTILE_SCALARS)
        reports.append(report)

        report = {}
        for field in _INSTALL_SCALAR_FIELDS:
            if rng.random() < 0.8:
                report[field] = rng.choice(_HOSTILE_SCALARS)
        reports.append(report)

        report = {}
        for field in _UNINSTALL_SCALAR_FIELDS:
            if rng.random() < 0.8:
                report[field] = rng.choice(_HOSTILE_SCALARS)
        reports.append(report)

        report = {}
        if rng.random() < 0.5:
            report["shell"] = rng.choice(["bash", "zsh", "fish", None, 1, "=cmd"])
        if rng.random() < 0.5:
            report["script"] = rng.choice(
                ["echo hi", None, 42, ["not", "a", "string"], "=cmd", "\ttab"]
            )
        if rng.random() < 0.5:
            report["installed"] = rng.choice([True, False, None, 1, 0, "yes"])
        if rng.random() < 0.5:
            report["message"] = rng.choice(["ok", None, 3.14, "=cmd", "line\nbreak"])
        if rng.random() < 0.5:
            report["uninstalled"] = rng.choice([True, False, None, 1, 0, "yes"])
        if rng.random() < 0.5:
            report["script_removed"] = rng.choice([True, False, None, 1, 0, "yes"])
        reports.append(report)
    return reports


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────


_MISMATCH = tuple[str, str, str, str]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _call(fn: Callable[[Any], str], data: object) -> tuple[str | None, str | None]:
    try:
        return fn(data), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_formatters(
    name: str,
    ours_fn: Callable[[Any], str],
    oracle_fn: Callable[[Any], str],
    datasets: list[list[object]],
) -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for dataset in datasets:
        for data in dataset:
            label = _short(data)
            ours, ours_err = _call(ours_fn, data)
            oracle, oracle_err = _call(oracle_fn, data)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match; only a differing
                # error is a mismatch.
                if ours_err != oracle_err:
                    mismatches.append((name, label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if ours != oracle:
                mismatches.append((name, label, str(ours), str(oracle)))
    return mismatches


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    spec = [
        (
            "format_completion_report_json",
            format_completion_report_json,
            oracle_format_completion_report_json,
        ),
        (
            "format_completion_report_markdown",
            format_completion_report_markdown,
            oracle_format_completion_report_markdown,
        ),
        (
            "format_completion_report_csv",
            format_completion_report_csv,
            oracle_format_completion_report_csv,
        ),
        (
            "format_install_report_json",
            format_install_report_json,
            oracle_format_install_report_json,
        ),
        (
            "format_install_report_markdown",
            format_install_report_markdown,
            oracle_format_install_report_markdown,
        ),
        (
            "format_install_report_csv",
            format_install_report_csv,
            oracle_format_install_report_csv,
        ),
        (
            "format_uninstall_report_json",
            format_uninstall_report_json,
            oracle_format_uninstall_report_json,
        ),
        (
            "format_uninstall_report_markdown",
            format_uninstall_report_markdown,
            oracle_format_uninstall_report_markdown,
        ),
        (
            "format_uninstall_report_csv",
            format_uninstall_report_csv,
            oracle_format_uninstall_report_csv,
        ),
    ]

    completion_reports = generate_hostile_completion_reports()
    install_reports = generate_hostile_install_reports()
    uninstall_reports = generate_hostile_uninstall_reports()
    randomized = generate_randomized_reports()

    all_mismatches: list[_MISMATCH] = []
    total_checks = 0

    for name, ours_fn, oracle_fn in spec:
        print(f"Verifying {name}...", file=sys.stderr)
        datasets: list[list[object]]
        if name.startswith("format_completion_report"):
            datasets = [completion_reports, randomized]
        elif name.startswith("format_install_report"):
            datasets = [install_reports, randomized]
        else:  # format_uninstall_report
            datasets = [uninstall_reports, randomized]
        mismatches = verify_formatters(name, ours_fn, oracle_fn, datasets)
        all_mismatches.extend(mismatches)
        total_checks += len(completion_reports) * 0  # placeholder
        print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    total_checks = (
        len(completion_reports) * 3
        + len(install_reports) * 3
        + len(uninstall_reports) * 3
        + len(randomized) * 9
    )

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print(f"\n=== ALL VERIFICATIONS PASSED ({total_checks} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
