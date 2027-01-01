"""Tests for the ethscan configuration module."""

from typing import Any

import json
import os
import stat
import sys

import pytest
import yaml
from click.testing import CliRunner

from pathlib import Path
from ethscan import cli
from ethscan.config import (
    CONFIG_CANDIDATES,
    DEFAULT_CONFIG,
    ConfigRewriteRefused,
    _candidate_paths,
    _has_circular_reference,
    _merge,
    _parse_set_value,
    _set_nested,
    build_default_map,
    dump_default_config,
    find_config_file,
    format_config_report_csv,
    format_config_report_json,
    format_config_report_markdown,
    _duplicate_root_keys,
    _duplicate_keys_in_node,
    _flow_section_end,
    _section_end,
    _split_top_level_key,
    load_config,
    save_config,
    validate_config,
)


def test_default_config_shape() -> None:
    assert DEFAULT_CONFIG == {"defaults": {}, "commands": {}}


def test_candidate_paths_explicit_first(tmp_path: Path) -> None:
    explicit = tmp_path / "explicit.yaml"
    paths = _candidate_paths(str(explicit))
    assert paths[0] == explicit
    assert CONFIG_CANDIDATES[0] in [str(p) for p in paths[1:]]


def test_find_config_file_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    assert find_config_file() is None


def test_find_config_file_explicit(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: {}\n")
    assert find_config_file(str(path)) == path


def test_find_config_file_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / "ethscan.yaml").write_text("defaults: {}\n")
    found = find_config_file()
    assert found is not None
    assert found.name == "ethscan.yaml"


def test_find_config_file_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / ".ethscan.yaml").write_text("defaults: {}\n")
    found = find_config_file()
    assert found is not None
    assert found.name == ".ethscan.yaml"


def test_load_config_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    config = load_config()
    assert config == {"defaults": {}, "commands": {}}


def test_load_config_explicit(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n")
    config = load_config(str(path))
    assert config["defaults"] == {"timeout": 5.0}
    assert config["commands"] == {"scan": {"ports": "common"}}
    assert config["_path"] == str(path)


def test_load_config_invalid_yaml(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("{{{\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "Failed to parse" in config["_parse_error"]


def test_load_config_yaml_that_nests_too_deeply(tmp_path: Path) -> None:
    """A file whose YAML nests deeper than the parser can read is unusable.

    The YAML parser raises a ``RecursionError`` for such a file, which is not
    a ``yaml.YAMLError``: the file is reported as a file that cannot be
    parsed, like a file with broken YAML.
    """
    path = tmp_path / "ethscan.yaml"
    path.write_text("{a: " * 5000 + "1" + "}" * 5000)
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "Failed to parse" in config["_parse_error"]


def test_load_config_circular_reference_is_parse_error(tmp_path: Path) -> None:
    """A config whose YAML anchors build a self-referential mapping is unusable.

    ``defaults: &a`` with ``timeout: *a`` inside it parses fine, but the
    resulting structure has no finite rendering: the JSON config report
    recurses into it until ``RecursionError``. The file is reported like a
    file with broken YAML instead of crashing the formatter.
    """
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: &a\n  timeout: *a\ncommands:\n  scan:\n    ports: common\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "Failed to parse" in config["_parse_error"]
    assert "circular reference" in config["_parse_error"]


def test_load_config_circular_reference_in_commands_is_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: {}\ncommands:\n  scan:\n    ports: &p [*p]\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "circular reference" in config["_parse_error"]


def test_load_config_non_mapping_defaults_is_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text('defaults: "oops"\ncommands:\n  scan:\n    ports: common\n')
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {"scan": {"ports": "common"}}
    assert "_parse_error" in config
    assert "'defaults' must be a mapping" in config["_parse_error"]


def test_load_config_non_mapping_commands_is_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults:\n  timeout: 5.0\ncommands: oops\n")
    config = load_config(str(path))
    assert config["defaults"] == {"timeout": 5.0}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "'commands' must be a mapping" in config["_parse_error"]


def test_load_config_both_non_mapping_sections_is_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: oops\ncommands: [1, 2]\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "'defaults' must be a mapping" in config["_parse_error"]
    assert "'commands' must be a mapping" in config["_parse_error"]


def test_load_config_shared_alias_is_not_circular(tmp_path: Path) -> None:
    """A shared alias reused in sibling positions is a DAG, not a cycle."""
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: &a\n  timeout: 5.0\ncommands:\n  scan: *a\n")
    config = load_config(str(path))
    assert "_parse_error" not in config
    assert config["defaults"] == {"timeout": 5.0}
    assert config["commands"] == {"scan": {"timeout": 5.0}}


def test_has_circular_reference() -> None:
    assert _has_circular_reference("scalar") is False
    assert _has_circular_reference({}) is False
    assert _has_circular_reference([]) is False
    assert _has_circular_reference({"a": [1, {"b": 2}]}) is False
    shared = {"x": 1}
    assert _has_circular_reference({"a": shared, "b": [shared]}) is False
    cyclic_dict: dict[str, object] = {}
    cyclic_dict["self"] = cyclic_dict
    assert _has_circular_reference(cyclic_dict) is True
    cyclic_list: list[object] = []
    cyclic_list.append(cyclic_list)
    assert _has_circular_reference(cyclic_list) is True


def test_has_circular_reference_alias_expansion() -> None:
    """Nested shared aliases (a DAG, not a cycle) are rejected only when
    their expanded form exceeds the budget.

    ``shared = [shared, shared]`` repeated builds the structure YAML
    anchors build for ``&a [*b, *b]`` over ``&b ...``: 30 levels expand to
    billions of visits, so the check must stop at the budget instead of
    walking the expansion. A shallow version expands to a few thousand
    visits and stays acceptable, like the sibling-alias case above.
    """
    shallow: list[object] = ["x"]
    for _ in range(10):
        shallow = [shallow, shallow]
    assert _has_circular_reference(shallow) is False
    deep: list[object] = ["x"]
    for _ in range(30):
        deep = [deep, deep]
    assert _has_circular_reference(deep) is True


def test_load_config_alias_expansion_bomb_is_parse_error(tmp_path: Path) -> None:
    """A YAML alias bomb in the retained sections is unusable, not a hang.

    Each level aliases the previous one twice, so a 25-line file expands
    to tens of millions of values: rendering the config report would
    flood, and the circular-reference walk itself would hang on every
    command invocation (the config loads for all of them). The file is
    reported like broken YAML instead.
    """
    lines = ["defaults:", '  a0: &a0 ["x"]']
    for i in range(1, 25):
        lines.append(f"  a{i}: &a{i} [*a{i-1}, *a{i-1}]")
    lines.append("  timeout: *a24")
    path = tmp_path / "ethscan.yaml"
    path.write_text("\n".join(lines) + "\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "Failed to parse" in config["_parse_error"]
    assert "expand excessively" in config["_parse_error"]


def test_load_config_duplicate_key_is_parse_error(tmp_path: Path) -> None:
    """A YAML mapping with duplicate keys is ambiguous and must not load
    silently (PyYAML would keep the last value and drop the rest).

    ``save_config`` already refuses to rewrite such files; ``load_config``
    rejects them the same way via ``_parse_error`` so a user's earlier
    entry is not silently lost.
    """
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults:\n  timeout: 5.0\n  timeout: 10.0\ncommands: {}\n")
    config = load_config(str(path))
    # PyYAML keeps the last value, so the data is still loadable; the
    # duplicate is surfaced as _parse_error instead of being silently lost.
    assert config["defaults"] == {"timeout": 10.0}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "Failed to parse" in config["_parse_error"]
    assert "duplicate key" in config["_parse_error"]
    assert "'timeout'" in config["_parse_error"]


def test_load_config_duplicate_top_level_key_is_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: {}\ndefaults: {}\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "duplicate key" in config["_parse_error"]
    assert "'defaults'" in config["_parse_error"]


def test_load_config_distinct_keys_still_load(tmp_path: Path) -> None:
    """Duplicate-key rejection must not reject legitimate configs."""
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults:\n  timeout: 5.0\n  workers: 50\ncommands:\n  scan:\n    ports: common\n")
    config = load_config(str(path))
    assert "_parse_error" not in config
    assert config["defaults"] == {"timeout": 5.0, "workers": 50}
    assert config["commands"] == {"scan": {"ports": "common"}}


@pytest.mark.skipif(sys.version_info < (3, 11), reason="no int-to-str digit limit before 3.11")
def test_load_config_huge_int_value_is_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults:\n  timeout: " + "9" * 5000 + "\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config
    assert "Failed to parse" in config["_parse_error"]


def test_load_config_non_dict_root(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("- a\n- b\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert "_parse_error" in config


def test_load_config_defaults_not_dict(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: [1, 2]\ncommands: {}\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}


def test_load_config_commands_not_dict(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: {}\ncommands: [1, 2]\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}


def test_load_config_missing_keys_filled(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("timeout: 5.0\n")
    config = load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}


def test_merge_global_and_command() -> None:
    merged = _merge({"timeout": 5.0, "workers": 50}, {"timeout": 1.0})
    assert merged == {"timeout": 1.0, "workers": 50}


def test_build_default_map_merges() -> None:
    config = {
        "defaults": {"timeout": 5.0, "workers": 50, "format": "json"},
        "commands": {"scan": {"timeout": 1.0, "ports": "common"}},
    }
    dm = build_default_map(config, "scan")
    # The documented ``format`` key is remapped to the working ``fmt`` Click
    # dest (the deprecated ``--format`` alias) so config-driven output format
    # actually takes effect while still allowing CLI overrides.
    assert dm == {"timeout": 1.0, "workers": 50, "fmt": "json", "ports": "common"}
    dm2 = build_default_map(config, "subdomains")
    assert dm2 == {"timeout": 5.0, "workers": 50, "fmt": "json"}


def test_build_default_map_format_key_remapped_to_fmt() -> None:
    """The documented ``format`` key must reach the working ``fmt`` dest."""
    config = {"defaults": {"format": "markdown"}, "commands": {}}
    assert build_default_map(config, "ping") == {"fmt": "markdown"}


def test_build_default_map_explicit_output_fmt_not_clobbered() -> None:
    """An explicit ``output_fmt`` in config is preserved alongside ``format``."""
    config = {"defaults": {"format": "json", "output_fmt": "markdown"}, "commands": {}}
    assert build_default_map(config, "ping") == {"output_fmt": "markdown", "fmt": "json"}


def test_build_default_map_command_level_format_remapped() -> None:
    config = {"defaults": {}, "commands": {"scan": {"format": "csv"}}}
    assert build_default_map(config, "scan") == {"fmt": "csv"}


def test_build_default_map_empty() -> None:
    assert build_default_map({"defaults": {}, "commands": {}}, "scan") == {}


def test_validate_config_clean() -> None:
    assert validate_config({"defaults": {}, "commands": {}}) == []


def test_validate_config_no_sections() -> None:
    """A config with neither section is valid; there is nothing to check."""
    assert validate_config({}) == []


def test_validate_config_defaults_with_no_known_options() -> None:
    """When no command accepts any option, defaults are left unchecked."""
    warnings = validate_config(
        {"defaults": {"timeout": 5.0}},
        known_commands=[],
        known_options={"scan": set()},
    )
    assert warnings == []


def test_validate_config_parse_error() -> None:
    cfg = {"defaults": {}, "commands": {}, "_parse_error": "boom"}
    warnings = validate_config(cfg)
    assert len(warnings) == 1
    assert "boom" in warnings[0]


def test_validate_config_defaults_not_dict() -> None:
    warnings = validate_config({"defaults": [1], "commands": {}})
    assert any("defaults" in w for w in warnings)


def test_validate_config_commands_not_dict() -> None:
    warnings = validate_config({"defaults": {}, "commands": [1]})
    assert any("commands" in w for w in warnings)


def test_validate_config_command_opts_not_dict() -> None:
    warnings = validate_config({"defaults": {}, "commands": {"scan": [1]}})
    assert any("scan" in w for w in warnings)


def test_validate_config_unknown_command() -> None:
    warnings = validate_config(
        {"defaults": {}, "commands": {"nonexistentcmd": {"foo": "bar"}}},
        known_commands=["scan"],
    )
    assert any("nonexistentcmd" in w for w in warnings)


def test_validate_config_known_command_clean() -> None:
    warnings = validate_config(
        {"defaults": {}, "commands": {"scan": {"ports": "common"}}},
        known_commands=["scan"],
    )
    assert warnings == []


def test_validate_config_unknown_option() -> None:
    """A config option that the command does not accept is warned about."""
    warnings = validate_config(
        {"defaults": {}, "commands": {"scan": {"potrs": "common"}}},
        known_commands=["scan"],
        known_options={"scan": {"ports", "profile", "timeout", "workers"}},
    )
    assert any("potrs" in w and "scan" in w for w in warnings)


def test_validate_config_known_option_clean() -> None:
    """A valid config option for a command produces no warning."""
    warnings = validate_config(
        {"defaults": {}, "commands": {"scan": {"ports": "common"}}},
        known_commands=["scan"],
        known_options={"scan": {"ports"}},
    )
    assert warnings == []


def test_validate_config_format_key_counts_as_fmt() -> None:
    """The documented ``format`` key remaps to the ``fmt`` dest and is known."""
    warnings = validate_config(
        {"defaults": {}, "commands": {"cidr": {"format": "json"}}},
        known_commands=["cidr"],
        known_options={"cidr": {"fmt", "output_fmt", "cidr"}},
    )
    assert warnings == []


def test_validate_config_format_key_without_fmt_is_unknown() -> None:
    """If a command does not accept ``fmt``, ``format`` is flagged as unknown."""
    warnings = validate_config(
        {"defaults": {}, "commands": {"cidr": {"format": "json"}}},
        known_commands=["cidr"],
        known_options={"cidr": {"output_fmt"}},
    )
    assert any("format" in w and "cidr" in w for w in warnings)


def test_validate_config_defaults_are_not_option_checked() -> None:
    """Global defaults are not validated against per-command options, so a
    value valid for one command but not another is not flagged as noise."""
    warnings = validate_config(
        {"defaults": {"timeout": 5.0}, "commands": {}},
        known_commands=[],
        known_options={},
    )
    assert warnings == []


def test_validate_config_unknown_default_option() -> None:
    """A typo in global defaults is flagged, because defaults are merged into
    every command's default map and would otherwise be silently ignored."""
    warnings = validate_config(
        {"defaults": {"timeot": 5.0}, "commands": {}},
        known_commands=[],
        known_options={"scan": {"ports", "profile", "timeout", "workers"}},
    )
    assert any("timeot" in w and "defaults" in w for w in warnings)


def test_validate_config_known_default_option_clean() -> None:
    """A default option accepted by at least one command produces no warning."""
    warnings = validate_config(
        {"defaults": {"timeout": 5.0}, "commands": {}},
        known_commands=[],
        known_options={"scan": {"ports", "profile", "timeout", "workers"}},
    )
    assert warnings == []


def test_validate_config_format_key_in_defaults_is_known() -> None:
    """The documented ``format`` key remaps to ``fmt`` and is known in defaults."""
    warnings = validate_config(
        {"defaults": {"format": "markdown"}, "commands": {}},
        known_commands=[],
        known_options={"scan": {"fmt", "output_fmt", "ports"}},
    )
    assert warnings == []


def test_validate_config_with_real_cli_commands() -> None:
    """The real CLI commands are used to validate configured options."""
    known_options: dict[str, set[str]] = {
        name: {param.name for param in command.params if param.name is not None}
        for name, command in cli.cli.commands.items()
    }
    assert "scan" in known_options
    # A valid option for scan produces no warning.
    warnings = validate_config(
        {"defaults": {}, "commands": {"scan": {"ports": "common"}}},
        known_commands=sorted(known_options),
        known_options=known_options,
    )
    assert not any("scan" in w for w in warnings)
    # An unknown option for scan produces a warning.
    warnings = validate_config(
        {"defaults": {}, "commands": {"scan": {"bogus-option": "x"}}},
        known_commands=sorted(known_options),
        known_options=known_options,
    )
    assert any("bogus-option" in w and "scan" in w for w in warnings)
    # An unknown option in global defaults produces a warning too.
    warnings = validate_config(
        {"defaults": {"bogus-default": 1}, "commands": {}},
        known_commands=sorted(known_options),
        known_options=known_options,
    )
    assert any("bogus-default" in w and "defaults" in w for w in warnings)
    # A valid global default produces no warning.
    warnings = validate_config(
        {"defaults": {"timeout": 5.0}, "commands": {}},
        known_commands=sorted(known_options),
        known_options=known_options,
    )
    assert warnings == []


def test_dump_default_config_is_yaml() -> None:
    sample = dump_default_config()
    parsed = yaml.safe_load(sample)
    assert isinstance(parsed, dict)
    assert "defaults" in parsed
    assert "commands" in parsed
    assert parsed["defaults"]["timeout"] == 5.0
    assert "scan" in parsed["commands"]
    assert "subdomains" in parsed["commands"]


def test_dump_default_config_has_comments() -> None:
    sample = dump_default_config()
    assert "# Global defaults" in sample
    assert "# Per-command overrides" in sample


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


def test_format_config_report_csv_basic() -> None:
    config = {
        "_path": "/etc/ethscan.yaml",
        "_parse_error": None,
        "defaults": {"timeout": 3.0, "workers": 50},
        "commands": {
            "scan": {"timeout": 5.0},
            "subdomains": {"workers": 100},
        },
    }
    output = format_config_report_csv(config)
    lines = output.splitlines()
    assert lines[0] == "section,option,value"
    assert "config,path,/etc/ethscan.yaml" in lines
    assert "defaults,timeout,3.0" in lines
    assert "defaults,workers,50" in lines
    assert "commands.scan,timeout,5.0" in lines
    assert "commands.subdomains,workers,100" in lines


def test_format_config_report_csv_empty() -> None:
    config: dict[str, Any] = {}
    output = format_config_report_csv(config)
    lines = output.splitlines()
    assert lines[0] == "section,option,value"
    assert len(lines) == 1


def test_format_config_report_csv_missing_fields() -> None:
    config = {"_path": "/cfg.yaml"}
    output = format_config_report_csv(config)
    lines = output.splitlines()
    assert lines[0] == "section,option,value"
    assert "config,path,/cfg.yaml" in lines


def test_format_config_report_csv_escaping() -> None:
    config = {
        "defaults": {"note": "Hello, World"},
        "commands": {"scan": {"comment": "value, with, commas"}},
    }
    output = format_config_report_csv(config)
    assert '"Hello, World"' in output


@pytest.mark.parametrize(
    "defaults",
    [
        {1: "a", "timeout": 5},
        {True: "x", 1.5: "y", None: "z"},
        {2: "b", 1: "a"},
        {0: "zero", "workers": 50},
    ],
)
def test_format_config_report_csv_non_string_default_keys_do_not_crash(
    defaults: dict[Any, Any],
) -> None:
    # A YAML mapping may carry non-string keys (int/bool/float/None). ``sorted``
    # on the raw items raises ``TypeError`` comparing mixed key types; the CSV
    # formatter must instead render every key (stringified) like JSON/Markdown.
    config: dict[str, Any] = {"defaults": defaults, "commands": {}}
    output = format_config_report_csv(config)
    lines = output.splitlines()
    assert lines[0] == "section,option,value"
    default_rows = [line for line in lines if line.startswith("defaults,")]
    assert len(default_rows) == len(defaults)


def test_format_config_report_csv_non_string_command_and_option_keys() -> None:
    config: dict[str, Any] = {
        "defaults": {},
        "commands": {
            1: {2: "b", "ports": "common"},
            "scan": {3: "c", "timeout": 5},
        },
    }
    output = format_config_report_csv(config)
    lines = output.splitlines()
    assert lines[0] == "section,option,value"
    assert "commands.1,ports,common" in lines
    assert "commands.1,2,b" in lines
    assert "commands.scan,timeout,5" in lines
    assert "commands.scan,3,c" in lines


def test_format_config_report_csv_string_keys_remain_sorted() -> None:
    # The fix must not change ordering for the normal all-string case.
    config: dict[str, Any] = {
        "defaults": {"workers": 50, "timeout": 3.0},
        "commands": {"subdomains": {"workers": 100}, "scan": {"timeout": 5.0}},
    }
    output = format_config_report_csv(config)
    default_keys = [
        line.split(",")[1]
        for line in output.splitlines()
        if line.startswith("defaults,")
    ]
    assert default_keys == sorted(default_keys)
    command_names = [
        line.split(",")[0][len("commands.") :]
        for line in output.splitlines()
        if line.startswith("commands.")
    ]
    assert command_names == sorted(command_names)


def test_config_csv_non_string_keys_cli(tmp_path: Path) -> None:
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text("defaults:\n  1: a\n  timeout: 5\n")
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--config", str(cfg), "--format", "csv"])
    assert result.exit_code == 0, result.output
    assert "defaults,1,a" in result.output
    assert "defaults,timeout,5" in result.output


def test_config_json_nonfinite_yaml_values_are_strict_json_cli(tmp_path: Path) -> None:
    # YAML `.inf`/`.nan`/`-.inf` values reach the JSON report verbatim;
    # they must be rendered as JSON strings so the output is strict JSON.
    cfg = tmp_path / "ethscan.yaml"
    cfg.write_text(
        "defaults:\n  timeout: .inf\n  threshold: .nan\n"
        "commands:\n  scan:\n    workers: -.inf\n"
    )
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--config", str(cfg), "--format", "json"])
    assert result.exit_code == 0, result.output

    def _reject(token: str) -> Any:
        raise ValueError(f"non-strict JSON token: {token}")

    parsed = json.loads(result.output, parse_constant=_reject)
    assert parsed["defaults"]["timeout"] == "Infinity"
    assert parsed["defaults"]["threshold"] == "NaN"
    assert parsed["commands"]["scan"]["workers"] == "-Infinity"

def test_format_config_report_json_basic() -> None:
    config = {
        "_path": "/etc/ethscan.yaml",
        "defaults": {"timeout": 3.0},
        "commands": {"scan": {"ports": "common"}},
    }
    output = format_config_report_json(config)
    parsed = json.loads(output)
    assert parsed["config_file"] == "/etc/ethscan.yaml"
    assert parsed["defaults"] == {"timeout": 3.0}
    assert parsed["commands"] == {"scan": {"ports": "common"}}
    assert "parse_error" not in parsed

def test_format_config_report_json_with_parse_error() -> None:
    config = {"_parse_error": "Failed to parse"}
    parsed = json.loads(format_config_report_json(config))
    assert parsed["parse_error"] == "Failed to parse"

def test_format_config_report_markdown_includes_notes() -> None:
    """The markdown report ends with a Notes section explaining precedence.

    Regression guard: the refactor that extracted formatting into
    ``format_config_report_markdown`` initially dropped the Notes section that
    the inline CLI code emitted.
    """
    config = {
        "_path": "/etc/ethscan.yaml",
        "defaults": {"timeout": 3.0},
        "commands": {"scan": {"ports": "common"}},
    }
    output = format_config_report_markdown(config)
    assert "# ethscan Configuration" in output
    assert "## Global Defaults" in output
    assert "## Per-Command Overrides" in output
    assert "## Notes" in output
    assert "CLI arguments always take precedence over config values." in output
    assert "ethscan config --init PATH" in output

def test_format_config_report_markdown_no_file_includes_notes() -> None:
    """Notes render even when no config file is found (built-in defaults)."""
    output = format_config_report_markdown({})
    assert "No config file found" in output
    assert "## Notes" in output
    assert "CLI arguments always take precedence over config values." in output

def test_find_config_file_oserror_on_is_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)

    class BadPath:
        def is_file(self) -> Any:
            raise OSError("boom")

    monkeypatch.setattr(
        "ethscan.config._candidate_paths",
        lambda explicit=None: [BadPath()],
    )
    assert find_config_file() is None


def test_load_config_oserror_on_open(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: {}\n")
    import builtins

    import ethscan.config as cfg

    original_open = builtins.open

    def bad_open(*args: Any, **kwargs: Any) -> Any:
        raise OSError("nope")

    builtins.open = bad_open
    try:
        config = cfg.load_config(str(path))
        assert config["defaults"] == {}
        assert config["commands"] == {}
        assert "_path" in config
        assert "_parse_error" in config
        assert "Failed to read" in config["_parse_error"]
    finally:
        builtins.open = original_open


def test_build_default_map_non_dict_overrides(tmp_path: Path) -> None:
    config = {
        "defaults": {"timeout": 5.0},
        "commands": {"scan": [1, 2, 3]},
    }
    dm = build_default_map(config, "scan")
    assert dm == {"timeout": 5.0}


def test_config_path_string_returns_none() -> None:
    from ethscan.config import config_path_string

    assert config_path_string({}) is None
    assert config_path_string({"_path": 123}) is None
    assert config_path_string({"_path": None}) is None



def test_config_path_string_returns_path() -> None:
    from ethscan.config import config_path_string

    assert config_path_string({"_path": "/etc/ethscan.yaml"}) == "/etc/ethscan.yaml"
def test_format_config_report_csv_includes_parse_error(tmp_path: Path) -> None:
    from ethscan.config import format_config_report_csv

    config = {"_parse_error": "bad parse"}
    output = format_config_report_csv(config)
    assert "parse_error" in output
    assert "bad parse" in output


# ---------------------------------------------------------------------------
# CLI-level ``config --init``
# ---------------------------------------------------------------------------


def test_config_cli_init_writes_a_sample_config(tmp_path: Path) -> None:
    """``config --init`` writes a sample config the config loader can read.

    The written file must be valid YAML that ``load_config`` parses into the
    documented schema, so a user can initialize a config and start using it.
    """
    init_path = tmp_path / "ethscan.yaml"
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--init", str(init_path)])
    assert result.exit_code == 0, result.output
    assert init_path.is_file()
    assert init_path.read_text() == dump_default_config()
    loaded = load_config(str(init_path))
    assert loaded["defaults"] == {"timeout": 5.0, "workers": 50, "format": "json"}
    assert "scan" in loaded["commands"]
    assert "subdomains" in loaded["commands"]


def test_config_cli_init_creates_missing_parent_dirs(tmp_path: Path) -> None:
    """``config --init`` creates the parent directories of the target path.

    ``config --init`` writes through ``write_text``, so a path whose parents do
    not exist yet is still a valid destination.
    """
    init_path = tmp_path / "deep" / "nested" / "ethscan.yaml"
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--init", str(init_path)])
    assert result.exit_code == 0, result.output
    assert init_path.is_file()
    assert init_path.parent.is_dir()
    assert load_config(str(init_path))["defaults"] == {
        "timeout": 5.0,
        "workers": 50,
        "format": "json",
    }


def test_config_cli_init_refuses_out_together(tmp_path: Path) -> None:
    """``config --init`` and ``--out`` are mutually exclusive.

    ``--init`` writes a sample config and has no report to redirect, so the two
    options cannot be used together and the command reports a usage error
    instead of silently ignoring ``--out``.
    """
    init_path = tmp_path / "ethscan.yaml"
    out_path = tmp_path / "out.txt"
    runner = CliRunner()
    result = runner.invoke(
        cli.cli, ["config", "--init", str(init_path), "--out", str(out_path)]
    )
    assert result.exit_code == 2, result.output
    assert "--init and --out cannot be used together" in result.output
    assert not init_path.is_file()
    assert not out_path.is_file()


def test_config_cli_init_refuses_to_overwrite_existing_file(tmp_path: Path) -> None:
    """``config --init PATH`` refuses to replace an existing file.

    ``--init`` creates a new sample config. Previously it silently
    overwrote whatever was at PATH -- including a hand-edited config --
    and reported success, the same data-loss hazard ``--set`` refuses for
    an unparseable file. Now it is a usage error (exit code 2) naming
    ``--init`` and the file is left byte-for-byte untouched.
    """
    init_path = tmp_path / "ethscan.yaml"
    original = "# MY IMPORTANT CONFIG\ndefaults:\n  timeout: 99\n"
    init_path.write_text(original, encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--init", str(init_path)])
    assert result.exit_code == 2, result.output
    assert "Traceback (most recent call last)" not in result.output
    assert "'--init'" in result.output
    assert "already exists" in result.output
    assert init_path.read_text(encoding="utf-8") == original


def test_config_cli_init_refuses_existing_directory(tmp_path: Path) -> None:
    """``config --init`` on an existing directory is a usage error."""
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--init", str(tmp_path)])
    assert result.exit_code == 2, result.output
    assert "already exists" in result.output
    assert tmp_path.is_dir()


def test_config_cli_init_refuses_broken_symlink(tmp_path: Path) -> None:
    """``config --init`` on a broken symlink is a usage error.

    Writing through a broken symlink would create its target file, so the
    refusal uses ``lexists`` semantics: the link counts as existing, the
    link is left in place, and the target is not created.
    """
    target = tmp_path / "elsewhere.yaml"
    link = tmp_path / "ethscan.yaml"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks not available on this platform")
    runner = CliRunner()
    result = runner.invoke(cli.cli, ["config", "--init", str(link)])
    assert result.exit_code == 2, result.output
    assert "already exists" in result.output
    assert link.is_symlink()
    assert not target.exists()


def test_config_set_follows_symlinked_config(tmp_path: Path) -> None:
    """``config --set`` updates the symlink target and preserves the link."""
    target = tmp_path / "ethscan.yaml"
    target.write_text("defaults:\n  timeout: 1.0\n")
    link = tmp_path / "link.yaml"
    link.symlink_to(target)
    runner = CliRunner()
    result = runner.invoke(
        cli.cli,
        ["config", "--config", str(link), "--set", "defaults.timeout=2.0"],
    )
    assert result.exit_code == 0, result.output
    assert link.is_symlink()
    assert "timeout: 2.0" in target.read_text()
    assert "timeout: 1.0" not in target.read_text()


def test_candidate_paths_xdg_base_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover line 94: when XDG_CONFIG_HOME is unset, ~/.config is used."""
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    paths = _candidate_paths()
    # The XDG candidates are appended relative to tmp_path/.config.
    assert any(p == tmp_path / ".config" / "ethscan/ethscan.yaml" for p in paths)


def test_load_config_yaml_is_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover line 135: when PyYAML is not importable, load_config reports it."""
    path = tmp_path / "ethscan.yaml"
    path.write_text("defaults: {}\n")
    import ethscan.config as cfg

    monkeypatch.setattr(cfg, "yaml", None)
    config = cfg.load_config(str(path))
    assert config["defaults"] == {}
    assert config["commands"] == {}
    assert config["_path"] == str(path)
    assert "_parse_error" in config
    assert "PyYAML is required" in config["_parse_error"]


# ---------------------------------------------------------------------------
# ``config --set`` helpers: _parse_set_value / _set_nested / save_config
# ---------------------------------------------------------------------------


def test_parse_set_value_json_scalars() -> None:
    """``--set`` values are parsed as JSON when possible (numbers/bools/null)."""
    assert _parse_set_value("7.5") == 7.5
    assert _parse_set_value("7") == 7
    assert _parse_set_value("true") is True
    assert _parse_set_value("false") is False
    assert _parse_set_value("null") is None


def test_parse_set_value_json_containers() -> None:
    """JSON lists/objects are decoded into real Python containers."""
    assert _parse_set_value('["a", "b"]') == ["a", "b"]
    assert _parse_set_value('{"k": 1}') == {"k": 1}


def test_parse_set_value_string_fallback() -> None:
    """A value that is not valid JSON falls back to the raw string."""
    assert _parse_set_value("common") == "common"
    assert _parse_set_value("") == ""
    assert _parse_set_value("a=b") == "a=b"


@pytest.mark.skipif(sys.version_info < (3, 11), reason="no int-to-str digit limit before 3.11")
def test_parse_set_value_huge_int_falls_back_to_string() -> None:
    assert _parse_set_value("9" * 5000) == "9" * 5000


def test_set_nested_defaults_scalar() -> None:
    """Setting ``defaults.<key>`` writes a scalar into the defaults section."""
    config: dict[str, Any] = {"defaults": {}, "commands": {}}
    _set_nested(config, "defaults.timeout", 5.0)
    assert config["defaults"] == {"timeout": 5.0}


def test_set_nested_commands_creates_intermediate() -> None:
    """A missing intermediate command section is created on demand."""
    config: dict[str, Any] = {"defaults": {}, "commands": {}}
    _set_nested(config, "commands.scan.ports", "common")
    assert config["commands"] == {"scan": {"ports": "common"}}


def test_set_nested_deep_key() -> None:
    """Dot notation deeper than one level under a command is honored."""
    config: dict[str, Any] = {"defaults": {}, "commands": {}}
    _set_nested(config, "commands.scan.deep.key", "v")
    assert config["commands"] == {"scan": {"deep": {"key": "v"}}}


def test_set_nested_invalid_section_raises() -> None:
    """Only ``defaults`` and ``commands`` are valid top-level sections."""
    config: dict[str, Any] = {"defaults": {}, "commands": {}}
    with pytest.raises(ValueError, match="must be 'defaults' or 'commands'"):
        _set_nested(config, "other.x", 1)


def test_set_nested_requires_two_segments() -> None:
    """A bare section name (``defaults``) is not a settable key."""
    config: dict[str, Any] = {"defaults": {}, "commands": {}}
    with pytest.raises(ValueError, match="section.option"):
        _set_nested(config, "defaults", 99)


@pytest.mark.parametrize(
    "key",
    [
        "commands..ports",
        "defaults..timeout",
        "commands.scan..ports",
        "commands.scan.",
        "commands.",
        "commands. .ports",
        "commands. scan.ports",
        "defaults. timeout",
    ],
)
def test_set_nested_refuses_empty_path_segments(key: str) -> None:
    """An empty or padded segment would create an invalid command/option name."""
    config: dict[str, Any] = {
        "defaults": {"timeout": 5.0},
        "commands": {"scan": {"ports": "common"}},
    }
    with pytest.raises(ValueError, match="path segments"):
        _set_nested(config, key, 80)
    assert config == {
        "defaults": {"timeout": 5.0},
        "commands": {"scan": {"ports": "common"}},
    }


def test_set_nested_replaces_non_dict_section() -> None:
    """A non-dict value in the section slot is replaced by a fresh dict."""
    config: dict[str, Any] = {"defaults": 5, "commands": {}}
    _set_nested(config, "defaults.timeout", 3)
    assert config["defaults"] == {"timeout": 3}


def test_set_nested_replaces_non_dict_intermediate() -> None:
    """A non-dict intermediate is replaced so the value is not dropped."""
    config: dict[str, Any] = {"commands": {"scan": "oops"}}
    _set_nested(config, "commands.scan.ports", "common")
    assert config["commands"]["scan"] == {"ports": "common"}


def test_set_nested_preserves_existing_dict_intermediate() -> None:
    """An existing dict intermediate is reused and keeps its other keys."""
    config: dict[str, Any] = {"commands": {"scan": {"existing": 1}}}
    _set_nested(config, "commands.scan.ports", "common")
    assert config["commands"]["scan"] == {"existing": 1, "ports": "common"}


def test_set_nested_refuses_scalar_defaults_intermediate() -> None:
    """A scalar option cannot be traversed by a deeper path (no data loss)."""
    config: dict[str, Any] = {"defaults": {"timeout": 5.0}, "commands": {}}
    with pytest.raises(ValueError, match="'timeout' is not a mapping"):
        _set_nested(config, "defaults.timeout.foo", 1)
    assert config["defaults"] == {"timeout": 5.0}


def test_set_nested_refuses_scalar_command_option_intermediate() -> None:
    """A scalar command option cannot be traversed by a deeper path."""
    config: dict[str, Any] = {
        "defaults": {},
        "commands": {"scan": {"ports": "common"}},
    }
    with pytest.raises(ValueError, match="'ports' is not a mapping"):
        _set_nested(config, "commands.scan.ports.foo", 1)
    assert config["commands"] == {"scan": {"ports": "common"}}


def test_set_nested_creates_missing_section() -> None:
    """A missing section is created instead of being refused."""
    config: dict[str, Any] = {"commands": {}}
    _set_nested(config, "defaults.timeout", 3)
    assert config == {"defaults": {"timeout": 3}, "commands": {}}


def test_set_nested_refuses_deep_path_through_non_dict_section() -> None:
    """A deep path through a non-mapping section refuses instead of replacing it."""
    config: dict[str, Any] = {"defaults": 5}
    with pytest.raises(ValueError, match="section 'defaults' is not a mapping"):
        _set_nested(config, "defaults.timeout.foo", 1)
    assert config == {"defaults": 5}


def test_set_nested_refuses_replacing_command_mapping_with_non_mapping() -> None:
    """Replacing a command block with a scalar would drop all of its options."""
    config: dict[str, Any] = {
        "defaults": {},
        "commands": {"scan": {"ports": "common", "profile": "normal"}},
    }
    with pytest.raises(
        ValueError, match="refusing to replace it with a non-mapping value"
    ):
        _set_nested(config, "commands.scan", 1)
    assert config["commands"]["scan"] == {"ports": "common", "profile": "normal"}


def test_set_nested_allows_setting_option_under_command_mapping() -> None:
    """A scalar option under a command mapping is still updated in place."""
    config: dict[str, Any] = {
        "defaults": {},
        "commands": {"scan": {"ports": "common", "profile": "normal"}},
    }
    _set_nested(config, "commands.scan.ports", "high")
    assert config["commands"]["scan"] == {"ports": "high", "profile": "normal"}


def test_set_nested_allows_replacing_command_mapping_with_mapping() -> None:
    """An explicit mapping replacement of a command block is allowed."""
    config: dict[str, Any] = {
        "defaults": {},
        "commands": {"scan": {"ports": "common", "profile": "normal"}},
    }
    _set_nested(config, "commands.scan", {"timeout": 2})
    assert config["commands"]["scan"] == {"timeout": 2}


def test_set_nested_allows_creating_new_command_with_non_mapping() -> None:
    """Only replacing an existing command mapping is refused; creation still works."""
    config: dict[str, Any] = {"defaults": {}, "commands": {}}
    _set_nested(config, "commands.scan", 1)
    assert config["commands"]["scan"] == 1


def test_save_config_roundtrip(tmp_path: Path) -> None:
    """A config saved with ``save_config`` loads back identically."""
    path = tmp_path / "out.yaml"
    save_config(
        {"defaults": {"timeout": 5.0}, "commands": {"scan": {"ports": "common"}}},
        str(path),
    )
    loaded = load_config(str(path))
    assert loaded["defaults"] == {"timeout": 5.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_save_config_excludes_metadata(tmp_path: Path) -> None:
    """Metadata keys (_path, _parse_error) are never written to disk."""
    path = tmp_path / "out.yaml"
    save_config(
        {
            "defaults": {"timeout": 1},
            "commands": {},
            "_path": "/some/path",
            "_parse_error": "boom",
        },
        str(path),
    )
    text = path.read_text()
    assert "_path" not in text
    assert "_parse_error" not in text
    assert "boom" not in text


def test_save_config_drops_empty_sections(tmp_path: Path) -> None:
    """Empty sections are omitted but the file still loads as empty config."""
    path = tmp_path / "out.yaml"
    save_config({"defaults": {}, "commands": {}}, str(path))
    loaded = load_config(str(path))
    assert loaded["defaults"] == {}
    assert loaded["commands"] == {}


def test_save_config_requires_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``save_config`` refuses to write when PyYAML is unavailable."""
    import ethscan.config as cfg

    monkeypatch.setattr(cfg, "yaml", None)
    with pytest.raises(RuntimeError, match="PyYAML is required"):
        cfg.save_config({"defaults": {}, "commands": {}}, str(tmp_path / "x.yaml"))


def test_save_config_preserves_comment_and_unknown_key(tmp_path: Path) -> None:
    """In-place rewrite keeps comments and unrecognized top-level keys."""
    path = tmp_path / "ethscan.yaml"
    raw = (
        "# keep me\n"
        "defaults:\n"
        "  timeout: 5.0\n"
        "custom_key: hello\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    path.write_text(raw)
    save_config(
        {"defaults": {"timeout": 9.0}, "commands": {"scan": {"ports": "common"}}},
        str(path),
        raw_text=raw,
    )
    text = path.read_text()
    assert "# keep me" in text
    assert "custom_key: hello" in text
    assert "timeout: 9.0" in text
    assert "ports: common" in text
    loaded = load_config(str(path))
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}
    # The unknown key survives in the file text even though load_config only
    # models the defaults/commands schema.
    assert yaml.safe_load(text)["custom_key"] == "hello"


def test_save_config_roundtrip_with_unknown_top_level_keys(tmp_path: Path) -> None:
    """Several unknown keys survive an in-place rewrite of defaults/commands."""
    path = tmp_path / "ethscan.yaml"
    raw = (
        "# header\n"
        "defaults:\n"
        "  workers: 10\n"
        "extra_one: 1\n"
        "commands:\n"
        "  scan:\n"
        "    timeout: 1.0\n"
        "extra_two:\n"
        "  nested: value\n"
    )
    path.write_text(raw)
    save_config(
        {"defaults": {"workers": 20}, "commands": {"scan": {"timeout": 2.0}}},
        str(path),
        raw_text=raw,
    )
    loaded = load_config(str(path))
    assert loaded["defaults"] == {"workers": 20}
    assert loaded["commands"] == {"scan": {"timeout": 2.0}}
    # Unknown top-level keys survive in the file text (load_config only models
    # the defaults/commands schema).
    persisted = yaml.safe_load(path.read_text())
    assert persisted["extra_one"] == 1
    assert persisted["extra_two"] == {"nested": "value"}
    text = path.read_text()
    assert "# header" in text
    assert "extra_one: 1" in text
    assert "extra_two:" in text


def test_save_config_refuses_yaml_anchors(tmp_path: Path) -> None:
    """YAML anchors/aliases are refused rather than risk dangling references."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults: &a\n  timeout: 5.0\ncustom_key: *a\n"
    path.write_text(raw)
    original = path.read_text()
    with pytest.raises(ConfigRewriteRefused, match="anchors or aliases"):
        save_config(
            {"defaults": {"timeout": 9.0}, "commands": {}},
            str(path),
            raw_text=raw,
        )
    # The file is left byte-for-byte intact.
    assert path.read_text() == original


def test_save_config_refuses_non_mapping_root(tmp_path: Path) -> None:
    """A config whose root is not a mapping is refused."""
    path = tmp_path / "ethscan.yaml"
    raw = "- item one\n- item two\n"
    path.write_text(raw)
    original = path.read_text()
    with pytest.raises(ConfigRewriteRefused):
        save_config(
            {"defaults": {}, "commands": {}},
            str(path),
            raw_text=raw,
        )
    assert path.read_text() == original


def test_save_config_serializes_empty_section_header(tmp_path: Path) -> None:
    """An empty ``defaults:``/``commands:`` header round-trips through
    ``_serialize_section``'s empty-body branch."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults:\ncommands:\n  scan:\n    ports: common\n"
    path.write_text(raw)
    save_config(
        {"defaults": {}, "commands": {"scan": {"ports": "common"}}},
        str(path),
        raw_text=raw,
    )
    text = path.read_text()
    assert text.startswith("defaults:\n")
    assert "commands:\n  scan:\n    ports: common\n" in text
    loaded = load_config(str(path))
    assert loaded["defaults"] == {}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_save_config_refuses_unparseable_without_anchors(tmp_path: Path) -> None:
    """Unparseable YAML without anchors/aliases hits the safe_load error path."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults: {a: 1\n"
    path.write_text(raw)
    original = path.read_text()
    with pytest.raises(ConfigRewriteRefused, match="cannot be parsed"):
        save_config(
            {"defaults": {"timeout": 9.0}, "commands": {}},
            str(path),
            raw_text=raw,
        )
    # The file is left byte-for-byte intact.
    assert path.read_text() == original


def test_save_config_preserves_blank_line_between_sections(tmp_path: Path) -> None:
    """Blank/comment lines between sections are preserved in the main loop."""
    path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "\n"
        "# separator\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    path.write_text(raw)
    save_config(
        {"defaults": {"timeout": 9.0}, "commands": {"scan": {"ports": "common"}}},
        str(path),
        raw_text=raw,
    )
    text = path.read_text()
    assert "# separator" in text
    assert "timeout: 9.0" in text
    assert "ports: common" in text
    loaded = load_config(str(path))
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_save_config_refuses_non_representable_value(tmp_path: Path) -> None:
    """A value PyYAML cannot represent is refused rather than silently dropped."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults:\ncommands:\n"
    path.write_text(raw)
    original = path.read_text()
    with pytest.raises(ConfigRewriteRefused, match="rewritten config cannot be parsed"):
        save_config(
            {"defaults": {"answer": object()}, "commands": {}},
            str(path),
            raw_text=raw,
        )
    # The file is left byte-for-byte intact.
    assert path.read_text() == original


# ---------------------------------------------------------------------------
# ``config --set`` CLI behaviour
# ---------------------------------------------------------------------------


def _isolate_config_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Pin cwd, home and XDG so config discovery is fully deterministic."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")


def test_config_cli_set_creates_config_when_none(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` with no existing config writes a new file in the cwd."""
    _isolate_config_home(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "defaults.timeout=7.5"])
    assert result.exit_code == 0, result.output
    created = tmp_path / "ethscan.yaml"
    assert created.is_file()
    assert load_config(str(created))["defaults"] == {"timeout": 7.5}


def test_config_cli_set_updates_existing_preserves_other_keys(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--set`` updates one value and leaves the rest of the file intact."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text("defaults:\n  timeout: 1\n  workers: 10\n")
    result = CliRunner().invoke(cli.cli, ["config", "--set", "defaults.timeout=9"])
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"]["timeout"] == 9
    assert loaded["defaults"]["workers"] == 10


def test_config_cli_set_refuses_scalar_intermediate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--set`` refuses to overwrite a scalar with a nested mapping."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults:\n  timeout: 5.0\n  workers: 50\n"
        "commands:\n  scan:\n    ports: common\n"
    )
    before = cfg_path.read_text()
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout.foo=1"],
    )
    assert result.exit_code == 2, result.output
    assert "Traceback" not in result.output
    assert "not a mapping" in result.output
    assert cfg_path.read_text() == before
    assert load_config(str(cfg_path))["defaults"] == {"timeout": 5.0, "workers": 50}


@pytest.mark.parametrize(
    "key",
    [
        "commands..ports",
        "defaults..timeout",
        "commands.scan..ports",
        "commands.scan.",
        "commands.",
        "commands. .ports",
        "commands. scan.ports",
        "defaults. timeout",
    ],
)
def test_config_cli_set_refuses_empty_path_segments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, key: str
) -> None:
    """``--set`` refuses empty/padded path segments instead of writing bad names."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", f"{key}=80"],
    )
    assert result.exit_code == 2, result.output
    assert "Traceback" not in result.output
    assert "path segments" in result.output
    assert cfg_path.read_text() == original


def test_config_cli_set_multiple_values(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Multiple ``--set`` options are all applied in one invocation."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--set", "defaults.timeout=9", "--set", "commands.scan.ports=common"],
    )
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"]["timeout"] == 9
    assert loaded["commands"]["scan"]["ports"] == "common"


def test_config_cli_set_invalid_no_equals(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A ``--set`` value without ``=`` is a usage error and writes nothing."""
    _isolate_config_home(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "badvalue"])
    assert result.exit_code == 2, result.output
    assert "expected KEY=VALUE format" in result.output
    assert not (tmp_path / "ethscan.yaml").exists()


def test_config_cli_validate_non_mapping_section(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A non-mapping defaults/commands section is reported, not silently dropped."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text('defaults: "oops"\ncommands: {}\n')
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg), "--validate"]
    )
    assert result.exit_code == 1
    assert "'defaults' must be a mapping" in result.output
    assert "parse_error" in result.output


def test_config_cli_set_invalid_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A ``--set`` key outside defaults/commands is a usage error."""
    _isolate_config_home(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "other.x=1"])
    assert result.exit_code == 2, result.output
    assert "must be 'defaults' or 'commands'" in result.output


def test_config_cli_set_refuses_replacing_command_mapping_with_scalar(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--set commands.scan=1`` cannot silently drop the command's options."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
        "    profile: normal\n"
        "  subdomains:\n"
        "    timeout: 3\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "commands.scan=1"],
    )
    assert result.exit_code == 2, result.output
    assert "refusing to replace it with a non-mapping value" in result.output
    assert cfg_path.read_text() == original


def test_config_cli_set_empty_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A ``--set`` value with an empty key is a usage error."""
    _isolate_config_home(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "=value"])
    assert result.exit_code == 2, result.output
    assert "empty key" in result.output


def test_config_cli_set_and_init_mutually_exclusive(tmp_path: Path) -> None:
    """``--init`` and ``--set`` cannot be combined."""
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--init", str(init_path), "--set", "defaults.timeout=1"],
    )
    assert result.exit_code == 2, result.output
    assert "--init and --set cannot be used together" in result.output
    assert not init_path.is_file()


def test_config_cli_init_and_validate_mutually_exclusive(tmp_path: Path) -> None:
    """``--init`` and ``--validate`` cannot be combined."""
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--init", str(init_path), "--validate"],
    )
    assert result.exit_code == 2, result.output
    assert "--init and --validate cannot be used together" in result.output
    assert not init_path.is_file()


def test_config_cli_init_and_format_mutually_exclusive(tmp_path: Path) -> None:
    """``--init`` and ``--format`` cannot be combined."""
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--init", str(init_path), "--format", "json"],
    )
    assert result.exit_code == 2, result.output
    assert "--init and --format/--output-format cannot be used together" in result.output
    assert not init_path.is_file()


def test_config_cli_init_and_output_format_mutually_exclusive(tmp_path: Path) -> None:
    """``--init`` and ``--output-format`` cannot be combined."""
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--init", str(init_path), "--output-format", "csv"],
    )
    assert result.exit_code == 2, result.output
    assert "--init and --format/--output-format cannot be used together" in result.output
    assert not init_path.is_file()


def test_config_cli_init_and_config_mutually_exclusive(tmp_path: Path) -> None:
    """``--init`` and subcommand ``--config`` cannot be combined."""
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text("defaults:\n  timeout: 1\n")
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--init", str(init_path)],
    )
    assert result.exit_code == 2, result.output
    assert "--init and --config cannot be used together" in result.output
    assert not init_path.is_file()


def test_config_cli_init_and_parent_config_mutually_exclusive(tmp_path: Path) -> None:
    """``--init`` and inherited parent ``--config`` cannot be combined."""
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text("defaults:\n  timeout: 1\n")
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["--config", str(cfg_path), "config", "--init", str(init_path)],
    )
    assert result.exit_code == 2, result.output
    assert "--init and --config cannot be used together" in result.output
    assert not init_path.is_file()


def test_config_cli_init_ignores_config_file_fmt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``config --init`` ignores a config-file ``fmt``.

    ``--init`` writes a sample config and exits before producing any report,
    so a config-file ``fmt`` (click DEFAULT_MAP) is unrelated to ``--init``
    and must not block bootstrapping. Only an explicit commandline/environment
    ``--format``/``--output-format`` combined with ``--init`` is an error.
    """
    _isolate_config_home(monkeypatch, tmp_path)
    (tmp_path / "ethscan.yaml").write_text("defaults:\n  fmt: csv\n")
    init_path = tmp_path / "init.yaml"
    result = CliRunner().invoke(cli.cli, ["config", "--init", str(init_path)])
    assert result.exit_code == 0, result.output
    assert "Sample config written to" in result.output
    assert init_path.is_file()


def test_config_cli_set_refuses_unparseable_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` refuses to overwrite a config file it cannot parse.

    Overwriting would silently discard the file's (unparseable) contents, so the
    command must fail as a usage error and leave the file byte-for-byte intact.
    """
    _isolate_config_home(monkeypatch, tmp_path)
    bad = tmp_path / "ethscan.yaml"
    original = "defaults: [unclosed\n"
    bad.write_text(original)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "defaults.timeout=3"])
    assert result.exit_code == 2, result.output
    assert "could not be parsed" in result.output
    assert bad.read_text() == original


def test_config_cli_set_respects_config_path(tmp_path: Path) -> None:
    """``--set`` writes back to the file named by ``--config``."""
    cfg_path = tmp_path / "custom.yaml"
    cfg_path.write_text("defaults:\n  timeout: 1\n")
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=4"],
    )
    assert result.exit_code == 0, result.output
    assert load_config(str(cfg_path))["defaults"]["timeout"] == 4


def test_config_cli_set_output_reflects_new_value(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The JSON report printed after ``--set`` shows the new value, no error."""
    _isolate_config_home(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "defaults.timeout=7.5"])
    assert result.exit_code == 0, result.output
    assert '"timeout": 7.5' in result.output
    assert "parse_error" not in result.output


def test_config_cli_set_reports_write_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A failing write is reported as a usage error, not a traceback."""
    _isolate_config_home(monkeypatch, tmp_path)
    import ethscan.config as cfg

    def boom(config: dict[str, Any], path: object, raw_text: str | None = None) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(cfg, "save_config", boom)
    result = CliRunner().invoke(cli.cli, ["config", "--set", "defaults.timeout=3"])
    assert result.exit_code == 2, result.output
    assert "Failed to write config" in result.output
    assert not (tmp_path / "ethscan.yaml").exists()


def test_config_cli_set_missing_config_path_is_usage_error(tmp_path: Path) -> None:
    """A non-existent ``--config`` path stays a usage error even with ``--set``."""
    missing = tmp_path / "nope.yaml"
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(missing), "--set", "defaults.timeout=4"],
    )
    assert result.exit_code == 2, result.output
    assert "does not exist" in result.output
    assert not missing.exists()


def test_config_cli_set_with_out_writes_report(tmp_path: Path) -> None:
    """``--out`` redirects the post-``--set`` report to a file."""
    cfg_path = tmp_path / "custom.yaml"
    cfg_path.write_text("defaults:\n  timeout: 1\n")
    out_path = tmp_path / "report.json"
    result = CliRunner().invoke(
        cli.cli,
        [
            "config",
            "--config",
            str(cfg_path),
            "--set",
            "defaults.timeout=4",
            "--format",
            "json",
            "--out",
            str(out_path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert out_path.exists()
    import json

    payload = json.loads(out_path.read_text())
    assert payload["defaults"]["timeout"] == 4
    assert payload["config_file"] == str(cfg_path)


def test_config_cli_set_format_csv_reflects_new_value(tmp_path: Path) -> None:
    """CSV output after ``--set`` reflects the updated value."""
    cfg_path = tmp_path / "custom.yaml"
    cfg_path.write_text("defaults:\n  timeout: 1\n")
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9", "--format", "csv"],
    )
    assert result.exit_code == 0, result.output
    assert "9" in result.output


def test_config_cli_set_preserves_comment_and_unknown_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` keeps comments and unrecognized top-level keys (no silent loss)."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "# keep me\n"
        "defaults:\n"
        "  timeout: 5.0\n"
        "custom_key: hello\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "# keep me" in text
    assert "custom_key: hello" in text
    assert "timeout: 9.0" in text
    assert "ports: common" in text
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}
    # The unknown key survives in the file text (load_config only models the
    # defaults/commands schema).
    assert yaml.safe_load(cfg_path.read_text())["custom_key"] == "hello"


def test_config_cli_set_updates_quoted_defaults_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` updates a quoted top-level ``defaults`` key in place."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "# keep me\n"
        '"defaults":\n'
        "  timeout: 5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert '"defaults":' in text
    assert "# keep me" in text
    assert "timeout: 9.0" in text
    assert "ports: common" in text
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_updates_quoted_commands_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` updates a quoted top-level ``commands`` key in place."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "'commands':\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "commands.scan.ports=high"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "'commands':" in text
    assert "timeout: 5.0" in text
    assert 'ports: "high"' in text
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 5.0}
    assert loaded["commands"] == {"scan": {"ports": "high"}}


def test_config_cli_set_updates_block_scalar_value(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` updates a block-scalar value without corrupting the file."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  timeout: |\n"
        "    5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}
    # The rewritten file must remain valid YAML with the intended data (the
    # previous bug produced ``timeout: 9.0commands:`` and failed to parse).
    assert yaml.safe_load(cfg_path.read_text())["defaults"] == {"timeout": 9.0}


def test_config_cli_set_preserves_untouched_block_scalar(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An untouched block scalar is preserved in place when another key changes."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "  note: |\n"
        "    hello\n"
        "    world\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "note: |\n    hello\n    world" in text
    assert "timeout: 9.0" in text
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0, "note": "hello\nworld\n"}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_refuses_block_scalar_with_comment_intact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A commented block-scalar change refuses cleanly instead of corrupting."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  # keep this comment\n"
        "  timeout: |\n"
        "    5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 2, result.output
    # Original bytes preserved; no malformed rewrite was written.
    assert cfg_path.read_text() == raw


def test_config_cli_set_quoted_unknown_key_with_colon(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A quoted unknown key containing a colon does not swallow ``defaults``."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        '"a:b":\n'
        "  nested: 1\n"
        "defaults:\n"
        "  timeout: 5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert '"a:b":' in text
    assert "nested: 1" in text
    assert "timeout: 9.0" in text
    loaded = yaml.safe_load(cfg_path.read_text())
    assert loaded["a:b"] == {"nested": 1}
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_preserves_leading_blank_and_document_marker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Leading blanks and a ``---`` document marker survive an in-place update."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "\n\n"
        "---\n"
        "# leading comment\n"
        "defaults:\n"
        "  timeout: 5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert text.startswith("\n\n---\n# leading comment\n")
    assert "timeout: 9.0" in text
    assert load_config(str(cfg_path))["defaults"] == {"timeout": 9.0}


def test_config_cli_set_preserves_comment_inside_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` replaces scalars in place and keeps comments inside the section."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  # timeout in seconds\n"
        "  timeout: 5.0\n"
        "  # retry count\n"
        "  retries: 3\n"
        "  # ports to scan\n"
        "  ports: [80, 443]\n"
        "commands:\n"
        "  # scan command comment\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "# timeout in seconds" in text
    assert "# retry count" in text
    assert "# ports to scan" in text
    assert "# scan command comment" in text
    assert "timeout: 9.0" in text
    assert "retries: 3" in text
    assert "ports: [80, 443]" in text
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0, "retries": 3, "ports": [80, 443]}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_replaces_bool_and_null_scalars(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` replaces bool and null scalars in place."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  flag: yes\n"
        "  nothing: x\n"
        "  enabled: no\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli,
        [
            "config",
            "--config",
            str(cfg_path),
            "--set",
            "defaults.flag=false",
            "--set",
            "defaults.nothing=null",
            "--set",
            "defaults.enabled=true",
        ],
    )
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"flag": False, "nothing": None, "enabled": True}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_rebuilds_uncommented_section_on_structural_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A structural change re-serializes an uncommented section safely."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  workers: 10\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli,
        [
            "config",
            "--config",
            str(cfg_path),
            "--set",
            "defaults.timeout=9.0",
            "--set",
            "defaults.newkey=x",
        ],
    )
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"workers": 10, "timeout": 9.0, "newkey": "x"}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_refuses_structural_change_with_comment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A structural change in a commented section is refused with a backup."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = (
        "defaults:\n"
        "  # comment about workers\n"
        "  workers: 10\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.newkey=x"]
    )
    assert result.exit_code == 2, result.output
    assert "cannot modify" in result.output
    assert "comments" in result.output
    assert cfg_path.read_text() == raw
    backups = list(tmp_path.glob("ethscan.yaml.ethscan.bak*"))
    assert backups, backups
    assert backups[0].read_text() == raw


def test_config_cli_set_appends_missing_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` appends a missing managed section and keeps surrounding comments."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = "# top comment\ncommands:\n  scan:\n    ports: common\n# bottom comment\n"
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "# top comment" in text
    assert "# bottom comment" in text
    assert "defaults:\n  timeout: 9.0" in text
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0}
    assert loaded["commands"] == {"scan": {"ports": "common"}}


def test_config_cli_set_replaces_flow_style_scalar_in_place(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` replaces a scalar inside a flow-style section without re-serializing it."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = "defaults: {timeout: 5.0, retries: 3}\ncommands:\n  scan:\n    ports: common\n"
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert text.startswith("defaults: {timeout: 9.0, retries: 3}\n")
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"] == {"timeout": 9.0, "retries": 3}


def test_config_cli_set_star_in_comment_is_not_an_alias(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A ``*`` in a comment is not treated as a YAML alias."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = "# use * for wildcards\ndefaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "# use * for wildcards" in text
    assert "timeout: 9.0" in text


def test_config_cli_set_refuses_ambiguous_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``--set`` refuses to rewrite a file it cannot preserve safely (no silent loss).

    YAML anchors/aliases are ambiguous for an in-place rewrite, so the command
    fails as a usage error, leaves the file intact, and backs it up.
    """
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    raw = "defaults: &a\n  timeout: 5.0\ncustom_key: *a\n"
    cfg_path.write_text(raw)
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 2, result.output
    assert "cannot modify" in result.output
    assert "anchors or aliases" in result.output
    # The original file is left byte-for-byte intact.
    assert cfg_path.read_text() == raw
    # A backup was created.
    backups = list(tmp_path.glob("ethscan.yaml.ethscan.bak*"))
    assert backups, backups
    assert backups[0].read_text() == raw


def test_config_cli_set_backup_counter_branch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A pre-existing backup file exercises the backup-counter branch."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults: &a\n  timeout: 5.0\ncustom_key: *a\n"
    )
    # Pre-create the first backup so the counter branch is taken.
    (tmp_path / "ethscan.yaml.ethscan.bak").write_text("placeholder\n")
    result = CliRunner().invoke(
        cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
    )
    assert result.exit_code == 2, result.output
    assert "cannot modify" in result.output
    assert cfg_path.read_text() == "defaults: &a\n  timeout: 5.0\ncustom_key: *a\n"
    # The numbered backup was written instead of overwriting the placeholder.
    numbered = tmp_path / "ethscan.yaml.ethscan.bak.1"
    assert numbered.read_text() == "defaults: &a\n  timeout: 5.0\ncustom_key: *a\n"


def test_config_cli_set_backup_write_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """If the backup file cannot be written, ``--set`` still refuses without
    losing data, exercising the backup-write OSError branch."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text("defaults: &a\n  timeout: 5.0\ncustom_key: *a\n")
    # Directory is read-only: reading the config works, creating the backup
    # does not. Non-root user, so permission is genuinely enforced.
    tmp_path.chmod(0o555)
    try:
        result = CliRunner().invoke(
            cli.cli, ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"]
        )
    finally:
        tmp_path.chmod(0o755)
    assert result.exit_code == 2, result.output
    assert "cannot modify" in result.output
    # The original file is left byte-for-byte intact.
    assert cfg_path.read_text() == "defaults: &a\n  timeout: 5.0\ncustom_key: *a\n"


def test_load_config_returns_isolated_copy() -> None:
    """Mutating one ``load_config`` result must not leak into another or ``DEFAULT_CONFIG``.

    ``load_config`` previously returned ``dict(DEFAULT_CONFIG)`` (a shallow
    copy), so ``_set_nested`` mutations on ``config["defaults"]`` permanently
    polluted the module-global ``DEFAULT_CONFIG`` and bled into unrelated
    commands (e.g. profile timeout/worker defaults and ``config`` output).
    """
    first = load_config()
    second = load_config()
    assert first is not second
    assert first["defaults"] is not second["defaults"]
    assert first["defaults"] is not DEFAULT_CONFIG["defaults"]

    _set_nested(first, "defaults.timeout", _parse_set_value("3"))
    assert first["defaults"]["timeout"] == 3
    assert second["defaults"] == {}
    assert DEFAULT_CONFIG == {"defaults": {}, "commands": {}}
    assert load_config()["defaults"] == {}


def test_format_config_report_json_non_dict() -> None:
    assert "defaults" in json.loads(format_config_report_json(None))  # type: ignore[arg-type]


def test_format_config_report_json_with_warnings() -> None:
    out = format_config_report_json({"defaults": {}, "commands": {}}, warnings=["w"])
    assert "warnings" in json.loads(out)


def test_format_config_report_markdown_non_dict() -> None:
    assert "No config file" in format_config_report_markdown(None)  # type: ignore[arg-type]


def test_format_config_report_markdown_parse_error() -> None:
    cfg = {"defaults": {}, "commands": {}, "_parse_error": "boom"}
    assert "Parse Error" in format_config_report_markdown(cfg)


def test_format_config_report_markdown_warnings() -> None:
    cfg: dict[str, Any] = {"defaults": {}, "commands": {}}
    assert "Warnings" in format_config_report_markdown(cfg, warnings=["w"])


def test_format_config_report_markdown_defaults_not_dict() -> None:
    cfg = {"defaults": "x", "commands": {}}
    assert "No global defaults" in format_config_report_markdown(cfg)


def test_format_config_report_markdown_commands_not_dict() -> None:
    cfg = {"defaults": {}, "commands": "x"}
    assert "No per-command overrides" in format_config_report_markdown(cfg)


def test_format_config_report_markdown_command_opts_not_dict() -> None:
    cfg = {"defaults": {}, "commands": {"scan": "x"}}
    assert "No overrides" in format_config_report_markdown(cfg)


def test_format_config_report_csv_non_dict() -> None:
    assert format_config_report_csv(None) == "section,option,value"  # type: ignore[arg-type]


def test_format_config_report_csv_parse_error() -> None:
    cfg = {"defaults": {}, "commands": {}, "_parse_error": "boom"}
    assert "parse_error" in format_config_report_csv(cfg)


def test_format_config_report_csv_defaults_not_dict() -> None:
    cfg = {"defaults": "x", "commands": {}}
    assert "section,option,value" in format_config_report_csv(cfg)


def test_format_config_report_csv_commands_not_dict() -> None:
    cfg = {"defaults": {}, "commands": "x"}
    assert "section,option,value" in format_config_report_csv(cfg)


def test_format_config_report_csv_command_opts_not_dict() -> None:
    """Non-dict command options are skipped in CSV output."""
    config = {
        "defaults": {},
        "commands": {"scan": "not-a-dict", "subdomains": {"workers": 100}},
    }
    output = format_config_report_csv(config)
    lines = output.splitlines()
    assert lines[0] == "section,option,value"
    assert "commands.subdomains,workers,100" in lines
    assert not any(line.startswith("commands.scan,") for line in lines)


def test_validate_config_command_not_in_known_options() -> None:
    """A command in config that is not in known_options is skipped for option validation."""
    warnings = validate_config(
        {"defaults": {}, "commands": {"unknowncmd": {"someopt": "value"}}},
        known_commands=["scan"],
        known_options={"scan": {"ports"}},
    )
    # No warning about "someopt" because unknowncmd is not in known_options
    assert not any("someopt" in w for w in warnings)
    # But unknowncmd itself is flagged as an unknown command
    assert any("unknowncmd" in w for w in warnings)


# ---------------------------------------------------------------------------
# ``config --set`` preservation edge cases
# ---------------------------------------------------------------------------


def test_config_cli_set_supports_multiline_flow_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A multi-line flow-style defaults section is updated in place."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults: {\n"
        "  timeout: 5.0,\n"
        "}\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "timeout: 9.0" in text
    assert "ports: common" in text
    assert text.startswith("defaults: {")


def test_config_cli_set_supports_space_before_colon_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``defaults :`` (valid YAML) is recognized and updated."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults : \n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    )
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "defaults :" in text
    assert "timeout: 9.0" in text


def test_config_cli_set_refuses_duplicate_top_level_keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Duplicate top-level keys are refused instead of rewritten twice."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n  timeout: 5.0\ndefaults:\n  workers: 7\n"
        "commands:\n  scan:\n    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 2, result.output
    assert "duplicate top-level key" in result.output
    assert cfg_path.read_text() == original
    backup = tmp_path / "ethscan.yaml.ethscan.bak"
    assert backup.read_text() == original


def test_config_cli_set_refuses_duplicate_keys_in_managed_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Adding a key to a managed section with duplicate keys refuses instead of dropping them."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "  workers: 2\n"
        "  workers: 7\n"
        "  workers: 9\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.newkey=9"],
    )
    assert result.exit_code == 2, result.output
    assert "duplicate key" in result.output
    assert cfg_path.read_text() == original
    backups = list(tmp_path.glob("ethscan.yaml.ethscan.bak*"))
    assert backups
    assert backups[0].read_text() == original


def test_config_cli_set_refuses_duplicate_keys_in_sequence_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A sequence section with a nested duplicate refuses a structural rewrite."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  - a: 1\n"
        "    a: 2\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.newkey=9"],
    )
    assert result.exit_code == 2, result.output
    assert "duplicate key" in result.output
    assert cfg_path.read_text() == original
    backups = list(tmp_path.glob("ethscan.yaml.ethscan.bak*"))
    assert backups
    assert backups[0].read_text() == original


def test_config_cli_set_preserves_non_string_keys_in_managed_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Non-string keys inside a managed section survive a structural rewrite."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  1: a\n"
        "  timeout: 5\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.newkey=9"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    parsed = yaml.safe_load(text)
    assert parsed["defaults"][1] == "a"
    assert parsed["defaults"]["newkey"] == 9
    assert "1: a" in text


def test_config_cli_set_refuses_duplicate_keys_nested_in_managed_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Duplicates nested in a managed section are refused on a structural rewrite."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
        "    ports: http\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "commands.scan.newkey=9"],
    )
    assert result.exit_code == 2, result.output
    assert "duplicate key" in result.output
    assert cfg_path.read_text() == original
    backup = tmp_path / "ethscan.yaml.ethscan.bak"
    assert backup.read_text() == original


def test_config_cli_set_refuses_replacing_duplicate_key_in_managed_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Replacing a duplicated key refuses and leaves the file intact."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "  workers: 2\n"
        "  workers: 7\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.workers=9"],
    )
    assert result.exit_code == 2, result.output
    assert cfg_path.read_text() == original
    backup = tmp_path / "ethscan.yaml.ethscan.bak"
    assert backup.read_text() == original


def test_config_cli_set_preserves_duplicate_keys_in_untouched_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Duplicate keys in a section being left alone survive an edit elsewhere."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "  workers: 2\n"
        "  workers: 7\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
        "    ports: http\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "timeout: 9" in text
    assert "workers: 2" in text
    assert "workers: 7" in text
    assert "ports: common" in text
    assert "ports: http" in text


def test_config_cli_set_scalar_edit_preserves_duplicates_in_same_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A scalar edit to a unique key preserves duplicate keys in the same section."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\n"
        "  timeout: 5.0\n"
        "  workers: 2\n"
        "  workers: 7\n"
        "commands:\n"
        "  scan:\n"
        "    ports: common\n"
    )
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "timeout: 9" in text
    assert "workers: 2" in text
    assert "workers: 7" in text
    parsed = yaml.safe_load(text)
    assert parsed["defaults"]["timeout"] == 9
    assert parsed["defaults"]["workers"] == 7


def test_config_cli_set_preserves_crlf_line_endings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A CRLF config keeps its CRLF line endings after an in-place update."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\r\n  timeout: 5.0\r\n  # keep\r\n"
        "commands:\r\n  scan:\r\n    ports: common\r\n"
    )
    cfg_path.write_bytes(original.encode())
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 0, result.output
    data = cfg_path.read_bytes()
    assert b"timeout: 9.0\r\n" in data
    assert b"# keep\r\n" in data
    assert b"\n" not in data.replace(b"\r\n", b"")


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
@pytest.mark.parametrize("mode", [0o640, 0o664, 0o444])
def test_config_cli_set_preserves_file_mode(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: int) -> None:
    """config --set updates a file without changing its permission bits."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    )
    cfg_path.chmod(mode)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 0, result.output
    assert stat.S_IMODE(cfg_path.stat().st_mode) == mode
    assert "timeout: 9.0" in cfg_path.read_text()


def test_config_cli_set_preserves_non_string_top_level_keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A non-string top-level key is preserved and not mistaken for a duplicate."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "1: a\ndefaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    )
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 0, result.output
    text = cfg_path.read_text()
    assert "1: a" in text
    assert "timeout: 9.0" in text


def test_duplicate_root_keys_non_mapping_returns_empty() -> None:
    assert _duplicate_root_keys([]) == []


def test_flow_section_end_single_line_and_multiline() -> None:
    assert _flow_section_end(["defaults: {timeout: 5}\n", "commands: {}\n"], 0) == 1
    assert (
        _flow_section_end(
            ["defaults: {\n", "  timeout: 5,\n", "}\n", "commands: {}\n"], 0
        )
        == 3
    )


def test_flow_section_end_non_mapping_returns_none() -> None:
    assert _flow_section_end(["- a\n", "- b\n"], 0) is None


def test_flow_section_end_non_flow_returns_none() -> None:
    assert _flow_section_end(["defaults: 5\n", "commands: {}\n"], 0) is None


def test_flow_section_end_multiple_root_entries_returns_none() -> None:
    assert _flow_section_end(["{a: 1, b: 2}\n"], 0) is None


def test_flow_section_end_unclosed_returns_none() -> None:
    assert _flow_section_end(["defaults: {\n", "  timeout: 5\n"], 0) is None


def test_section_end_falls_back_for_unresolved_flow_header() -> None:
    # A flow header that never closes cannot be resolved; the section is
    # treated as ending on the header line so the rewrite is refused rather
    # than silently mis-sliced.
    assert _section_end(["defaults: {\n", "commands: {}\n"], 0) == 1


def test_split_top_level_key_handles_plain_and_quoted_keys() -> None:
    assert _split_top_level_key("defaults: 1\n") == ("defaults", 8)
    assert _split_top_level_key("defaults :\n") == ("defaults", 9)
    assert _split_top_level_key('"defaults":\n') == ("defaults", 10)
    assert _split_top_level_key("'commands':\n") == ("commands", 10)
    # A colon inside a quoted key is not the separator.
    assert _split_top_level_key('"a:b": 1\n') == ("a:b", 5)


def test_split_top_level_key_handles_escaped_quotes() -> None:
    # Exercises the escape/uncross branches inside a double-quoted key.
    assert _split_top_level_key('"a\\"b": 1\n') == ('a"b', 6)


def test_split_top_level_key_rejects_non_separator_colon_and_blank() -> None:
    # A colon not followed by whitespace/EOL is not a block key separator, and
    # blank/whitespace/comment lines are not keys.
    assert _split_top_level_key("http://x\n") is None
    assert _split_top_level_key("\n") is None
    assert _split_top_level_key("\r\n") is None
    assert _split_top_level_key("  indented: 1\n") is None
    assert _split_top_level_key("# comment\n") is None


def test_split_top_level_key_defensive_invalid_escape() -> None:
    # A quoted key token PyYAML rejects yields the raw token body instead of
    # raising, so the caller can refuse the rewrite safely.
    assert _split_top_level_key('"\\q": 1\n') == ("\\q", 4)


def test_section_end_fallback_for_non_key_header() -> None:
    # An unresolvable header falls back to a single line rather than slicing.
    assert _section_end(["not a key\n", "x: 1\n"], 0) == 1


def test_duplicate_root_keys_skips_non_string_and_dedupes() -> None:
    root = yaml.compose(
        "? [a, b]\n: value\n"
        "defaults:\n  timeout: 1\n"
        "defaults:\n  workers: 2\n"
    )
    assert _duplicate_root_keys(root) == ["defaults"]


def test_duplicate_keys_in_node_skips_non_string_keys() -> None:
    root = yaml.compose(
        "defaults:\n"
        "  ? [a, b]\n"
        "  : value\n"
        "  workers: 2\n"
        "  workers: 7\n"
    )
    assert root is not None
    assert _duplicate_keys_in_node(root.value[0][1]) == ["workers"]


def test_config_cli_set_changes_string_value(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Changing an existing string scalar rewrites it in place."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    )
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "commands.scan.ports=http"],
    )
    assert result.exit_code == 0, result.output
    assert load_config(str(cfg_path))["commands"]["scan"]["ports"] == "http"


def test_config_cli_set_adds_nested_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Adding a key under an existing section is a structural, safe rewrite."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text(
        "defaults:\n  timeout: 5.0\ncommands:\n  scan:\n    ports: common\n"
    )
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "commands.scan.new_key=value"],
    )
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["commands"]["scan"]["new_key"] == "value"
    assert loaded["commands"]["scan"]["ports"] == "common"


def test_save_config_preserves_list_with_structural_element_change(tmp_path: Path) -> None:
    """A list element changing type is rewritten, not silently dropped."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults:\n  ports: [80, 900]\ncommands: {}\n"
    path.write_text(raw)
    new_config = {
        "defaults": {"ports": [80, {"a": 1}]},
        "commands": {},
    }
    save_config(new_config, path, raw_text=raw)
    assert load_config(str(path))["defaults"]["ports"] == [80, {"a": 1}]


def test_save_config_rewrites_list_length_change(tmp_path: Path) -> None:
    """A list changing length is rewritten structurally."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults:\n  ports: [80, 900]\ncommands: {}\n"
    path.write_text(raw)
    new_config = {"defaults": {"ports": [80, 900, 1000]}, "commands": {}}
    save_config(new_config, path, raw_text=raw)
    assert load_config(str(path))["defaults"]["ports"] == [80, 900, 1000]


def test_save_config_empty_root_refused(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    with pytest.raises(ConfigRewriteRefused):
        save_config({"defaults": {"timeout": 1.0}, "commands": {}}, path, raw_text="")
    assert not path.exists()


def test_save_config_unparseable_raw_refused(tmp_path: Path) -> None:
    path = tmp_path / "ethscan.yaml"
    raw = "defaults: [unclosed\n"
    path.write_text(raw)
    with pytest.raises(ConfigRewriteRefused):
        save_config({"defaults": {"timeout": 1.0}, "commands": {}}, path, raw_text=raw)
    assert path.read_text() == raw


def test_save_config_unknown_tag_raw_refused(tmp_path: Path) -> None:
    # Composes but cannot be constructed by safe_load (unknown tag), which
    # must be refused rather than silently dropped.
    path = tmp_path / "ethscan.yaml"
    raw = "defaults: !not-a-tag 5\ncommands: {}\n"
    path.write_text(raw)
    with pytest.raises(ConfigRewriteRefused):
        save_config({"defaults": {"timeout": 1.0}, "commands": {}}, path, raw_text=raw)
    assert path.read_text() == raw


def test_save_config_refuses_non_dict_section_with_comments(tmp_path: Path) -> None:
    """A structural rewrite over a non-mapping section with comments refuses."""
    path = tmp_path / "ethscan.yaml"
    original = "defaults: # keep\n  - a\ncommands:\n  scan:\n    ports: common\n"
    path.write_text(original)
    with pytest.raises(ConfigRewriteRefused):
        save_config(
            {
                "defaults": {"timeout": 9.0},
                "commands": {"scan": {"ports": "common"}},
            },
            path,
            raw_text=original,
        )
    assert path.read_text() == original


def test_config_cli_set_refuses_non_dict_section_with_comment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A non-mapping managed section with comments is reported, not truncated."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    original = "defaults: # keep\n  - a\ncommands:\n  scan:\n    ports: common\n"
    cfg_path.write_text(original)
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "defaults.timeout=9.0"],
    )
    assert result.exit_code == 2, result.output
    assert "must be a mapping" in result.output
    assert cfg_path.read_text() == original


def test_config_cli_set_appends_missing_section_without_trailing_newline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Appending a missing section still terminates the file with a newline."""
    _isolate_config_home(monkeypatch, tmp_path)
    cfg_path = tmp_path / "ethscan.yaml"
    cfg_path.write_text("defaults:\n  timeout: 5.0")  # no trailing newline
    result = CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(cfg_path), "--set", "commands.scan.ports=common"],
    )
    assert result.exit_code == 0, result.output
    loaded = load_config(str(cfg_path))
    assert loaded["defaults"]["timeout"] == 5.0
    assert loaded["commands"]["scan"]["ports"] == "common"
def test_save_config_preserves_bom(tmp_path: Path) -> None:
    """A leading UTF-8 BOM is preserved and the rewrite still applies."""
    path = tmp_path / "ethscan.yaml"
    raw = "\ufeffdefaults:\n  timeout: 5\ncustom: hi\n"
    path.write_text(raw, encoding="utf-8")
    save_config(
        {"defaults": {"timeout": 9.0}, "commands": {}},
        str(path),
        raw_text=raw,
    )
    text = path.read_text(encoding="utf-8")
    assert text.startswith("\ufeff")
    assert "timeout: 9.0" in text
    assert "custom: hi" in text
    loaded = load_config(str(path))
    assert loaded["defaults"] == {"timeout": 9.0}


def test_save_config_applies_type_changed_scalar(tmp_path: Path) -> None:
    """Changing only the value type (int -> float) is not silently dropped."""
    path = tmp_path / "ethscan.yaml"
    raw = "defaults:\n  timeout: 5\ncustom: hi\n"
    path.write_text(raw)
    save_config(
        {"defaults": {"timeout": 5.0}, "commands": {}},
        str(path),
        raw_text=raw,
    )
    text = path.read_text()
    assert "timeout: 5.0" in text
    loaded = load_config(str(path))
    assert loaded["defaults"] == {"timeout": 5.0}
