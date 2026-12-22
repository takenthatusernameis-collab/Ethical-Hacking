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
from pathlib import Path
from typing import Any

from ethscan.fileio import read_text, write_text, csv_writer, _sanitize_nonfinite

try:
    import yaml
except ImportError:  # pragma: no cover - pyyaml is a declared dependency
    yaml = None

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
        file exists but could not be parsed; it is absent otherwise.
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
        data = yaml.safe_load(read_text(path))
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
    except OSError as exc:
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Failed to read {path}: {exc}",
        }

    if not isinstance(data, dict):
        return {
            "defaults": {},
            "commands": {},
            "_path": str(path),
            "_parse_error": f"Config root must be a mapping in {path}",
        }

    defaults = data.get("defaults") or {}
    commands = data.get("commands") or {}

    if not isinstance(defaults, dict):
        defaults = {}
    if not isinstance(commands, dict):
        commands = {}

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

    return {
        "defaults": defaults,
        "commands": commands,
        "_path": str(path),
    }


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
        ValueError: If ``key`` is not in ``section.option`` form or names a
            section other than ``defaults`` or ``commands``.
    """
    parts = key.split(".")
    if len(parts) < 2:
        raise ValueError(f"Config key must be in 'section.option' form, got '{key}'")
    section = parts[0]
    if section not in ("defaults", "commands"):
        raise ValueError(f"Config section must be 'defaults' or 'commands', got '{section}'")

    target = config.setdefault(section, {})
    if not isinstance(target, dict):
        target = {}
        config[section] = target

    # Navigate to the parent of the final key, replacing any non-dict
    # intermediate value with a fresh dict so the assignment is not silently
    # dropped (a scalar where a mapping is expected cannot hold the key).
    for part in parts[1:-1]:
        child = target.get(part)
        if not isinstance(child, dict):
            child = {}
            target[part] = child
        target = child

    target[parts[-1]] = value


class ConfigRewriteRefused(ValueError):
    """Raised when ``save_config`` cannot safely rewrite a config file in place.

    The original file is left byte-for-byte intact: comments, formatting, and
    unrecognized top-level keys would otherwise be silently destroyed by a
    blind rewrite. The caller is responsible for backing the file up and
    reporting a clear message, so ``--set`` never causes silent data loss.
    """


def _serialize_section(data: dict[str, Any]) -> str:
    """Serialize one config section's body, indented two spaces under its key.

    Returns the indented body text (with a trailing newline), or an empty
    string when ``data`` is empty. Values are dumped in sorted block style so
    the output is deterministic.
    """
    if not data:
        return ""
    body = yaml.dump(data, default_flow_style=False, sort_keys=True)
    return "".join("  " + line if line else line for line in body.splitlines(keepends=True))


def _is_top_level_key(line: str) -> bool:
    """Return True when ``line`` (at column 0) starts a YAML key entry."""
    return bool(line) and line[0] not in " \t#" and ":" in line


def _is_known_section(line: str) -> bool:
    """Return True when ``line`` is the ``defaults`` or ``commands`` header."""
    return line.startswith("defaults:") or line.startswith("commands:")


def _preserve_sections(
    raw_text: str,
    new_defaults: dict[str, Any],
    new_commands: dict[str, Any],
) -> str:
    """Rewrite the ``defaults``/``commands`` sections of ``raw_text`` in place.

    Comments, blank lines, and every top-level key other than ``defaults`` and
    ``commands`` are preserved verbatim. Only the ``defaults`` and ``commands``
    sections are normalized (their values re-serialized in sorted block style).

    Args:
        raw_text: The original file content (a parseable YAML mapping).
        new_defaults: The intended ``defaults`` section data.
        new_commands: The intended ``commands`` section data.

    Returns:
        The rewritten file content.

    Raises:
        ConfigRewriteRefused: When the file cannot be safely rewritten
            (non-mapping root, YAML anchors/aliases, or a post-parse
            verification mismatch). The caller must leave the file intact.
    """
    if "&" in raw_text or "*" in raw_text:
        # YAML anchors/aliases may be shared across the sections we rewrite;
        # refuse rather than risk dangling references.
        raise ConfigRewriteRefused("config contains YAML anchors or aliases")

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
    i = 0
    n = len(lines)

    def is_blank_or_comment(line: str) -> bool:
        stripped = line.strip()
        return not stripped or stripped.startswith("#")

    # Leading content before the first top-level key is preserved verbatim.
    while i < n and not _is_top_level_key(lines[i]):
        out.append(lines[i])
        i += 1

    while i < n:
        line = lines[i]
        if is_blank_or_comment(line):
            # Separator line between sections: preserved verbatim.
            out.append(line)
            i += 1
            continue
        if _is_top_level_key(line):
            if _is_known_section(line):
                key = line.split(":", 1)[0]
                new_values = new_defaults if key == "defaults" else new_commands
                out.append(line.rstrip("\n") + "\n")
                body = _serialize_section(new_values)
                if body:
                    out.append(body)
                i += 1
                # Skip the original indented body of this section.
                while i < n and lines[i] and lines[i][0] in " \t":
                    i += 1
            else:
                # Unknown top-level section: preserve header and body verbatim.
                while i < n:  # pragma: no cover - unreachable: loop always exits via break
                    out.append(lines[i])
                    i += 1
                    if i >= n:
                        break
                    if lines[i] and lines[i][0] not in " \t":
                        break
        else:
            out.append(line)  # pragma: no cover - unreachable via valid YAML
            i += 1  # pragma: no cover - unreachable via valid YAML

    result = "".join(out)

    # Post-parse verification: the rewritten file must load to the intended
    # data, with every unrecognized top-level key intact.
    try:
        checked = yaml.safe_load(result)
    except yaml.YAMLError as exc:
        raise ConfigRewriteRefused(f"rewritten config cannot be parsed: {exc}") from exc
    if not isinstance(checked, dict):
        raise ConfigRewriteRefused("rewritten config root is not a mapping")  # pragma: no cover - unreachable: result is built as a mapping
    if (checked.get("defaults") or {}) != (new_defaults or {}):
        raise ConfigRewriteRefused("rewritten defaults section did not verify")  # pragma: no cover - unreachable: round-trip is identity
    if (checked.get("commands") or {}) != (new_commands or {}):
        raise ConfigRewriteRefused("rewritten commands section did not verify")  # pragma: no cover - unreachable: round-trip is identity
    for key, value in unknown.items():
        if checked.get(key) != value:
            raise ConfigRewriteRefused(f"unrecognized top-level key {key!r} was not preserved")  # pragma: no cover - unreachable: unknown keys are copied verbatim
    return result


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
    write_text(path, new_text)
