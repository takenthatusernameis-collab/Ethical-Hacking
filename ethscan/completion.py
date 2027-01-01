"""Shell completion support for ethscan.

Generates shell completion scripts for bash, zsh, and fish using
click's built-in shell completion machinery. The scripts wrap the
``ethscan`` CLI so that interactive shells can tab-complete command
names, option names, and option values.
"""

from ethscan.fileio import csv_writer, read_text, write_text
import io
import os
from pathlib import Path
from typing import Any

import click
from click import shell_completion

# Default program name used in the generated completion scripts.
DEFAULT_PROG_NAME = "ethscan"

# Shell RC file locations and source snippets.
_SHELL_RC_INFO: dict[str, dict[str, str]] = {
    "bash": {
        "rc_file": "~/.bashrc",
        "source_line": 'source ~/.ethscan_complete.bash',
        "script_path": "~/.ethscan_complete.bash",
    },
    "zsh": {
        "rc_file": "~/.zshrc",
        "source_line": 'source ~/.ethscan_complete.zsh',
        "script_path": "~/.ethscan_complete.zsh",
    },
    "fish": {
        "rc_file": "~/.config/fish/config.fish",
        "source_line": "source ~/.config/fish/completions/ethscan.fish",
        "script_path": "~/.config/fish/completions/ethscan.fish",
    },
}


def _expand_path(path: str) -> Path:
    """Expand a path with tilde, using os.path.expanduser for testability."""
    return Path(os.path.expanduser(path))


def _available_shells() -> dict[str, type[shell_completion.ShellComplete]]:
    """Return the mapping of supported shell names to click completion classes.

    Uses click's internal registry so the list always matches what click
    can actually generate. Falls back to a static set if the registry is
    unavailable.
    """
    try:
        return dict(shell_completion._available_shells)
    except AttributeError:  # pragma: no cover - defensive fallback
        return {"bash": shell_completion.BashComplete,
                "zsh": shell_completion.ZshComplete,
                "fish": shell_completion.FishComplete}


def available_shells() -> tuple[str, ...]:
    """Return the tuple of shell names that ethscan can generate completions for."""
    return tuple(sorted(_available_shells().keys()))


# Characters that must never appear in a program name embedded unquoted in a
# generated shell script: whitespace or control characters would split the
# name across shell words or lines, and shell metacharacters would let a
# crafted name (from ``--prog-name`` or a shared config file) inject commands
# that run when the generated script is sourced.
_PROG_NAME_FORBIDDEN = frozenset("\"'\\`$;|&<>(){}[]*?~#!=")


def _validate_prog_name(prog_name: str) -> None:
    """Reject a program name that cannot safely appear in a shell script.

    Args:
        prog_name: The candidate program name.

    Raises:
        ValueError: If the name is empty/blank, begins with a hyphen (which
            shell completion treats as an option and cannot register as a
            command name), is not text, or contains whitespace, a control
            character, or a shell metacharacter.
    """
    if (
        not isinstance(prog_name, str)
        or not prog_name.strip()
        or prog_name.startswith("-")
        or any(
            char.isspace()
            or ord(char) < 0x20
            or 0x7F <= ord(char) <= 0x9F
            or 0xD800 <= ord(char) <= 0xDFFF
            or char in _PROG_NAME_FORBIDDEN
            for char in prog_name
        )
    ):
        raise ValueError(
            f"Invalid program name {prog_name!r}: a program name must be "
            "non-empty, must not begin with a hyphen (shell completion "
            "treats a leading hyphen as an option), and must contain no "
            "whitespace, control characters, or shell metacharacters"
        )


def detect_shell() -> str | None:
    """Detect the current user's shell from the SHELL environment variable.

    Returns the shell name (bash, zsh, fish) if recognized, otherwise None.
    """
    shell_path = os.environ.get("SHELL", "")
    if not shell_path:
        return None
    shell_name = Path(shell_path).name
    if shell_name in _available_shells():
        return shell_name
    return None


def _completion_class_for(shell: str) -> type[shell_completion.ShellComplete]:
    """Return the click ShellComplete subclass for ``shell``.

    Raises ``ValueError`` if the shell is not supported.
    """
    shells = _available_shells()
    if shell not in shells:
        raise ValueError(
            f"Unsupported shell: {shell}. Supported: {', '.join(sorted(shells))}"
        )
    return shells[shell]


def generate_completion_script(
    cli_obj: click.Command,
    shell: str,
    prog_name: str = DEFAULT_PROG_NAME,
) -> str:
    """Generate the completion script for ``shell``.

    ``cli_obj`` is the click group (or any command) to generate
    completions for. ``prog_name`` is the name the user types in their
    shell (e.g.     ``ethscan``); it is embedded in the generated script.
    """
    _validate_prog_name(prog_name)
    complete_cls = _completion_class_for(shell)
    # Click derives the completion environment variable at runtime by
    # replacing "-" and "." with "_" before upper-casing (click/core.py).
    # The generated script must use the same name or the completion can
    # never be triggered.
    sanitized_name = prog_name.replace("-", "_").replace(".", "_")
    complete_var = f"_{sanitized_name.upper()}_COMPLETE"
    complete = complete_cls(cli_obj, {}, prog_name, complete_var)
    return complete.source()


def run_completion(
    cli_obj: click.Command,
    shell: str,
    prog_name: str = DEFAULT_PROG_NAME,
) -> dict[str, Any]:
    """Public entry point: build a structured completion report.

    Returns a dictionary with ``shell``, ``prog_name``, and ``script``
    keys. Raises ``ValueError`` for unsupported shells.
    """
    if shell not in _available_shells():
        raise ValueError(
            f"Unsupported shell: {shell}. Supported: {', '.join(available_shells())}"
        )
    script = generate_completion_script(cli_obj, shell, prog_name)
    return {
        "shell": shell,
        "prog_name": prog_name,
        "script": script,
    }


def format_completion_report_json(result: dict[str, Any]) -> str:
    """Render a completion report as JSON."""
    import json

    return json.dumps(result, indent=2, default=str)


def format_completion_report_markdown(result: dict[str, Any]) -> str:
    """Render a completion report as Markdown."""
    if not isinstance(result, dict):
        result = {}
    lines = [
        "# ethscan Shell Completion",
        "",
        f"- **Shell:** {result.get('shell', '')}",
        f"- **Program:** {result.get('prog_name', '')}",
        "",
        "## Script",
        "",
        "```",
        f"{result.get('script', '')}".rstrip(),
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


def format_completion_report_csv(result: dict[str, Any]) -> str:
    """Format completion report as CSV."""
    if not isinstance(result, dict):
        result = {}
    output = io.StringIO()
    writer = csv_writer(output)

    writer.writerow(["field", "value"])
    writer.writerow(["shell", result.get("shell", "")])
    writer.writerow(["prog_name", result.get("prog_name", "")])
    writer.writerow([])
    writer.writerow(["script"])
    script = result.get("script", "")
    if not isinstance(script, str):
        script = ""
    for line in script.splitlines():
        writer.writerow([line])

    return output.getvalue().rstrip("\r\n")


def install_completion(
    cli_obj: click.Command,
    shell: str | None = None,
    prog_name: str = DEFAULT_PROG_NAME,
) -> dict[str, Any]:
    """Install shell completion for the detected or specified shell.

    Generates the completion script, writes it to the appropriate location,
    and appends a source line to the shell's RC file if not already present.

    Args:
        cli_obj: The click command group to generate completions for.
        shell: Shell to install for (bash, zsh, fish). If None, attempts
            to detect from the SHELL environment variable.
        prog_name: Program name embedded in the completion script.

    Returns:
        A dict with keys: shell, script_path, rc_file, installed (bool),
        already_installed (bool), script_updated (bool), and message (str).
        ``installed``/``already_installed`` describe the RC file (the source
        line was appended / was already present); ``script_updated`` is True
        when the generated script differed from (or was absent at) the script
        path and was therefore (re)written this run. A re-run with a different
        ``prog_name`` thus reports ``already_installed`` for the RC file but
        ``script_updated`` for the regenerated script, instead of claiming
        nothing changed.

    Raises:
        ValueError: If the shell is not supported or cannot be detected, or
            the program name cannot safely appear in a shell script.
        OSError: If the completion script or RC file cannot be written
            (for example, the path is a directory or the home directory
            is not writable). The CLI reports this as a usage error.
    """
    if shell is None:
        shell = detect_shell()
    if shell is None:
        raise ValueError(
            "Could not detect shell. Please specify with --shell option. "
            f"Supported: {', '.join(available_shells())}"
        )
    if shell not in _SHELL_RC_INFO:
        raise ValueError(
            f"Unsupported shell: {shell}. Supported: "
            f"{', '.join(sorted(_SHELL_RC_INFO))}"
        )
    _validate_prog_name(prog_name)

    info = _SHELL_RC_INFO[shell]
    script_path = _expand_path(info["script_path"])
    rc_file = _expand_path(info["rc_file"])
    source_line = info["source_line"]

    # Ensure the script directory exists
    script_path.parent.mkdir(parents=True, exist_ok=True)

    # Generate the completion script and write it only when it differs
    # from what is on disk (or nothing is there yet): a byte-identical
    # re-run leaves the file untouched, and a changed ``prog_name`` is
    # reported via ``script_updated`` rather than hidden behind the
    # RC-file ``already_installed`` flag. Reading the existing script
    # leniently means a non-UTF-8 pre-existing script simply counts as
    # different and is replaced.
    script = generate_completion_script(cli_obj, shell, prog_name)
    script_updated = not script_path.exists() or read_text(script_path) != script
    if script_updated:
        write_text(script_path, script)

    # Check if already installed in RC file. The RC file is the user's own
    # file and may hold bytes that are not valid UTF-8 (e.g. a latin-1
    # comment); read it leniently, the way every other text file is read, so
    # installing never fails on decoding. The existing content is only ever
    # appended to below, never rewritten, so its bytes are preserved. A line
    # counts only when it is exactly the source line (ignoring surrounding
    # whitespace): a commented-out copy, or a longer filename sharing the
    # prefix (``...bash.bak``), must not be mistaken for an active install.
    already_installed = False
    rc_content = ""
    if rc_file.exists():
        rc_content = read_text(rc_file)
        if any(line.strip() == source_line for line in rc_content.splitlines()):
            already_installed = True

    # Append source line to RC file if not already present
    installed = False
    if not already_installed:
        # Ensure RC file ends with newline by appending one.
        if not rc_file.exists():
            write_text(rc_file, "")
        with rc_file.open("a", encoding="utf-8") as f:
            if rc_content and not rc_content.endswith("\n"):
                f.write("\n")
            f.write(f"\n# ethscan completion\n{source_line}\n")
        installed = True

    return {
        "shell": shell,
        "script_path": str(script_path),
        "rc_file": str(rc_file),
        "installed": installed,
        "already_installed": already_installed,
        "script_updated": script_updated,
        "message": (
            f"Completion for {shell} installed successfully."
            if installed
            else (
                f"Completion for {shell} was already installed; "
                "the completion script was regenerated."
                if script_updated
                else f"Completion for {shell} was already installed."
            )
        ),
    }


def _rc_line_is_source(line: bytes, source_line: str) -> bool:
    """Return True when a raw RC line is the completion source line.

    The line ending is ignored and surrounding whitespace is stripped, but
    the bytes are only decoded leniently for the comparison. The original
    bytes are what the caller writes back, so CRLF and non-UTF-8 content
    elsewhere in the file survive untouched.
    """
    body = line.rstrip(b"\r\n").decode("utf-8", "surrogateescape")
    return body.strip() == source_line


def uninstall_completion(
    shell: str | None = None,
    prog_name: str = DEFAULT_PROG_NAME,
) -> dict[str, Any]:
    """Uninstall shell completion for the detected or specified shell.

    Removes the completion script file and the source line from the shell's
    RC file if present.

    Args:
        shell: Shell to uninstall for (bash, zsh, fish). If None, attempts
            to detect from the SHELL environment variable.
        prog_name: Program name (used for validation only; the script and
            RC file paths are derived from the shell alone).

    Returns:
        A dict with keys: shell, script_path, rc_file, uninstalled (bool),
        already_uninstalled (bool), and message (str).
        ``uninstalled`` is True when the source line was removed from the
        RC file; ``already_uninstalled`` is True when the source line was
        not present. The script file is removed if it exists regardless
        of the RC file state.

    Raises:
        ValueError: If the shell is not supported or cannot be detected, or
            the program name cannot safely appear in a shell script.
        OSError: If the RC file cannot be read or written (for example,
            the path is a directory or the home directory is not writable).
            The CLI reports this as a usage error.
    """
    if shell is None:
        shell = detect_shell()
    if shell is None:
        raise ValueError(
            "Could not detect shell. Please specify with --shell option. "
            f"Supported: {', '.join(available_shells())}"
        )
    if shell not in _SHELL_RC_INFO:
        raise ValueError(
            f"Unsupported shell: {shell}. Supported: "
            f"{', '.join(sorted(_SHELL_RC_INFO))}"
        )
    _validate_prog_name(prog_name)

    info = _SHELL_RC_INFO[shell]
    script_path = _expand_path(info["script_path"])
    rc_file = _expand_path(info["rc_file"])
    source_line = info["source_line"]

    # Remove the script file if it exists
    script_removed = False
    if script_path.exists() and script_path.is_file():
        script_path.unlink()
        script_removed = True

    # Filter the RC file at the byte level. Reading and rewriting as text would
    # normalize CRLF to LF and replace invalid UTF-8 with U+FFFD, so the file
    # is only rewritten when a source line is actually removed, and every
    # other byte (line endings, comments, encodings) is preserved verbatim.
    # The line comparison decodes leniently, but the original bytes are what
    # get written back.
    already_uninstalled = False
    if rc_file.exists():
        rc_content = rc_file.read_bytes()
        lines = rc_content.splitlines(keepends=True)
        filtered_lines = [
            line for line in lines if not _rc_line_is_source(line, source_line)
        ]
        if len(filtered_lines) == len(lines):
            already_uninstalled = True
        else:
            rc_file.write_bytes(b"".join(filtered_lines))

    uninstalled = not already_uninstalled

    return {
        "shell": shell,
        "script_path": str(script_path),
        "rc_file": str(rc_file),
        "uninstalled": uninstalled,
        "already_uninstalled": already_uninstalled,
        "script_removed": script_removed,
        "message": (
            f"Completion for {shell} uninstalled successfully."
            if uninstalled
            else f"Completion for {shell} was not installed."
        ),
    }


def format_uninstall_report_json(result: dict[str, Any]) -> str:
    """Render an uninstallation report as JSON."""
    import json

    return json.dumps(result, indent=2, default=str)


def format_uninstall_report_markdown(result: dict[str, Any]) -> str:
    """Render an uninstallation report as Markdown."""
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


def format_uninstall_report_csv(result: dict[str, Any]) -> str:
    """Format uninstallation report as CSV."""
    if not isinstance(result, dict):
        result = {}
    output = io.StringIO()
    writer = csv_writer(output)

    writer.writerow(["field", "value"])
    writer.writerow(["shell", result.get("shell", "")])
    writer.writerow(["script_path", result.get("script_path", "")])
    writer.writerow(["rc_file", result.get("rc_file", "")])
    writer.writerow(["uninstalled", "true" if result.get("uninstalled") else "false"])
    writer.writerow(["already_uninstalled", "true" if result.get("already_uninstalled") else "false"])
    writer.writerow(["script_removed", "true" if result.get("script_removed") else "false"])
    writer.writerow(["message", result.get("message", "")])

    return output.getvalue().rstrip("\r\n")


def format_install_report_json(result: dict[str, Any]) -> str:
    """Render an installation report as JSON."""
    import json

    return json.dumps(result, indent=2, default=str)


def format_install_report_markdown(result: dict[str, Any]) -> str:
    """Render an installation report as Markdown."""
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


def format_install_report_csv(result: dict[str, Any]) -> str:
    """Format installation report as CSV."""
    if not isinstance(result, dict):
        result = {}
    output = io.StringIO()
    writer = csv_writer(output)

    writer.writerow(["field", "value"])
    writer.writerow(["shell", result.get("shell", "")])
    writer.writerow(["script_path", result.get("script_path", "")])
    writer.writerow(["rc_file", result.get("rc_file", "")])
    writer.writerow(["installed", "true" if result.get("installed") else "false"])
    writer.writerow(["already_installed", "true" if result.get("already_installed") else "false"])
    writer.writerow(["script_updated", "true" if result.get("script_updated") else "false"])
    writer.writerow(["message", result.get("message", "")])

    return output.getvalue().rstrip("\r\n")