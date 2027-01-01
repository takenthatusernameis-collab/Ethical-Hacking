#!/usr/bin/env python3
"""Independent oracle verification for ethscan.config pure helpers.

This script verifies the pure helpers in ethscan.config against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- _merge
- _normalize_format_key
- config_path_string
- validate_config
- format_config_report_json
- format_config_report_markdown
- format_config_report_csv

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``find_config_file`` / ``load_config`` /
``build_default_map`` / ``_candidate_paths`` / ``dump_default_config`` /
``_parse_set_value`` / ``_set_nested`` / ``save_config`` perform file I/O
or depend on PyYAML/environment and are out of scope for an offline oracle.
"""

from __future__ import annotations

import csv
import io
import json
import math
import random
import sys
from collections.abc import Callable, Mapping
from typing import Any

from ethscan.config import (
    _merge,
    _normalize_format_key,
    config_path_string,
    validate_config,
    format_config_report_json,
    format_config_report_markdown,
    format_config_report_csv,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_merge(defaults: object, overrides: object) -> dict[str, Any]:
    """Oracle for _merge using stdlib only.

    Merges defaults with overrides; overrides take precedence.
    Both arguments must be dict-like (support .items()), otherwise raises.
    """
    merged: dict[str, Any] = {}
    merged.update(defaults)  # type: ignore[call-overload]
    merged.update(overrides)  # type: ignore[call-overload]
    return merged


def oracle_normalize_format_key(options: object) -> object:
    """Oracle for _normalize_format_key using stdlib only.

    Remaps the documented ``format`` key to the working ``fmt`` Click dest.
    Non-dict inputs are returned unchanged. Does not clobber existing ``fmt``.
    """
    if not isinstance(options, dict):
        return options
    if "format" not in options:
        return options
    normalized = dict(options)
    value = normalized.pop("format")
    normalized.setdefault("fmt", value)
    return normalized


def oracle_config_path_string(config: object) -> str | None:
    """Oracle for config_path_string using stdlib only.

    Returns the "_path" value if it is a string, otherwise None.
    Raises AttributeError if config is not a dict.
    """
    path = config.get("_path")  # type: ignore[attr-defined]
    if isinstance(path, str):
        return path
    return None


def oracle_validate_config(
    config: object,
    known_commands: list[str] | None = None,
    known_options: dict[str, set[str]] | None = None,
) -> list[str]:
    """Oracle for validate_config using stdlib only.

    Returns a list of human-readable warnings. Empty list means valid.
    Raises AttributeError if config is not a dict.
    """
    warnings: list[str] = []

    parse_error = config.get("_parse_error")  # type: ignore[attr-defined]
    if isinstance(parse_error, str):
        warnings.append(parse_error)
        return warnings

    defaults = config.get("defaults")  # type: ignore[attr-defined]
    commands = config.get("commands")  # type: ignore[attr-defined]

    if defaults is not None:
        if not isinstance(defaults, dict):
            warnings.append("'defaults' must be a mapping")
        elif known_options:
            known_default_options = set().union(*known_options.values())
            if known_default_options:
                for key in defaults:
                    if not _oracle_option_is_known(key, known_default_options):
                        warnings.append(
                            f"Unknown option '{key}' in global defaults "
                            "(no such option for any command)"
                        )

    if commands is not None:
        if not isinstance(commands, dict):
            warnings.append("'commands' must be a mapping")
        else:
            if known_commands is not None:
                for cmd in commands:
                    if cmd not in known_commands:
                        warnings.append(
                            f"Unknown command '{cmd}' in config (no such command)"
                        )
            for cmd, opts in commands.items():
                if not isinstance(opts, dict):
                    warnings.append(
                        f"command '{cmd}' must be a mapping of option names to values"
                    )
                    continue
                if known_options is not None:
                    options = known_options.get(cmd)
                    if options is not None:
                        for key in opts:
                            if not _oracle_option_is_known(key, options):
                                warnings.append(
                                    f"Unknown option '{key}' for command '{cmd}' "
                                    f"(no such option)"
                                )

    return warnings


def _oracle_option_is_known(key: str, options: set[str]) -> bool:
    """Oracle for _option_is_known using stdlib only."""
    return key in options or (key == "format" and "fmt" in options)


def _oracle_sanitize_nonfinite(value: object) -> object:
    """Oracle for ethscan.fileio._sanitize_nonfinite: non-finite floats
    (e.g. YAML `.inf`/`.nan`) become their token spelling as strings so the
    dumped JSON is strict; finite values and structure are unchanged."""
    if isinstance(value, float) and not math.isfinite(value):
        if math.isnan(value):
            return "NaN"
        return "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, Mapping):
        return {key: _oracle_sanitize_nonfinite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_oracle_sanitize_nonfinite(item) for item in value]
    return value


def oracle_format_config_report_json(
    config: object, warnings: list[str] | None = None
) -> str:
    """Oracle for format_config_report_json using stdlib only."""
    if not isinstance(config, dict):
        config = {}
    payload: dict[str, Any] = {
        "config_file": config.get("_path"),
        "defaults": config.get("defaults") or {},
        "commands": config.get("commands") or {},
    }
    parse_error = config.get("_parse_error")
    if isinstance(parse_error, str):
        payload["parse_error"] = parse_error
    if isinstance(warnings, (list, tuple)) and warnings:
        payload["warnings"] = warnings
    return json.dumps(_oracle_sanitize_nonfinite(payload), indent=2, default=str)


def oracle_format_config_report_markdown(
    config: object, warnings: list[str] | None = None
) -> str:
    """Oracle for format_config_report_markdown using stdlib only."""
    if not isinstance(config, dict):
        config = {}
    lines = ["# ethscan Configuration", ""]
    path = config.get("_path")
    if path:
        lines.append(f"- **Config file:** {path}")
    else:
        lines.append("*No config file found; using built-in defaults.*")
    parse_error = config.get("_parse_error")
    if isinstance(parse_error, str):
        lines.append("")
        lines.append("## Parse Error")
        lines.append(f"```\n{parse_error}\n```")
        lines.append("")
    if isinstance(warnings, (list, tuple)) and warnings:
        lines.append("## Warnings")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append("")
    defaults = config.get("defaults") or {}
    if not isinstance(defaults, dict):
        defaults = {}
    lines.append("## Global Defaults")
    if defaults:
        lines.append("| Option | Value |")
        lines.append("|--------|-------|")
        for key, value in defaults.items():
            lines.append(f"| {key} | {value} |")
    else:
        lines.append("*No global defaults configured.*")
    lines.append("")

    commands = config.get("commands") or {}
    if not isinstance(commands, dict):
        commands = {}
    lines.append("## Per-Command Overrides")
    if commands:
        for cmd, opts in commands.items():
            lines.append(f"### {cmd}")
            if isinstance(opts, dict) and opts:
                lines.append("| Option | Value |")
                lines.append("|--------|-------|")
                for key, value in opts.items():
                    lines.append(f"| {key} | {value} |")
            else:
                lines.append("*No overrides.*")
            lines.append("")
    else:
        lines.append("*No per-command overrides configured.*")
        lines.append("")

    lines.append("## Notes")
    lines.append("- CLI arguments always take precedence over config values.")
    lines.append("- Use `ethscan config --init PATH` to create a sample config file.")
    lines.append("")

    return "\n".join(lines)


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
    """Write one CSV row, sanitizing every cell."""
    writer.writerow([oracle_sanitize_csv_cell(cell) for cell in row])


def oracle_format_config_report_csv(config: object) -> str:
    """Oracle for format_config_report_csv using stdlib only."""
    if not isinstance(config, dict):
        config = {}
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(["section", "option", "value"])

    # Config file path
    path = config.get("_path")
    if path:
        _oracle_csv_row(writer, ["config", "path", path])

    # Parse error
    parse_error = config.get("_parse_error")
    if parse_error:
        _oracle_csv_row(writer, ["config", "parse_error", parse_error])

    # Global defaults
    defaults = config.get("defaults") or {}
    if not isinstance(defaults, dict):
        defaults = {}
    for key, value in sorted(defaults.items(), key=lambda item: str(item[0])):
        _oracle_csv_row(writer, ["defaults", key, value])

    # Per-command overrides
    commands = config.get("commands") or {}
    if not isinstance(commands, dict):
        commands = {}
    for cmd, opts in sorted(commands.items(), key=lambda item: str(item[0])):
        if isinstance(opts, dict):
            for key, value in sorted(opts.items(), key=lambda item: str(item[0])):
                _oracle_csv_row(writer, [f"commands.{cmd}", key, value])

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


def generate_hostile_merge_values() -> list[tuple[object, object]]:
    """Hostile (defaults, overrides) pairs for _merge."""
    pairs: list[tuple[object, object]] = [
        ({}, {}),
        ({"a": 1}, {"b": 2}),
        ({"a": 1}, {"a": 2}),
        ({"a": 1, "b": 2}, {"b": 3, "c": 4}),
        ({"nested": {"x": 1}}, {"nested": {"y": 2}}),
        ({1: "one"}, {2: "two"}),
        ({("tuple",): "t"}, {("tuple",): "u"}),
        ({float("nan"): "nan"}, {float("inf"): "inf"}),
        # Non-dict inputs that will crash
        (None, None),
        (None, {}),
        ({}, None),
        (5, {}),
        ({}, 5),
        ("x", "y"),
        ([1, 2], [3, 4]),
        ({}, [1, 2]),
        ([1, 2], {}),
    ]
    # Add more combinations from hostile scalars (dict-like ones)
    dict_like: list[object] = [v for v in _HOSTILE_SCALARS if isinstance(v, dict)]
    for d in dict_like:
        for o in dict_like:
            pairs.append((d, o))
    # Cross product with non-dict (will crash)
    non_dict: list[object] = [v for v in _HOSTILE_SCALARS if not isinstance(v, dict)]
    for d in dict_like:
        for o in non_dict:
            pairs.append((d, o))
            pairs.append((o, d))
    for d in non_dict:
        for o in non_dict:
            pairs.append((d, o))
    return pairs


def generate_hostile_normalize_format_key_values() -> list[object]:
    """Hostile values for _normalize_format_key."""
    values: list[object] = list(_HOSTILE_SCALARS)
    values.extend([
        {},
        {"timeout": 5},
        {"format": "json"},
        {"format": "markdown"},
        {"fmt": "json"},
        {"format": "json", "fmt": "markdown"},
        {"format": "=cmd", "fmt": "existing"},
        {"format": None},
        {1: "one", "format": "json"},
        {("tuple",): "t", "format": "x"},
        {"nested": {"format": "inner"}},
        {"format": ["list"]},
        {"format": {"inner": "dict"}},
    ])
    return values


def generate_hostile_config_path_string_values() -> list[object]:
    """Hostile values for config_path_string."""
    values: list[object] = list(_HOSTILE_SCALARS)
    values.extend([
        {"_path": "/etc/ethscan.yaml"},
        {"_path": 123},
        {"_path": None},
        {"_path": ""},
        {"_path": ["list"]},
        {"other": "value"},
        {"_path": "/path", "extra": "data"},
    ])
    return values


def generate_hostile_validate_config_values() -> list[tuple[object, list[str] | None, dict[str, set[str]] | None]]:
    """Hostile (config, known_commands, known_options) triples for validate_config."""
    known_commands = ["scan", "subdomains", "dns", "http"]
    known_options = {
        "scan": {"ports", "profile", "timeout", "workers", "fmt", "output_fmt", "format"},
        "subdomains": {"timeout", "resolver", "fmt", "output_fmt", "format"},
        "dns": {"resolver", "timeout", "fmt", "output_fmt", "format"},
        "http": {"method", "headers", "timeout", "fmt", "output_fmt", "format"},
    }

    triples: list[tuple[object, list[str] | None, dict[str, set[str]] | None]] = []

    # Base valid configs (dicts)
    triples.append(({"defaults": {}, "commands": {}}, known_commands, known_options))
    triples.append(({"defaults": {"timeout": 5.0}, "commands": {"scan": {"ports": "common"}}}, known_commands, known_options))
    triples.append(({"_parse_error": "bad yaml"}, known_commands, known_options))

    # Invalid structure (non-dict configs) - will crash
    for hostile in _HOSTILE_SCALARS:
        if not isinstance(hostile, dict):
            triples.append((hostile, known_commands, known_options))

    # defaults not a mapping
    for hostile in _HOSTILE_SCALARS:
        triples.append(({"defaults": hostile, "commands": {}}, known_commands, known_options))

    # commands not a mapping
    for hostile in _HOSTILE_SCALARS:
        triples.append(({"defaults": {}, "commands": hostile}, known_commands, known_options))

    # Unknown command in commands
    triples.append(({"defaults": {}, "commands": {"unknown_cmd": {}}}, known_commands, known_options))
    triples.append(({"defaults": {}, "commands": {"scan": {}, "evil": {}}}, known_commands, known_options))

    # command value not a mapping
    for hostile in _HOSTILE_SCALARS:
        triples.append(({"defaults": {}, "commands": {"scan": hostile}}, known_commands, known_options))

    # Unknown options in defaults (validated against union of all known options)
    _all_known = set().union(*known_options.values())
    for hostile_key in ["timeot", "workrs", "unknown", "evil", 123, None, True]:
        triples.append(({"defaults": {hostile_key: "value"}, "commands": {}}, known_commands, known_options))

    # Unknown options in command-specific overrides
    for hostile_key in ["timeot", "workrs", "unknown", "evil", 123, None, True]:
        triples.append(({"defaults": {}, "commands": {"scan": {hostile_key: "value"}}}, known_commands, known_options))

    # Non-string keys in commands/options
    triples.append(({"defaults": {}, "commands": {1: {}}}, known_commands, known_options))
    triples.append(({"defaults": {1: "one"}, "commands": {}}, known_commands, known_options))

    # Without known_commands/known_options (None)
    triples.append(({"defaults": {"timeout": 5}, "commands": {"scan": {"ports": "common"}}}, None, None))
    triples.append(({"defaults": {}, "commands": {"unknown": {}}}, None, known_options))
    triples.append(({"defaults": {}, "commands": {"scan": {"unknown": "value"}}}, known_commands, None))

    # Empty known_options
    triples.append(({"defaults": {"timeout": 5}, "commands": {}}, known_commands, {}))

    # Hostile scalars as option values (should be fine, only keys validated)
    for hostile_val in _HOSTILE_SCALARS:
        triples.append(({"defaults": {"timeout": hostile_val}, "commands": {}}, known_commands, known_options))
        triples.append(({"defaults": {}, "commands": {"scan": {"timeout": hostile_val}}}, known_commands, known_options))

    # format key remapping check (format is known when fmt is in options)
    triples.append(({"defaults": {"format": "json"}, "commands": {}}, known_commands, known_options))
    triples.append(({"defaults": {}, "commands": {"scan": {"format": "markdown"}}}, known_commands, known_options))

    return triples


def generate_hostile_format_report_configs() -> list[object]:
    """Hostile config dicts for the three report formatters."""
    reports: list[object] = []

    # Non-dict top-level data (implementation coerces to {})
    reports.extend([
        None, 0, 1, -3, 3.14, True, False, "report", b"bytes", [1, 2],
        float("nan"), float("inf"), bytearray(b"ab"),
    ])

    base: dict[str, object] = {
        "_path": "/home/u/.config/ethscan.yaml",
        "defaults": {"timeout": 5.0, "workers": 50, "format": "json"},
        "commands": {
            "scan": {"ports": "common", "profile": "normal", "timeout": 1.0, "workers": 100},
            "subdomains": {"timeout": 3.0, "resolver": "8.8.8.8"},
        },
    }

    # Hostile _path
    for hostile in _HOSTILE_SCALARS:
        d = dict(base)
        d["_path"] = hostile
        reports.append(d)

    # Hostile defaults (non-dict, non-string keys, formula injection values)
    hostile_defaults: list[object] = [
        None, 5, "string", [],
        {"timeout": "=cmd", "workers": "+100", "format": "@x"},
        {1: "one", 2: "two"},
        {("tuple",): "t"},
        {float("nan"): "nan"},
        {"nested": {"deep": [1, 2]}},
        {"extra": "value", "timeout": 5},
    ]
    for defaults in hostile_defaults:
        d = dict(base)
        d["defaults"] = defaults
        reports.append(d)

    # Hostile commands (non-dict, unknown command names, non-dict command values)
    hostile_commands: list[object] = [
        None, 5, "string", [],
        {"scan": None, "subdomains": 5},
        {"scan": "not a dict", "subdomains": {}},
        {"evil_command": {"timeout": 1}},
        {"scan": {"timeout": "=cmd", "ports": "+common"}},
        {"scan": {1: "one"}, "subdomains": {("tuple",): "t"}},
        {"scan": {"extra": "value", "timeout": 1.0}},
    ]
    for commands in hostile_commands:
        d = dict(base)
        d["commands"] = commands
        reports.append(d)

    # Hostile parse_error
    for hostile in _HOSTILE_SCALARS:
        d = dict(base)
        d["_parse_error"] = hostile
        reports.append(d)

    # Minimal / partial dicts
    reports.extend([
        {},
        {"_path": "/x.yaml"},
        {"defaults": {}},
        {"commands": {}},
        {"defaults": {"timeout": 5}, "commands": {"scan": {}}},
        {"_parse_error": "failed"},
    ])

    # Randomized reports over hostile field pools
    rng = random.Random(20261205)
    defaults_pool: list[object] = [None, {}, {"timeout": 5}, {"format": "=cmd"}, {1: "one"}, []]
    commands_pool: list[object] = [None, {}, {"scan": {}}, {"scan": {"timeout": 1}}, {"evil": {}}, []]
    path_pool: list[object] = [None, "/path", 123, ""]
    error_pool: list[object] = [None, "error", 5, []]

    for _ in range(2000):
        report: dict[str, object] = {}
        if rng.random() < 0.8:
            report["_path"] = rng.choice(path_pool)
        if rng.random() < 0.8:
            report["defaults"] = rng.choice(defaults_pool)
        if rng.random() < 0.8:
            report["commands"] = rng.choice(commands_pool)
        if rng.random() < 0.3:
            report["_parse_error"] = rng.choice(error_pool)
        if rng.random() < 0.2:
            report["extra_hostile_key"] = {"nested": [None, 1, "x"]}
        reports.append(report)

    return reports


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _values_equal(a: object, b: object) -> bool:
    if a == b:
        return True
    if isinstance(a, float) and isinstance(b, float) and a != a and b != b:
        return True  # NaN parity: both sides returned the float unchanged
    return False


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _call(fn: Callable[..., Any], *args: object, **kwargs: object) -> tuple[Any, str | None]:
    try:
        return fn(*args, **kwargs), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_merge() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for defaults, overrides in generate_hostile_merge_values():
        label = f"({_short(defaults)}, {_short(overrides)})"
        ours, ours_err = _call(_merge, defaults, overrides)
        oracle, oracle_err = _call(oracle_merge, defaults, overrides)
        if ours_err is not None or oracle_err is not None:
            # Parity: identical exceptions are a match
            if ours_err != oracle_err:
                mismatches.append(("_merge", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("_merge", label, str(ours), str(oracle)))
    return mismatches


def verify_normalize_format_key() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_normalize_format_key_values():
        label = _short(value)
        ours, ours_err = _call(_normalize_format_key, value)
        oracle, oracle_err = _call(oracle_normalize_format_key, value)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("_normalize_format_key", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("_normalize_format_key", label, str(ours), str(oracle)))
    return mismatches


def verify_config_path_string() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_config_path_string_values():
        label = _short(value)
        ours, ours_err = _call(config_path_string, value)
        oracle, oracle_err = _call(oracle_config_path_string, value)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("config_path_string", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("config_path_string", label, str(ours), str(oracle)))
    return mismatches


def verify_validate_config() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for config, known_commands, known_options in generate_hostile_validate_config_values():
        label = f"config={_short(config)}, known_commands={known_commands is not None}, known_options={known_options is not None}"
        ours, ours_err = _call(validate_config, config, known_commands, known_options)
        oracle, oracle_err = _call(oracle_validate_config, config, known_commands, known_options)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("validate_config", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        # Compare lists of warnings (order matters)
        if ours != oracle:
            mismatches.append(("validate_config", label, str(ours), str(oracle)))
    return mismatches


def verify_formatters() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    spec: list[tuple[str, Callable[..., Any], Callable[..., Any]]] = [
        ("format_config_report_json", format_config_report_json, oracle_format_config_report_json),
        ("format_config_report_markdown", format_config_report_markdown, oracle_format_config_report_markdown),
        ("format_config_report_csv", format_config_report_csv, oracle_format_config_report_csv),
    ]
    for config in generate_hostile_format_report_configs():
        label = _short(config)
        for name, ours_fn, oracle_fn in spec:
            ours, ours_err = _call(ours_fn, config)
            oracle, oracle_err = _call(oracle_fn, config)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match; only a differing error is a mismatch.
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

    print("Verifying _merge...", file=sys.stderr)
    mismatches = verify_merge()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying _normalize_format_key...", file=sys.stderr)
    mismatches = verify_normalize_format_key()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying config_path_string...", file=sys.stderr)
    mismatches = verify_config_path_string()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying validate_config...", file=sys.stderr)
    mismatches = verify_validate_config()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying format_config_report_{json,markdown,csv}...", file=sys.stderr)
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

    total = (
        len(generate_hostile_merge_values())
        + len(generate_hostile_normalize_format_key_values())
        + len(generate_hostile_config_path_string_values())
        + len(generate_hostile_validate_config_values())
        + len(generate_hostile_format_report_configs()) * 3
    )
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())