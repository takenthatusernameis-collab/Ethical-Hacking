"""Configuration file support for ethscan.

Loads an optional ``ethscan.yaml`` configuration file that persists default
options across commands. The file may live in the current working directory
(``ethscan.yaml``), in the user's home directory (``~/.ethscan.yaml``),
or in the XDG Base Directory (``$XDG_CONFIG_HOME/ethscan/`` or
``~/.config/ethscan/``).

The YAML schema is::

    # Global defaults applied to every command
    defaults:
      timeout: 5.0
      workers: 50
      format: json

    # Per-command overrides (keys are Click option dest names)
    commands:
      scan:
        ports: common
        profile: normal
        timeout: 1.0
        workers: 100
      subdomains:
        timeout: 3.0
        resolver: 8.8.8.8

Only options explicitly listed in the config take effect; CLI arguments always
take precedence over config values. The config is purely optional and the
toolkit works unchanged when no config file is present.
"""
from __future__ import annotations

import io
import json
import copy
import os
import re
from pathlib import Path
from typing import Any, cast

from ethscan.fileio import read_text, write_text, csv_writer, _sanitize_nonfinite

try:
    import yaml
except ImportError:  # pragma: no cover - pyyaml is a declared dependency
    yaml = cast(Any, None)

# Candidate locations searched in order. The first existing file wins.
# Evaluated lazily (see ``_candidate_paths``) so that ``Path.home()`` reflects
# the current environment (useful for tests that monkeypatch the home dir).
CONFIG_CANDIDATES: list[str] = [
    "ethscan.yaml",
    "ethscan.yml",
    ".ethscan.yaml",
    ".ethscan.yml",
]

XDG_CONFIG_CANDIDATES: list[str] = [
    "ethscan/ethscan.yaml",
    "ethscan/ethscan.yml",
    "ethscan.yaml",
    "ethscan.yml",
]

# Default config used when no file is found.
DEFAULT_CONFIG: dict[str, Any] = {
    "defaults": {},
    "commands": {},
}

# Upper bound on the expanded node count of the retained config sections.
# YAML aliases are shared references, so a crafted file can nest them as
# ``&a [*b, *b]`` level over level: a few dozen lines then expand to more
# nodes (and more rendered output) than any real config, and every walk or
# formatter over the expanded form hangs or floods. The bound is generous
# for real configs (option values are scalars), and the walk that enforces
# it stops as soon as it is exceeded, so a bomb costs one bounded pass.
MAX_CONFIG_EXPANDED_NODES = 100_000


def _candidate_paths(explicit: str | None = None) -> list[Path]:
    """Return the list of config file paths to search.

    When ``explicit`` is provided it is prepended to the standard candidates.
    The first two candidates are relative to the current working directory;
    the next two are relative to the user's home directory (``Path.home()``);
    XDG Base Directory locations are also searched if ``XDG_CONFIG_HOME`` is
    set or ``~/.config`` exists.
    """
    paths: list[Path] = []
    if explicit:
        paths.append(Path(explicit))
    home = Path.home()
    for candidate in CONFIG_CANDIDATES:
        if candidate.startswith("."):
            paths.append(home / candidate)
        else:
            paths.append(Path(candidate))

    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home:
        xdg_base = Path(xdg_config_home)
    else:
        xdg_base = home / ".config"
    for candidate in XDG_CONFIG_CANDIDATES:
        paths.append(xdg_base / candidate)
    return paths


def find_config_file(explicit: str | None = None) -> Path | None:
    """Locate the first existing config file.

    Args:
        explicit: Optional explicit path to check first.

    Returns:
        Path to the config file, or None when none exists.
    """
    for candidate in _candidate_paths(explicit):
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _has_circular_reference(value: object) -> bool:
    """Return True when ``value`` has no finite, affordable rendering.

    Two shapes qualify. A container that holds itself (``defaults: &a``
    with ``timeout: *a`` inside it) recurses forever in the JSON report
    formatter. And a DAG of shared YAML aliases nested level over level
    (``&a [*b, *b]``) expands exponentially: the walk below visits each
    occurrence, so its visit count is the expanded size, and exceeding
    ``MAX_CONFIG_EXPANDED_NODES`` rejects the structure after one bounded
    pass instead of hanging on every command invocation (``load_config``
    runs for all of them).

    The walk is iterative (a parseable structure may still nest a few
    hundred levels) and tracks only the containers on the current path, so
    a shared alias reused in sibling positions -- a DAG, not a cycle --
    is not mistaken for one, as long as its expanded form stays within
    the bound.
    """
    ancestors: set[int] = set()
    visits = 0
    stack: list[tuple[object, bool]] = [(value, False)]
    while stack:
        node, exiting = stack.pop()
        if exiting:
            ancestors.discard(id(node))
            continue
        visits += 1
        if visits > MAX_CONFIG_EXPANDED_NODES:
            return True
        if isinstance(node, dict):
            children: list[object] = []
            for key, item in node.items():
                children.append(key)
                children.append(item)
        elif isinstance(node, list):
            children = list(node)
        else:
            continue
        if id(node) in ancestors:
            return True
        ancestors.add(id(node))
        stack.append((node, True))
        stack.extend((child, False) for child in children)
    return False


def load_config(explicit: str | None = None) -> dict[str, Any]:
    """Load and validate the ethscan configuration.

    Args:
        explicit: Optional explicit path to a config file.

    Returns:
        A dict with ``defaults`` and ``commands`` keys. Missing keys are
        filled in with empty dicts so callers can safely index into them.
        A ``_parse_error`` key is set to a human-readable message when the
        file exists but could not be parsed (including when a present
        ``defaults``/``commands`` section is not a mapping); it is absent
        otherwise.
    """
    path = find_config_file(explicit)
    if path is None:
        # Return a deep copy so callers that mutate the result (e.g. ``--set``
        # via ``_set_nested``) cannot leak changes into the module-global
        # ``DEFAULT_CONFIG`` across invocations within the same process.
        return copy.deepcopy(DEFAULT_CONFIG)

    if yaml is None:
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Failed to parse {path}: PyYAML is required to load configuration files",
        }

    try:
        text = read_text(path)
    except OSError as exc:
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Failed to read {path}: {exc}",
        }

    # Compose the document so duplicate mapping keys survive (yaml.safe_load
    # silently keeps the last value, which is silent data loss).
    # save_config already refuses to rewrite such files (_preserve_sections);
    # load_config rejects them the same way via _parse_error. Check every
    # mapping level, not just the root, so a duplicate under ``defaults``
    # or ``commands`` is caught too.
    #
    # A self-referential alias (``defaults: &a`` with ``timeout: *a`` inside
    # it) cannot be composed: compose recurses on the alias and raises
    # RecursionError where safe_load builds a cyclic dict. Those cyclic
    # files are rejected below by _has_circular_reference, so when compose
    # fails on recursion we simply skip the duplicate check and let
    # safe_load + _has_circular_reference handle it (preserving the
    # existing "circular reference" error message).
    root = None
    try:
        root = yaml.compose(text)
    except RecursionError:
        root = None
    except (yaml.YAMLError, ValueError) as exc:
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Failed to parse {path}: {exc}",
        }
    duplicate_error: str | None = None
    if root is not None:
        duplicates = _duplicate_keys_in_node(root)
        if duplicates:
            duplicate_error = (
                "Failed to parse "
                + str(path)
                + ": config contains duplicate key(s) "
                + ", ".join(repr(key) for key in duplicates)
            )
    try:
        data = yaml.safe_load(text)
    # A file whose YAML nests deeper than the parser can read raises a
    # ``RecursionError``, which is not a ``yaml.YAMLError``: it is a file
    # that cannot be parsed, and it is reported like a file with broken YAML.
    except (yaml.YAMLError, RecursionError, ValueError) as exc:
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Failed to parse {path}: {exc}",
        }

    if not isinstance(data, dict):
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Config root must be a mapping in {path}",
        }

    defaults = data.get("defaults")
    commands = data.get("commands")

    # A present section that is not a mapping would otherwise be silently
    # coerced to {} and its value dropped. Surface it as a parse error so
    # ``config --validate`` reports it instead of silently losing the value.
    section_errors: list[str] = []
    if defaults is not None and not isinstance(defaults, dict):
        section_errors.append("'defaults' must be a mapping")
        defaults = {}
    if commands is not None and not isinstance(commands, dict):
        section_errors.append("'commands' must be a mapping")
        commands = {}
    if section_errors:
        message = (
            "Failed to parse "
            + str(path)
            + ": config "
            + " and ".join(section_errors)
        )
        if duplicate_error is not None:
            message = duplicate_error + "; " + message
        return {
            "defaults": defaults,
            "commands": commands,
            "_path": str(path),
            "_parse_error": message,
        }

    defaults = defaults or {}
    commands = commands or {}

    # A self-referential structure from YAML anchors/aliases has no finite
    # rendering (the JSON formatter recurses into it until RecursionError),
    # and nested shared aliases expand exponentially (rendering or walking
    # them hangs), so both are reported like a file that cannot be parsed.
    # Only the retained sections are checked: a cycle under a dropped
    # top-level key renders nothing and is harmless.
    if _has_circular_reference(defaults) or _has_circular_reference(commands):
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": (
                f"Failed to parse {path}: config contains a circular reference"
                " or aliases that expand excessively"
            ),
        }

    result: dict[str, Any] = {
        "defaults": defaults,
        "commands": commands,
        "_path": str(path),
    }
    # Report duplicate keys as a parse error (the user's earlier entry is not
    # silently lost) while still returning the loaded data so callers such as
    # ``--set`` can hand the file to ``save_config``, which refuses or
    # preserves duplicates as appropriate. A circular-reference error takes
    # precedence (it returns above).
    if duplicate_error is not None:
        result["_parse_error"] = duplicate_error
    return result


def _merge(defaults: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Merge command-level defaults with global defaults.

    Command-level values take precedence over global defaults.
    """
    merged: dict[str, Any] = {}
    merged.update(defaults)
    merged.update(overrides)
    return merged


# Click option dest names that the documented ``format`` config key maps to.
# The user-facing ``--output-format`` option uses the ``output_fmt`` dest, while
# the deprecated ``--format`` alias uses ``fmt``. Config values are applied via
# Click's ``default_map``, which is keyed by dest, so the documented ``format``
# key must be remapped to a dest that actually controls output. We map it to
# ``fmt`` (the deprecated ``--format`` alias dest) rather than ``output_fmt``
# because the runtime precedence rule is
# ``chosen = output_fmt if output_fmt is not None else fmt``. Mapping to
# ``output_fmt`` instead would make config values sticky and ignore the
# deprecated ``--format`` CLI flag, breaking the documented override contract.
_FORMAT_DEST = "fmt"


def _normalize_format_key(options: dict[str, Any]) -> dict[str, Any]:
    """Remap the documented ``format`` key to the working ``fmt`` Click dest.

    Click's ``default_map`` is keyed by option *dest* names. The documented
    config schema (see ``dump_default_config`` and the README) uses ``format``,
    but every command's working format dest is ``fmt`` (the deprecated
    ``--format`` alias). Without this remap a user's ``format: markdown``
    setting is silently ignored and output stays JSON. ``fmt`` is used rather
    than ``output_fmt`` so that CLI ``--format``/``--output-format`` flags still
    override the config value.
    """
    if not isinstance(options, dict):
        return options
    if "format" not in options:
        return options
    normalized = dict(options)
    value = normalized.pop("format")
    # Do not clobber an explicit output_fmt already present in the config.
    normalized.setdefault(_FORMAT_DEST, value)
    return normalized


def build_default_map(
    config: dict[str, Any],
    command: str,
) -> dict[str, Any]:
    """Build the Click ``default_map`` for a single command.

    Args:
        config: Parsed configuration dict (as returned by ``load_config``).
        command: Command name (e.g. ``"scan"``).

    Returns:
        A dict mapping option dest names to config values. Empty when the
        command has no configured defaults. The documented ``format`` key is
        remapped to the working ``fmt`` dest so it actually takes effect.
    """
    defaults = _normalize_format_key(config.get("defaults") or {})
    commands = config.get("commands") or {}
    overrides = _normalize_format_key(commands.get(command) or {})
    if not isinstance(overrides, dict):
        overrides = {}
    return _merge(defaults, overrides)


def config_path_string(config: dict[str, Any]) -> str | None:
    """Return the path of the loaded config file, or None."""
    path = config.get("_path")
    if isinstance(path, str):
        return path
    return None


def validate_config(
    config: dict[str, Any],
    known_commands: list[str] | None = None,
    known_options: dict[str, set[str]] | None = None,
) -> list[str]:
    """Validate a config dict and return a list of human-readable warnings.

    An empty list means the config is structurally valid. Warnings are
    non-fatal and do not prevent the toolkit from running.

    When ``known_options`` is given, it maps a command name to the set of
    option dest names that command accepts, and each configured option that
    is not accepted by its command is reported as a warning. A typo in a
    config option name would otherwise be silently ignored.

    Global ``defaults`` are validated against the union of every command's
    accepted options, because they are merged into each command's default map.
    A typo in ``defaults`` (e.g. ``timeot`` instead of ``timeout``) is merged
    into every command's default map and silently ignored by Click, exactly
    like a typo under a single command, so it is reported here too.
    """
    warnings: list[str] = []
    parse_error = config.get("_parse_error")
    if isinstance(parse_error, str):
        warnings.append(parse_error)
        return warnings

    defaults = config.get("defaults")
    commands = config.get("commands")

    if defaults is not None:
        if not isinstance(defaults, dict):
            warnings.append("'defaults' must be a mapping")
        elif known_options:
            # Validate against the union of every command's accepted options.
            # An empty ``known_options`` mapping means the caller did not
            # supply command information, so defaults cannot be checked and
            # are left alone (a value valid for one command but not another
            # must not be flagged as noise).
            known_default_options = set().union(*known_options.values())
            if known_default_options:
                for key in defaults:
                    if not _option_is_known(key, known_default_options):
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
                            if not _option_is_known(key, options):
                                warnings.append(
                                    f"Unknown option '{key}' for command '{cmd}' "
                                    f"(no such option)"
                                )

    return warnings


def _option_is_known(key: str, options: set[str]) -> bool:
    """Return whether a config option key is accepted by a command.

    The documented config key ``format`` is remapped to the working ``fmt``
    Click dest (see ``_normalize_format_key``), so it counts as known when
    ``fmt`` is accepted.
    """
    return key in options or (key == "format" and "fmt" in options)


def dump_default_config() -> str:
    """Return a YAML string documenting the supported config schema."""
    sample = """\
# Global defaults applied to every command that does not override them.
defaults:
  timeout: 5.0
  workers: 50
  format: json

# Per-command overrides (keys are Click option dest names).
commands:
  scan:
    ports: common
    profile: normal
    timeout: 1.0
    workers: 100
  subdomains:
    timeout: 3.0
    resolver: 8.8.8.8
"""
    return sample


def format_config_report_json(config: dict[str, Any], warnings: list[str] | None = None) -> str:
    """Format config as JSON."""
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
    return json.dumps(_sanitize_nonfinite(payload), indent=2, default=str)


def format_config_report_markdown(config: dict[str, Any], warnings: list[str] | None = None) -> str:
    """Format config as Markdown."""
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


def format_config_report_csv(config: dict[str, Any]) -> str:
    """Format config as CSV."""
    if not isinstance(config, dict):
        config = {}
    output = io.StringIO()
    writer = csv_writer(output)

    writer.writerow(["section", "option", "value"])

    # Config file path
    path = config.get("_path")
    if path:
        writer.writerow(["config", "path", path])

    # Parse error
    parse_error = config.get("_parse_error")
    if parse_error:
        writer.writerow(["config", "parse_error", parse_error])

    # Global defaults
    defaults = config.get("defaults") or {}
    if not isinstance(defaults, dict):
        defaults = {}
    # Sort by the string form of each key. A YAML mapping may carry non-string
    # keys (e.g. ``1: a`` or ``true: x``); ``sorted`` on the raw items would
    # raise ``TypeError`` comparing mixed str/int/bool/None keys, crashing the
    # CSV report while the JSON (``default=str``) and Markdown (f-string)
    # siblings render them. Sorting by ``str(key)`` is a total order and is
    # byte-identical to the plain sort for the normal all-string case.
    for key, value in sorted(defaults.items(), key=lambda item: str(item[0])):
        writer.writerow(["defaults", key, value])

    # Per-command overrides
    commands = config.get("commands") or {}
    if not isinstance(commands, dict):
        commands = {}
    for cmd, opts in sorted(commands.items(), key=lambda item: str(item[0])):
        if isinstance(opts, dict):
            for key, value in sorted(opts.items(), key=lambda item: str(item[0])):
                writer.writerow([f"commands.{cmd}", key, value])

    return output.getvalue().rstrip("\r\n")


def _parse_set_value(value: str) -> Any:
    """Parse a config value string into a Python object.

    Attempts to parse as JSON first (for numbers, booleans, null, lists, objects).
    Falls back to raw string if JSON parsing fails.
    """
    try:
        return json.loads(value)
    except ValueError:
        return value


def _set_nested(config: dict[str, Any], key: str, value: Any) -> None:
    """Set a nested key in a dict using dot notation.

    Args:
        config: The config dict to modify (e.g., {"defaults": {}, "commands": {}}).
        key: Dot-separated key path in ``section.option`` form (e.g.,
            "defaults.timeout" or "commands.scan.ports").
        value: The value to set.

    Raises:
        ValueError: If ``key`` is not in ``section.option`` form, contains an
            empty or whitespace-padded path segment, names a section other
            than ``defaults`` or ``commands``, traverses an existing
            non-mapping value that would otherwise be overwritten, or
            replaces a ``commands.<name>`` mapping with a non-mapping value
            (which would drop the command's options).
    """
    parts = key.split(".")
    if len(parts) < 2:
        raise ValueError(f"Config key must be in 'section.option' form, got '{key}'")
    if any(not part.strip() or part != part.strip() for part in parts):
        raise ValueError(
            "Config key must not contain empty or whitespace-padded "
            f"path segments: '{key}'"
        )

    section = parts[0]
    if section not in ("defaults", "commands"):
        raise ValueError(f"Config section must be 'defaults' or 'commands', got '{section}'")

    if section not in config:
        target: dict[str, Any] = {}
        config[section] = target
    elif isinstance(config[section], dict):
        target = config[section]
    elif len(parts) == 2:
        target = {}
        config[section] = target
    else:
        raise ValueError(
            f"cannot set '{key}': section '{section}' is not a mapping; "
            "refusing to overwrite it"
        )

    for index, part in enumerate(parts[1:-1], start=1):
        if part not in target:
            child: dict[str, Any] = {}
            target[part] = child
            target = child
            continue
        child = target[part]
        if isinstance(child, dict):
            target = child
            continue
        if index == 1 and section == "commands" and len(parts) == 3:
            child = {}
            target[part] = child
            target = child
            continue
        raise ValueError(
            f"cannot set '{key}': '{part}' is not a mapping; "
            "refusing to overwrite it"
        )

    leaf = parts[-1]
    if (
        section == "commands"
        and len(parts) == 2
        and isinstance(target.get(leaf), dict)
        and not isinstance(value, dict)
    ):
        raise ValueError(
            f"cannot set '{key}': command '{leaf}' is a mapping; "
            "refusing to replace it with a non-mapping value"
        )

    target[parts[-1]] = value


class ConfigRewriteRefused(ValueError):
    """Raised when ``save_config`` cannot safely rewrite a config file in place.

    The original file is left byte-for-byte intact: comments, formatting, and
    unrecognized top-level keys would otherwise be silently destroyed by a
    blind rewrite. The caller is responsible for backing the file up and
    reporting a clear message, so ``--set`` never causes silent data loss.
    """


# PyYAML types `yaml.Dumper` as `Any`, so mypy's --disallow-subclassing-any
# rejects `class _PreservationDumper(yaml.Dumper)`. Build the isolated dumper
# subclass with the 3-argument `type()` instead: a runtime no-op relative to a
# normal subclass (yaml.Dumper is the real base class), while the `Any`
# annotation keeps both plain and --disallow-subclassing-any mypy runs clean
# without any type: ignore comments.
def _represent_preservation_str(dumper: Any, data: str) -> Any:
    style = '"' if ("\n" in data or "\r" in data) else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_PreservationDumper: Any = type(
    "_PreservationDumper",
    (yaml.Dumper,),
    {"__doc__": "YAML dumper that quotes strings containing line breaks."},
)
_PreservationDumper.add_representer(str, _represent_preservation_str)


def _serialize_section(data: dict[str, Any], newline: str = "\n") -> str:
    """Serialize one config section's body, indented two spaces under its key.

    Returns the indented body text (with a trailing newline), or an empty
    string when ``data`` is empty. Values are dumped in sorted block style so
    the output is deterministic. ``newline`` controls the emitted line
    endings so a structural rewrite keeps a CRLF file CRLF.
    """
    if not data:
        return ""
    body = yaml.dump(
        data,
        Dumper=_PreservationDumper,
        default_flow_style=False,
        sort_keys=True,
        width=1000000,
    ).replace("\n", newline)
    return "".join("  " + line if line else line for line in body.splitlines(keepends=True))


def _split_top_level_key(line: str) -> tuple[str, int] | None:
    """Return ``(key, colon_index)`` for a column-0 block mapping key.

    Returns None when the line is not a top-level mapping entry. The colon
    that terminates a key must be followed by whitespace or end of line and
    must not sit inside a quoted scalar, so quoted keys (``"defaults":``) and
    keys containing colons (``"a:b":``) are split correctly.
    """
    if not line or line[0] in " \t#":
        return None
    content = line.rstrip("\r\n")
    if not content:
        return None
    quote: str | None = None
    escaped = False
    for index, char in enumerate(content):
        if quote is not None:
            if escaped:
                escaped = False
            elif quote == '"' and char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char == ":":
            remainder = content[index + 1:]
            if remainder == "" or remainder[0] in " \t":
                raw_key = content[:index].strip()
                if (
                    len(raw_key) >= 2
                    and raw_key[0] == raw_key[-1]
                    and raw_key[0] in "\"'"
                ):
                    try:
                        value = yaml.safe_load(raw_key)
                    except yaml.YAMLError:
                        value = None
                    if isinstance(value, str):
                        return value, index
                    return raw_key[1:-1], index
                return raw_key, index
    return None


def _mapping_child(node: Any, key: Any) -> Any:
    """Return the value node for ``key`` in a composed mapping node."""
    for key_node, value_node in node.value:
        if key_node.value == key:
            return value_node
    return None  # pragma: no cover - data and node come from one parse


def _values_equal(old_data: Any, new_data: Any) -> bool:
    """Type-strict equality used by ``_collect_scalar_changes``.

    Plain ``==`` conflates distinct YAML scalar types (``5 == 5.0``,
    ``True == 1``, ``0 == False``), so a ``--set`` that changes only the
    representation of a value would be treated as a no-op and silently fail
    to apply the requested value. Requiring the types to match keeps the
    in-place replacement path from skipping a genuine change.
    """
    if type(old_data) is not type(new_data):
        return False
    if isinstance(old_data, dict):
        if len(old_data) != len(new_data) or set(old_data) != set(new_data):
            return False
        return all(_values_equal(old_data[key], new_data[key]) for key in old_data)
    if isinstance(old_data, list):
        if len(old_data) != len(new_data):
            return False
        return all(_values_equal(a, b) for a, b in zip(old_data, new_data, strict=False))
    return cast(bool, old_data == new_data)


def _collect_scalar_changes(
    old_node: Any,
    old_data: Any,
    new_data: Any,
) -> tuple[list[tuple[Any, Any]], bool]:
    """Collect scalar replacements when a section changes value-only.

    Returns ``(replacements, pure)``. ``replacements`` maps original YAML
    scalar nodes to their new Python values; ``pure`` is True only when the
    two data trees differ solely by scalar values at existing leaves, so the
    update can be applied textually without re-serializing and without risk
    to comments or formatting.
    """
    from yaml.nodes import ScalarNode

    if isinstance(old_data, dict) and isinstance(new_data, dict):
        if set(old_data) != set(new_data):
            return [], False
        replacements: list[tuple[Any, Any]] = []
        pure = True
        for key in old_data:
            child = _mapping_child(old_node, key)
            if child is None:  # pragma: no cover - data and node come from one parse
                return [], False
            sub, sub_pure = _collect_scalar_changes(child, old_data[key], new_data[key])
            if not sub_pure:
                pure = False
            replacements.extend(sub)
        return replacements, pure
    if isinstance(old_data, list) and isinstance(new_data, list):
        if len(old_data) != len(new_data):
            return [], False
        replacements = []
        pure = True
        for index, (old_item, new_item) in enumerate(zip(old_data, new_data, strict=False)):
            sub, sub_pure = _collect_scalar_changes(old_node.value[index], old_item, new_item)
            if not sub_pure:
                pure = False
            replacements.extend(sub)
        return replacements, pure
    if _values_equal(old_data, new_data):
        return [], True
    if (
        (old_data is None or isinstance(old_data, (str, int, float, bool)))
        and (new_data is None or isinstance(new_data, (str, int, float, bool)))
        and isinstance(old_node, ScalarNode)
        and old_node.style not in ("|", ">")
    ):
        return [(old_node, new_data)], True
    return [], False


def _scalar_text(value: Any) -> str:
    """Render a scalar as a single-line YAML scalar for in-place replacement."""
    if isinstance(value, str):
        # JSON double-quoted strings are a valid YAML subset and stay single-line.
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    return yaml.safe_dump(value, default_flow_style=False).removesuffix("\n...\n").rstrip("\n")


def _apply_scalar_replacements(raw_text: str, replacements: list[tuple[Any, Any]]) -> str:
    """Apply scalar value replacements to ``raw_text``, preserving all else."""
    lines = raw_text.splitlines(keepends=True)

    def offset(line: int, column: int) -> int:
        return sum(len(raw_line) for raw_line in lines[:line]) + column

    edits: list[tuple[int, int, str]] = []
    for node, value in replacements:
        start = offset(node.start_mark.line, node.start_mark.column)
        end = offset(node.end_mark.line, node.end_mark.column)
        edits.append((start, end, _scalar_text(value)))
    edits.sort(key=lambda edit: edit[0])
    for previous, current in zip(edits, edits[1:], strict=False):
        if current[0] < previous[1]:  # pragma: no cover - leaves are distinct
            raise ConfigRewriteRefused("overlapping scalar replacements")
    result = raw_text
    for start, end, text in reversed(edits):
        result = result[:start] + text + result[end:]
    return result


def _section_end(lines: list[str], start: int) -> int:
    """Return the index just past the section whose header is at ``lines[start]``."""
    header = lines[start]
    split = _split_top_level_key(header)
    if split is None:
        # Not a resolvable block header; treat it as ending on this line so
        # the rewrite is refused rather than silently mis-sliced.
        return start + 1
    _key, colon = split
    remainder = header[colon + 1:]
    stripped = remainder.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        # A flow collection can span several lines; consuming only the
        # header line would split the value and mis-parse the section.
        flow_end = _flow_section_end(lines, start)
        if flow_end is not None:
            return flow_end
        return start + 1
    index = start + 1
    total = len(lines)
    while index < total:
        line = lines[index]
        if line == "" or line.isspace() or line[0] in " \t":
            index += 1
        else:
            break
    return index


def _section_value_node(slice_text: str) -> Any:
    from yaml.nodes import MappingNode

    root = yaml.compose(slice_text)
    if not isinstance(root, MappingNode) or not root.value:  # pragma: no cover - slice is a known mapping section
        raise ConfigRewriteRefused("section is not a mapping")
    return root.value[0][1]


def _contains_alias(node: Any) -> bool:
    """Return True when the composed graph shares a node (YAML alias)."""
    from yaml.nodes import MappingNode, SequenceNode

    seen: set[int] = set()

    def visit(current: Any) -> bool:
        if id(current) in seen:
            return True
        seen.add(id(current))
        if isinstance(current, MappingNode):
            return any(visit(key) or visit(value) for key, value in current.value)
        if isinstance(current, SequenceNode):
            return any(visit(item) for item in current.value)
        return False

    return visit(node)


def _duplicate_keys_in_node(node: Any) -> list[str]:
    """Return duplicate scalar keys across every mapping in ``node``.

    YAML mapping keys must be unique, but PyYAML silently keeps the last
    value for duplicates, so an in-place re-serialization can drop earlier
    duplicates without any signal. Refusing such a rewrite leaves the
    ambiguous file untouched instead of losing entries.
    """
    from yaml.nodes import MappingNode, SequenceNode

    duplicates: list[str] = []
    visited: set[int] = set()

    def visit(current: Any) -> None:
        if isinstance(current, MappingNode):
            node_id = id(current)
            if node_id in visited:
                return
            visited.add(node_id)
            local: set[str] = set()
            for key_node, value_node in current.value:
                key = key_node.value
                if isinstance(key, str):
                    if key in local:
                        if key not in duplicates:
                            duplicates.append(key)
                    else:
                        local.add(key)
                visit(value_node)
        elif isinstance(current, SequenceNode):
            node_id = id(current)
            if node_id in visited:
                return
            visited.add(node_id)
            for item in current.value:
                visit(item)

    visit(node)
    return duplicates


def _duplicate_root_keys(root: Any) -> list[str]:
    """Return top-level keys that appear more than once in ``root``.

    YAML mapping keys must be unique, but PyYAML silently keeps the last
    value for duplicates, so the file is ambiguous for other parsers and an
    in-place rewrite can emit a managed section more than once (each
    occurrence is rewritten from the same merged data, duplicating the key).
    Refusing the rewrite leaves the ambiguous file untouched instead of
    producing a second, redundant mapping.
    """
    from yaml.nodes import MappingNode

    if not isinstance(root, MappingNode):
        return []
    seen: set[str] = set()
    duplicates: list[str] = []
    for key_node, _ in root.value:
        key = key_node.value
        if not isinstance(key, str):
            continue
        if key in seen:
            duplicates.append(key)
        seen.add(key)
    return list(dict.fromkeys(duplicates))


def _flow_section_end(lines: list[str], start: int) -> int | None:
    """Return the index just past a flow collection begun on ``lines[start]``.

    A flow mapping or sequence may legitimately span several lines, while a
    block-style section ends at the next column-0 key. The header line alone
    is often incomplete (``defaults: {``), so compose progressively longer
    prefixes and stop as soon as the header value is a complete flow node.
    Returns None when the header value is not a flow collection.
    """
    from yaml.nodes import MappingNode, SequenceNode

    for end in range(start + 1, len(lines) + 1):
        try:
            root = yaml.compose("".join(lines[start:end]))
        except yaml.YAMLError:
            continue
        if not isinstance(root, MappingNode) or len(root.value) != 1:
            return None
        value = root.value[0][1]
        if isinstance(value, (MappingNode, SequenceNode)) and value.flow_style:
            return end
        return None
    return None


def _serialize_section_text(key: str, data: dict[str, Any], newline: str = "\n") -> str:
    return f"{key}:{newline}" + _serialize_section(data, newline)


def _preserve_sections(
    raw_text: str,
    new_defaults: dict[str, Any],
    new_commands: dict[str, Any],
) -> str:
    """Rewrite the ``defaults``/``commands`` sections of ``raw_text`` in place.

    Comments, blank lines, and every top-level key other than ``defaults`` and
    ``commands`` are preserved verbatim. When a managed section only changes
    scalar values, those values are replaced in place, preserving all comments
    and formatting in that section. When a structural change is required, the
    section is re-serialized only if it contains no comments; otherwise the
    rewrite is refused so nothing is silently lost.

    Args:
        raw_text: The original file content (a parseable YAML mapping).
        new_defaults: The intended ``defaults`` section data.
        new_commands: The intended ``commands`` section data.

    Returns:
        The rewritten file content.

    Raises:
        ConfigRewriteRefused: When the file cannot be safely rewritten
            (non-mapping root, YAML anchors/aliases, a structural change in a
            commented section, or a post-parse verification mismatch). The
            caller must leave the file intact.
    """
    # A leading UTF-8 BOM is part of the file but not part of its YAML
    # content: strip it while composing/slicing, then re-attach it so the
    # rewritten file keeps the same encoding signature.
    bom_marker = chr(0xFEFF)
    bom = bom_marker if raw_text.startswith(bom_marker) else ""
    if bom:
        raw_text = raw_text[len(bom):]
    crlf = chr(13) + chr(10)
    newline = crlf if crlf in raw_text else chr(10)

    try:
        root = yaml.compose(raw_text)
    except yaml.YAMLError as exc:
        raise ConfigRewriteRefused(f"config cannot be parsed: {exc}") from exc
    if root is None:
        raise ConfigRewriteRefused("config root is empty")
    if _contains_alias(root):
        raise ConfigRewriteRefused("config contains YAML anchors or aliases")
    duplicates = _duplicate_root_keys(root)
    if duplicates:
        raise ConfigRewriteRefused(
            "config contains duplicate top-level key(s) "
            + ", ".join(repr(key) for key in duplicates)
            + "; refusing to rewrite ambiguous YAML"
        )

    try:
        original = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ConfigRewriteRefused(f"config cannot be parsed: {exc}") from exc
    if not isinstance(original, dict):
        raise ConfigRewriteRefused("config root must be a mapping")

    unknown = {
        key: value
        for key, value in original.items()
        if key not in ("defaults", "commands")
    }

    lines = raw_text.splitlines(keepends=True)
    out: list[str] = []
    index = 0
    total = len(lines)

    def is_separator(line: str) -> bool:
        stripped = line.strip()
        return not stripped or stripped.startswith("#")

    # Leading content before the first top-level key is preserved verbatim.
    while index < total and _split_top_level_key(lines[index]) is None:
        out.append(lines[index])
        index += 1

    missing: list[str] = []
    for key in ("defaults", "commands"):
        if key in original:
            continue
        new = new_defaults if key == "defaults" else new_commands
        if new:
            missing.append(key)

    while index < total:
        line = lines[index]
        if is_separator(line):
            # Separator line between sections: preserved verbatim.
            out.append(line)
            index += 1
            continue
        split = _split_top_level_key(line)
        if split is not None:
            key = split[0]
            if key in ("defaults", "commands"):
                end = _section_end(lines, index)
                slice_text = "".join(lines[index:end])
                old = original.get(key)
                new = new_defaults if key == "defaults" else new_commands
                node = _section_value_node(slice_text)
                if not isinstance(old, dict):
                    if re.search(r"(?<!\S)#", slice_text):
                        raise ConfigRewriteRefused(
                            f"the {key} section contains comments that cannot be "
                            "preserved for this structural change"
                        )
                    dupes = _duplicate_keys_in_node(node)
                    if dupes:
                        raise ConfigRewriteRefused(
                            f"the {key} section contains duplicate key(s) "
                            + ", ".join(repr(d) for d in dupes)
                            + "; refusing to rewrite ambiguous YAML"
                        )
                    out.append(_serialize_section_text(key, new, newline))
                elif _values_equal(old, new):
                    out.append(slice_text)
                else:
                    replacements, pure = _collect_scalar_changes(node, old, new)
                    if pure:
                        out.append(_apply_scalar_replacements(slice_text, replacements))
                    else:
                        if re.search(r"(?<!\S)#", slice_text):
                            raise ConfigRewriteRefused(
                                f"the {key} section contains comments that cannot be "
                                "preserved for this structural change"
                            )
                        dupes = _duplicate_keys_in_node(node)
                        if dupes:
                            raise ConfigRewriteRefused(
                                f"the {key} section contains duplicate key(s) "
                                + ", ".join(repr(d) for d in dupes)
                                + "; refusing to rewrite ambiguous YAML"
                            )
                        out.append(_serialize_section_text(key, new, newline))
                index = end
                continue
            # Unknown top-level section: preserve header and body verbatim.
            end = _section_end(lines, index)
            out.extend(lines[index:end])
            index = end
            continue
        out.append(line)  # pragma: no cover - unreachable via valid YAML
        index += 1  # pragma: no cover - unreachable via valid YAML

    result = "".join(out)

    # Append managed sections that were absent from the original file.
    if missing:
        if not result.endswith(("\n", "\r")):
            result += newline
        for key in missing:
            new = new_defaults if key == "defaults" else new_commands
            result += _serialize_section_text(key, new, newline)

    # Post-parse verification: the rewritten file must load to the intended
    # data, with every unrecognized top-level key intact.
    try:
        checked = yaml.safe_load(result)
    except yaml.YAMLError as exc:
        raise ConfigRewriteRefused(f"rewritten config cannot be parsed: {exc}") from exc
    if not isinstance(checked, dict):  # pragma: no cover - unreachable: result is built as a mapping
        raise ConfigRewriteRefused("rewritten config root is not a mapping")
    if (checked.get("defaults") or {}) != (new_defaults or {}):  # pragma: no cover - unreachable: round-trip is identity
        raise ConfigRewriteRefused("rewritten defaults section did not verify")
    if (checked.get("commands") or {}) != (new_commands or {}):  # pragma: no cover - unreachable: round-trip is identity
        raise ConfigRewriteRefused("rewritten commands section did not verify")
    for key, value in unknown.items():
        if checked.get(key) != value:  # pragma: no cover - unreachable: unknown keys are copied verbatim
            raise ConfigRewriteRefused(f"unrecognized top-level key {key!r} was not preserved")
    return bom + result


def save_config(
    config: dict[str, Any],
    path: str | Path,
    raw_text: str | None = None,
) -> None:
    """Save a config dict to a YAML file.

    Only the 'defaults' and 'commands' sections are written. Metadata keys
    (_path, _parse_error, warnings) are excluded.

    When ``raw_text`` (the original file content) is provided, the file is
    rewritten in place: comments, formatting, and unrecognized top-level keys
    are preserved, and only the ``defaults``/``commands`` sections are
    updated. If the file cannot be rewritten safely, :class:`ConfigRewriteRefused`
    is raised and the file is left byte-for-byte intact.

    Args:
        config: Config dict as returned by load_config (with 'defaults' and 'commands').
        path: Path to write the config file.
        raw_text: Optional original file content for in-place preservation.
    """
    if yaml is None:
        raise RuntimeError("PyYAML is required to write configuration files")

    defaults = config.get("defaults") or {}
    commands = config.get("commands") or {}

    if raw_text is None:
        # Legacy path: used for brand-new config files. Write only the known
        # sections, dropping empty ones.
        data = {k: v for k, v in (("defaults", defaults), ("commands", commands)) if v}
        write_text(path, yaml.dump(data, default_flow_style=False, sort_keys=True))
        return

    try:
        new_text = _preserve_sections(raw_text, defaults, commands)
    except ConfigRewriteRefused:
        raise
    except (OSError, yaml.YAMLError) as exc:  # pragma: no cover - unreachable: _preserve_sections wraps these as ConfigRewriteRefused
        raise ConfigRewriteRefused(f"config cannot be rewritten safely: {exc}") from exc  # pragma: no cover
    # Write with newline translation disabled so the file's original line
    # endings (e.g. CRLF) are preserved verbatim.
    write_text(path, new_text, newline="")
