#!/usr/bin/env python3
"""Independent oracle verification for ethscan.version pure helpers.

This script verifies the pure helpers in ethscan.version against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- _as_dict
- format_version_report_json
- format_version_report_markdown
- format_version_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``_get_git_info`` / ``_collect_version_data``
/ ``get_version_data`` perform subprocess / importlib / platform I/O and are
therefore out of scope for an offline oracle.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from collections.abc import Callable
from typing import Any

from ethscan.version import (
    _as_dict,
    format_version_report_csv,
    format_version_report_json,
    format_version_report_markdown,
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


def oracle_as_dict(value: object) -> dict[str, Any]:
    """Oracle for _as_dict using stdlib only.

    Returns the value unchanged when it is a dict, otherwise an empty dict.
    """
    return value if isinstance(value, dict) else {}


def oracle_format_version_report_json(data: object) -> str:
    """Oracle for format_version_report_json using stdlib only.

    Mirrors the implementation: coerce to dict, then json.dumps with default=str.
    """
    return json.dumps(oracle_as_dict(data), indent=2, default=str)


def _oracle_csv_row(writer: Any, row: list[object]) -> None:
    """Write one CSV row, sanitizing every cell (mirrors SanitizingCSVWriter)."""
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in row])


def oracle_format_version_report_csv(data: object) -> str:
    """Oracle for format_version_report_csv using stdlib only.

    Uses plain csv.writer plus the independent sanitizer (the implementation
    routes every cell through ethscan.fileio.SanitizingCSVWriter which applies
    sanitize_csv_cell per cell).
    """
    data = oracle_as_dict(data)
    output = io.StringIO()
    writer = csv.writer(output)
    _oracle_csv_row(writer, ["key", "value"])
    _oracle_csv_row(writer, ["version", data.get("version", "")])
    _oracle_csv_row(writer, ["python", data.get("python", "")])
    _oracle_csv_row(writer, ["platform", data.get("platform", "")])
    _oracle_csv_row(writer, ["architecture", data.get("architecture", "")])

    dependencies = data.get("dependencies", {})
    if not isinstance(dependencies, dict):
        dependencies = {}
    for dep, ver in dependencies.items():
        _oracle_csv_row(writer, [f"dep.{dep}", ver])

    _oracle_csv_row(writer, ["config_file", data.get("config_file", "")])
    _oracle_csv_row(writer, ["cache_directory", data.get("cache_directory", "")])

    git_info = data.get("git", {})
    if not isinstance(git_info, dict):
        git_info = {}
    if git_info:
        _oracle_csv_row(writer, ["git.commit", git_info.get("commit", "")])
        _oracle_csv_row(writer, ["git.commit_date", git_info.get("commit_date", "")])

    return output.getvalue().rstrip("\r\n")


def oracle_format_version_report_markdown(data: object) -> str:
    """Oracle for format_version_report_markdown using stdlib only."""
    data = oracle_as_dict(data)
    dependencies = data.get("dependencies", {})
    if not isinstance(dependencies, dict):
        dependencies = {}
    lines = [
        "# ethscan Version Report",
        "",
        f"- **Version:** {data.get('version', '')}",
        f"- **Python:** {data.get('python', '')} ({data.get('platform', '')}, {data.get('architecture', '')})",
        "",
        "## Dependencies",
        "",
        "| Dependency | Version |",
        "|------------|---------|",
        f"| click | {dependencies.get('click', '')} |",
        f"| pyyaml | {dependencies.get('pyyaml', '')} |",
        f"| dnspython | {dependencies.get('dnspython', '')} |",
        "",
        "## Configuration",
        "",
        f"- **Config file:** {data.get('config_file', '')}",
        f"- **Cache directory:** {data.get('cache_directory', '')}",
    ]
    git_info = data.get("git", {})
    if not isinstance(git_info, dict):
        git_info = {}
    if git_info:
        lines.extend([
            "",
            "## Git",
            "",
            f"- **Commit:** {git_info.get('commit', '')}",
            f"- **Commit Date:** {git_info.get('commit_date', '')}",
        ])
    return "\n".join(lines) + "\n"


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

# Scalar report fields rendered verbatim by every formatter.
_SCALAR_FIELDS = (
    "version",
    "python",
    "platform",
    "architecture",
    "config_file",
    "cache_directory",
)


def generate_hostile_as_dict_values() -> list[object]:
    """Hostile values for _as_dict (dict and non-dict shapes)."""
    values: list[object] = list(_HOSTILE_SCALARS)
    values.extend([
        {"version": "1.2.3"},
        {"dependencies": {"click": "8.1.0"}},
        {"git": {"commit": "abc", "commit_date": "2024"}},
        {1: "one", ("tuple",): "t"},  # non-string keys survive _as_dict
        {"nested": {"deep": [1, 2, {"x": None}]}},
    ])
    return values


def _hostile_dependencies() -> list[object]:
    """Hostile ``dependencies`` field values (dicts and non-dicts)."""
    return [
        {},
        {"click": "8.1.0", "pyyaml": "6.0", "dnspython": "2.4"},
        None,
        1,
        "x",
        [],
        b"bytes",
        float("nan"),
        {"click": None, "pyyaml": 1, "dnspython": ["nested"]},
        {"click": "=cmd", "pyyaml": "+cmd", "dnspython": "@x"},
        {"click": "a,b", "pyyaml": '"q"', "dnspython": "line\nbreak"},
        {1: "one", 2: "two"},  # non-string keys
        {("tuple",): "t"},  # tuple key -> json.dumps raises (parity check)
        {"extra": "value", "click": "1"},  # extra key ignored by markdown
        {"click": "8.1.0"},  # partial
    ]


def _hostile_git() -> list[object]:
    """Hostile ``git`` field values (dicts and non-dicts)."""
    return [
        {},  # empty -> falsy -> no Git section
        None,
        1,
        "x",
        [],
        b"bytes",
        float("nan"),
        {"commit": "abc123", "commit_date": "2024-01-01"},
        {"commit": None, "commit_date": None},
        {"commit": 42, "commit_date": 3.14},
        {"commit": "=cmd", "commit_date": "@x"},
        {"commit": "a,b", "commit_date": "line\nbreak"},
        {"extra": "value"},  # truthy without commit keys -> empty via .get
        {"commit": "only-commit"},  # missing commit_date
    ]


def generate_hostile_reports() -> list[object]:
    """Hostile top-level data values for the three report formatters."""
    reports: list[object] = []

    # Non-dict top-level data (implementation coerces to {}; json renders "{}").
    reports.extend([
        None, 0, 1, -3, 3.14, True, False, "report", b"bytes", [1, 2],
        float("nan"), float("inf"), bytearray(b"ab"),
    ])

    base: dict[str, object] = {
        "version": "0.1.0",
        "python": "3.14.4",
        "platform": "Linux",
        "architecture": "x86_64",
        "dependencies": {"click": "8.1.0", "pyyaml": "6.0", "dnspython": "2.4"},
        "config_file": "/home/u/.config/ethscan/config.toml",
        "cache_directory": "/home/u/.cache/ethscan",
    }

    # One hostile scalar field at a time.
    for field in _SCALAR_FIELDS:
        for hostile in _HOSTILE_SCALARS:
            d = dict(base)
            d[field] = hostile
            reports.append(d)

    # Hostile dependencies shapes (all other fields well-formed).
    for deps in _hostile_dependencies():
        d = dict(base)
        d["dependencies"] = deps
        reports.append(d)

    # Hostile git shapes.
    for git in _hostile_git():
        d = dict(base)
        d["git"] = git
        reports.append(d)

    # Combined hostile: dependencies x git.
    for deps in _hostile_dependencies():
        for git in _hostile_git():
            d = dict(base)
            d["dependencies"] = deps
            d["git"] = git
            reports.append(d)

    # Minimal / partial dicts.
    reports.extend([
        {},
        {"version": "1.0.0"},
        {"dependencies": {"click": "1"}},
        {"git": {"commit": "abc"}},
        {"version": None, "dependencies": None, "git": None},
    ])

    # Randomized reports over hostile field pools.
    rng = random.Random(20261205)
    dep_pool = _hostile_dependencies()
    git_pool = _hostile_git()
    for _ in range(3000):
        report: dict[str, object] = {}
        for field in _SCALAR_FIELDS:
            if rng.random() < 0.8:
                report[field] = rng.choice(_HOSTILE_SCALARS)
        if rng.random() < 0.85:
            report["dependencies"] = rng.choice(dep_pool)
        if rng.random() < 0.85:
            report["git"] = rng.choice(git_pool)
        if rng.random() < 0.3:
            report["extra_hostile_key"] = {"nested": [None, 1, "x"]}
        reports.append(report)

    return reports


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def verify_as_dict() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_as_dict_values():
        try:
            ours = _as_dict(value)
        except Exception as e:  # noqa: BLE001
            mismatches.append(("_as_dict", _short(value), f"EXCEPTION {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        try:
            oracle = oracle_as_dict(value)
        except Exception as e:  # noqa: BLE001
            mismatches.append(("_as_dict", _short(value), str(ours), f"ORACLE_EXCEPTION {type(e).__name__}: {e}"))
            continue
        if ours != oracle:
            mismatches.append(("_as_dict", _short(value), str(ours), str(oracle)))
    return mismatches


def _call(fn: Callable[[object], str], data: object) -> tuple[str | None, str | None]:
    try:
        return fn(data), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_formatters() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    spec = [
        ("format_version_report_json", format_version_report_json, oracle_format_version_report_json),
        ("format_version_report_markdown", format_version_report_markdown, oracle_format_version_report_markdown),
        ("format_version_report_csv", format_version_report_csv, oracle_format_version_report_csv),
    ]
    for data in generate_hostile_reports():
        label = _short(data)
        for name, ours_fn, oracle_fn in spec:
            ours, ours_err = _call(ours_fn, data)
            oracle, oracle_err = _call(oracle_fn, data)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions (e.g. json.dumps rejecting a
                # tuple key) are a match; only a differing error is a mismatch.
                if ours_err != oracle_err:
                    mismatches.append((name, label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if ours != oracle:
                mismatches.append((name, label, str(ours), str(oracle)))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[_MISMATCH] = []

    print("Verifying _as_dict...", file=sys.stderr)
    mismatches = verify_as_dict()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying format_version_report_{json,markdown,csv}...", file=sys.stderr)
    mismatches = verify_formatters()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    total = len(generate_hostile_as_dict_values()) + len(generate_hostile_reports()) * 3
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())