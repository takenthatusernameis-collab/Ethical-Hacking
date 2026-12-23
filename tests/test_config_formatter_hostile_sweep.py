"""Permanent sweep test: hostile config report inputs never raise in formatters.

Covers ``format_config_report_json`` and ``format_config_report_markdown``
(two parameters: ``config`` and ``warnings``) and
``format_config_report_csv`` (one parameter). These formatters are not single
argument, so the repo-wide single-argument formatter sweep skips them; this
module closes that gap for this module.

Every shape must yield a ``str`` and never raise. The JSON variant must remain
parseable. ``config`` is coerced to a dict and ``defaults``/``commands`` are
coerced to dicts before iteration, so hostile shapes render safely; the CSV
variant also tolerates non-string mapping keys via a ``str(key)`` sort key.
"""
from __future__ import annotations

import csv
import io
import json
from typing import Any, Callable, cast

import pytest

from ethscan.config import (
    format_config_report_csv,
    format_config_report_json,
    format_config_report_markdown,
)

CONFIG_FORMATTERS: list[Callable[[Any, Any], str]] = [
    format_config_report_json,
    format_config_report_markdown,
]


def _formatter_id(value: object) -> str:
    return getattr(value, "__name__", str(value))


# Hostile top-level config shapes (non-dict, non-mapping nested values, and
# mappings carrying non-string keys that a naive sort would reject).
HOSTILE_CONFIGS: list[Any] = [
    None,
    1,
    0,
    True,
    "config",
    ["not", "a", "dict"],
    3.14,
    {},
    {"defaults": None},
    {"defaults": 1},
    {"defaults": "x"},
    {"defaults": ["a", "b"]},
    {"commands": None},
    {"commands": 1},
    {"commands": ["x"]},
    {"defaults": {"a": 1, 2: "b", True: "c", None: "d"}},
    {"commands": {"cmd": {"opt": 1, 3: "v"}}},
    {"commands": {"cmd": ["not", "a", "dict"]}},
    {"defaults": {"nested": {"deep": [1, 2, {"x": None}]}}},
    {"_path": 123},
    {"_parse_error": 456},
    {"_path": None, "_parse_error": None},
]

# Hostile ``warnings`` for the two-parameter JSON/Markdown formatters.
HOSTILE_WARNINGS: list[Any] = [
    None,
    1,
    0,
    True,
    "warning",
    {"a": 1},
    3.14,
    [None],
    [1],
    ["ok", None, 1, 2.5, {"nested": True}],
]


@pytest.mark.parametrize("formatter", CONFIG_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("config", HOSTILE_CONFIGS)
def test_format_config_report_formatters_tolerate_hostile_config(
    formatter: Callable[[Any, Any], str], config: Any
) -> None:
    output = formatter(cast(Any, config), None)
    assert isinstance(output, str)
    assert "# ethscan Configuration" in output or "config_file" in output


@pytest.mark.parametrize("formatter", CONFIG_FORMATTERS, ids=_formatter_id)
@pytest.mark.parametrize("config", HOSTILE_CONFIGS)
@pytest.mark.parametrize("warnings", HOSTILE_WARNINGS)
def test_format_config_report_formatters_tolerate_hostile_warnings(
    formatter: Callable[[Any, Any], str], config: Any, warnings: Any
) -> None:
    output = formatter(cast(Any, config), cast(Any, warnings))
    assert isinstance(output, str)


def test_format_config_report_json_hostile_config_is_parseable() -> None:
    """The JSON variant must remain parseable even when config is hostile."""
    for config in HOSTILE_CONFIGS:
        output = format_config_report_json(cast(Any, config), None)
        parsed = json.loads(output)
        assert isinstance(parsed, dict)


def test_format_config_report_markdown_hostile_config_is_safe() -> None:
    """The Markdown variant renders a real header for any config shape."""
    for config in HOSTILE_CONFIGS:
        output = format_config_report_markdown(cast(Any, config), None)
        assert isinstance(output, str)
        assert "# ethscan Configuration" in output


@pytest.mark.parametrize("config", HOSTILE_CONFIGS)
def test_format_config_report_csv_tolerates_hostile_config(config: Any) -> None:
    output = format_config_report_csv(cast(Any, config))
    assert isinstance(output, str)
    # Still a parseable CSV with the canonical header row.
    rows = list(csv.reader(io.StringIO(output)))
    assert rows and rows[0] == ["section", "option", "value"]


def test_format_config_report_json_well_formed_preserved() -> None:
    config: dict[str, Any] = {
        "_path": "/tmp/x.yaml",
        "defaults": {"timeout": 5.0, "max_workers": 10},
        "commands": {"scan": {"ports": "common"}},
    }
    data = json.loads(format_config_report_json(config, None))
    assert data["config_file"] == "/tmp/x.yaml"
    assert data["defaults"]["timeout"] == 5.0
    assert data["commands"]["scan"]["ports"] == "common"


def test_format_config_report_markdown_well_formed_preserved() -> None:
    config: dict[str, Any] = {
        "_path": "/tmp/x.yaml",
        "defaults": {"timeout": 5.0},
        "commands": {"scan": {"ports": "common"}},
    }
    output = format_config_report_markdown(config, None)
    assert "## Global Defaults" in output
    assert "timeout" in output
    assert "## Per-Command Overrides" in output
    assert "### scan" in output


def test_format_config_report_markdown_renders_warnings() -> None:
    output = format_config_report_markdown({}, ["first warning", "second warning"])
    assert "## Warnings" in output
    assert "first warning" in output
    assert "second warning" in output


def test_format_config_report_json_renders_parse_error() -> None:
    config: dict[str, Any] = {"_parse_error": "boom: invalid yaml"}
    data = json.loads(format_config_report_json(config, None))
    assert data["parse_error"] == "boom: invalid yaml"
