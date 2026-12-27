"""Shared helpers for reading and writing files.

Every option that takes a file can point at a file whose *content* is
hostile: a wordlist with a line that is not valid UTF-8, a JSON file that is
truncated, an XML file that is not XML at all. The helpers below read such a
file without raising, so the command that uses them can report the problem in
its own output instead of leaking a traceback.
"""
from __future__ import annotations

import codecs
import csv
import errno
import json
import math
import os
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import IO, Any, Callable, Iterable

MAX_JSON_DEPTH = 500


def read_text(
    path: str | Path,
    *,
    newline: str | None = None,
    encoding: str = "utf-8",
) -> str:
    """Read a text file leniently.

    The bytes that are not valid UTF-8 are replaced instead of raising a
    ``UnicodeDecodeError``: a file with a stray byte is used as far as it can
    be read, and the command reports what it makes of the result.

    Args:
        path: Path to the file.
        newline: Passed to :func:`open`. The default (``None``) enables
            universal-newline translation; ``""`` preserves the file's exact
            line endings, which callers that rewrite the content in place
            need.
        encoding: Text encoding used to decode the file. Defaults to
            ``"utf-8"``, which preserves a leading byte-order mark. Callers
            that ingest user-supplied lists or JSON pass ``"utf-8-sig"`` so a
            leading UTF-8 BOM is treated as a file signature rather than as
            content.

    Returns:
        The content of the file.
    """
    with open(path, encoding=encoding, errors="replace", newline=newline) as handle:
        return handle.read()


def read_lines(path: str | Path, *, skip_comments: bool = True) -> list[str]:
    """Read a text file into a list of stripped, non-empty lines.

    Args:
        path: Path to the file.
        skip_comments: Drop the lines whose first non-blank character is ``#``.

    Returns:
        The lines of the file, stripped, without the empty ones.
    """
    lines: list[str] = []
    # A UTF-8 BOM is a file signature, not a list entry: without this the
    # first word/path/credential would carry a leading U+FEFF (and a BOM
    #-prefixed JSON file would be rejected outright by load_json below).
    for raw_line in read_text(path, encoding="utf-8-sig").split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if skip_comments and stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def load_json(path: str | Path) -> Any:
    """Load a JSON file.

    A file whose content nests deeper than the parser can read is a file that
    cannot be used: the JSON parser raises a ``RecursionError`` for it, which
    is reported as an unusable value (a ``ValueError``) like a file that holds
    broken JSON.

    Args:
        path: Path to the file.

    Returns:
        The parsed content of the file.

    Raises:
        ValueError: The file does not hold valid JSON (``json.JSONDecodeError``
            is a ``ValueError``), or it nests too deeply to be parsed.
        OSError: The file cannot be read.
    """
    # utf-8-sig strips a leading UTF-8 BOM when present and is identical to
    # utf-8 otherwise, so a BOM-prefixed JSON document (common from Windows
    # tools) loads instead of raising "Unexpected UTF-8 BOM".
    text = read_text(path, encoding="utf-8-sig")
    # Guard against inputs that nest deeper than the report formatters can
    # safely render (Python's json parser may not raise RecursionError on
    # every version, and even when it parses, the formatters recurse per
    # level via _sanitize_nonfinite and json.dumps and raise RecursionError
    # once the total approaches the interpreter limit — a cache entry or
    # services file nested ~1000 deep parses fine here but crashes the
    # formatter that echoes it). The limit is kept well below the default
    # recursion limit, matching the fetcher/JWT depth guards, so accepted
    # files always render.
    # Brackets that appear inside a JSON string literal do not contribute to
    # nesting depth, so the scan tracks whether it is inside a string (honouring
    # backslash escapes); without this a valid file whose string merely contains
    # many '[' or '{' characters (a regex, a banner, a data blob) would be
    # wrongly rejected as nesting too deeply.
    depth = 0
    max_depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif ch in "]}":
            if depth > 0:
                depth -= 1
    if max_depth > MAX_JSON_DEPTH:
        raise ValueError("the file nests too deeply to be parsed as JSON")
    try:
        return json.loads(text)
    except RecursionError as exc:
        raise ValueError(
            "the file nests too deeply to be parsed as JSON"
        ) from exc


def _nonfinite_token(value: float) -> str:
    if math.isnan(value):
        return "NaN"
    return "Infinity" if value > 0 else "-Infinity"


def _sanitized_child(child: object, outputs: dict[int, object]) -> object:
    if isinstance(child, float) and not math.isfinite(child):
        return _nonfinite_token(child)
    if isinstance(child, (Mapping, list, tuple)):
        return outputs[id(child)]
    return child


def _sanitize_nonfinite(value: object) -> object:
    """Return a copy of ``value`` with non-finite floats replaced by strings.

    Python's ``json`` module accepts (and emits) the non-standard tokens
    ``NaN`` and ``Infinity``, which strict JSON parsers reject. A crafted
    input (e.g. a ``--services-file`` whose JSON overflows ``1e999`` to
    infinity) can carry such values, so dumping them verbatim would produce a
    JSON report that is not valid JSON. Non-finite floats therefore become
    their token spelling as a JSON string (``"NaN"``, ``"Infinity"``,
    ``"-Infinity"``), which keeps the value visible while making the output
    parseable by any JSON reader. Finite values are returned unchanged; the
    input is never mutated.

    The traversal is iterative (an explicit stack) rather than recursive so
    reports nested up to the parser depth limits render on every supported
    Python instead of raising ``RecursionError`` near the interpreter limit.
    A container that reappears on its own path is a cycle and is rejected
    with ``ValueError``.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return _nonfinite_token(value)
    if not isinstance(value, (Mapping, list, tuple)):
        return value

    outputs: dict[int, object] = {}
    order: list[Mapping[object, object] | list[object] | tuple[object, ...]] = []
    ancestors: set[int] = set()
    stack: list[
        tuple[Mapping[object, object] | list[object] | tuple[object, ...], bool]
    ] = [(value, False)]
    while stack:
        node, expanded = stack.pop()
        node_id = id(node)
        if expanded:
            ancestors.discard(node_id)
            continue
        if node_id in ancestors:
            raise ValueError("the value contains a cycle")
        ancestors.add(node_id)
        order.append(node)
        stack.append((node, True))
        children = (
            list(node.values()) if isinstance(node, Mapping) else list(node)
        )
        for child in reversed(children):
            if isinstance(child, (Mapping, list, tuple)):
                stack.append((child, False))

    for node in reversed(order):
        node_id = id(node)
        if isinstance(node, Mapping):
            outputs[node_id] = {
                key: _sanitized_child(child, outputs) for key, child in node.items()
            }
        else:
            outputs[node_id] = [_sanitized_child(child, outputs) for child in node]
    return outputs[id(value)]


def is_utf8(path: str | Path) -> bool:
    """Return True when the file holds only bytes that are valid UTF-8.

    A credential file that is not valid UTF-8 cannot be read without changing
    the credentials it holds, so the commands that take one refuse it instead
    of hashing a mangled password.

    Args:
        path: Path to the file.

    Returns:
        True when the file can be decoded as UTF-8, False when it cannot or
        cannot be read.
    """
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except (UnicodeDecodeError, OSError):
        return False
    return True


def _atomic_write(
    path: Path,
    write: Callable[[IO[str]], None],
    *,
    encoding: str = "utf-8",
    newline: str | None = None,
) -> None:
    """Write to ``path`` atomically: temp file in the same directory, then rename.

    A non-atomic write opens the destination with ``"w"`` (truncating) *before*
    it writes, so a failure mid-write -- a disk full, a read-only file system,
    a parent that is a file -- leaves the user's previous content destroyed
    instead of intact. Writing to a temporary file in the same directory and
    renaming it over the destination keeps the old content until the new one
    is complete: the rename is atomic on POSIX, and the temp file is removed
    when the write fails. When the destination already exists, its permission
    bits are applied to the replacement before the rename, so an in-place
    update does not silently change the file's access mode; a newly created
    destination keeps the temporary file's default mode.

    Args:
        path: The path of the file to write.
        write: A callable that receives an open text handle and writes the
            content to it.
        encoding: File encoding (defaults to utf-8).
        newline: Passed to the temporary file's text handle. The default
            (``None``) enables universal-newline translation; ``""`` writes
            the content's line endings verbatim.

    Raises:
        OSError: The destination cannot be written (its parent does not exist
            and cannot be created, the parent is not a directory, the path is
            a directory, the file system refuses the write, and so on). The
            original error is preserved. An existing directory destination is
            rejected before a temporary file is created, so the error is an
            ``IsADirectoryError`` naming the destination rather than a temp
            file in its parent; a symlink to a directory is rejected the same
            way, naming the link.
    """
    if path.is_dir():
        raise IsADirectoryError(
            errno.EISDIR, os.strerror(errno.EISDIR), str(path)
        )
    if path.is_symlink():
        # A symlinked destination is updated in place: resolve to its target
        # and atomically replace the target, leaving the link intact.
        # Replacing the link itself would silently detach it from its target
        # (and leave the original file unchanged).
        # `path.is_dir()` above already rejects symlinked directories (it
        # follows symlinks), so the resolved target is never a directory here,
        # and `path.resolve(strict=False)` does not raise for any symlink
        # configuration on CPython 3.14 (including symlink loops), so the
        # former try/except and is_dir re-check were unreachable dead code.
        path = path.resolve(strict=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        destination_mode = stat.S_IMODE(path.stat().st_mode) & 0o777
    except FileNotFoundError:
        destination_mode = None
    tmp = tempfile.NamedTemporaryFile(
        mode="w",
        dir=str(path.parent),
        prefix=path.name + ".",
        suffix=".tmp",
        delete=False,
        encoding=encoding,
        newline=newline,
    )
    try:
        with tmp as handle:
            write(handle)
        if destination_mode is not None:
            os.chmod(tmp.name, destination_mode)
        os.replace(tmp.name, path)
    except BaseException:
        # A failed write must not leave a partial temp file behind.
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise


def write_text(
    path: str | Path,
    content: str,
    *,
    encoding: str = "utf-8",
    newline: str | None = None,
) -> None:
    """Write text to a file atomically.

    The parent directory of ``path`` is created when it does not exist, the
    same way ``config --init`` writes its sample file: a report whose
    directory was never created is a path the user meant to use, not a usage
    error. A path that still cannot be written -- a directory, a path whose
    parent is a file, a name the file system refuses -- raises ``OSError``,
    which the caller reports as a usage error instead of reaching the user as
    a raw traceback.

    The write is atomic: the content is written to a temporary file in the
    same directory and renamed over the destination, so a failure mid-write
    leaves the previous content intact.

    Args:
        path: Path to write the file.
        content: Text content to write.
        encoding: File encoding (defaults to utf-8).
        newline: Line-ending mode (defaults to ``None``). The default enables
            universal-newline translation; pass ``""`` to write the content's
            line endings verbatim (used when preserving an existing file).

    Returns:
        None
    """
    p = Path(path)

    def _write(handle: IO[str]) -> None:
        handle.write(content)

    _atomic_write(p, _write, encoding=encoding, newline=newline)


def write_json(path: str | Path, data: Any, *, indent: int = 2) -> None:
    """Write data as JSON to a file atomically.

    The parent directory of ``path`` is created when it does not exist, and the
    write is atomic: the content is written to a temporary file in the same
    directory and renamed over the destination, so a failure mid-write leaves
    the previous content intact.

    Args:
        path: Path to the file.
        data: Data to serialize as JSON.
        indent: JSON indentation (defaults to 2).
    """
    p = Path(path)

    def _write(handle: IO[str]) -> None:
        json.dump(data, handle, indent=indent)
        handle.write("\n")

    _atomic_write(p, _write)


# Leading characters a spreadsheet reads as the start of a formula (the
# OWASP CSV-injection list, plus the NUL of ASVS 1.2.10): the operators
# ``= + - @``, TAB/CR/LF, NUL, and the full-width variants of the four
# operators, which some locales interpret as formulas.
_FORMULA_TRIGGERS = (
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
    "\n",
    "\x00",
    "＝",
    "＋",
    "－",
    "＠",
)


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralise CSV formula injection (CWE-1236).

    Spreadsheet applications evaluate a cell whose content begins with ``=``,
    ``+``, ``-``, ``@``, TAB, CR, LF, NUL, or a full-width variant of one of
    the operators as a formula. A hostile value (e.g. a banner or DNS record)
    written verbatim via ``csv.writer`` can therefore execute when the
    resulting CSV is opened. This helper prefixes such string cells with a
    single quote so they are treated as text, while leaving purely numeric
    cells (including negative numbers) untouched.

    Leading ASCII spaces are looked past before the check: spreadsheet
    importers trim them when classifying a cell, so ``" =1+1"`` is checked
    as ``"=1+1"`` and slips past a naive first-character test. TAB/CR/LF are
    triggers in their own right and are not trimmed away.

    Non-string values are returned unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if stripped and stripped[0] in _FORMULA_TRIGGERS:
        # Keep purely numeric cells (e.g. "-1", "+2", "3.14") unsanitised.
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


class SanitizingCSVWriter:
    """A ``csv.writer`` wrapper that neutralises formula injection per cell.

    Each cell is passed through :func:`sanitize_csv_cell` before being handed
    to the underlying writer, so a hostile banner or DNS record can no longer
    execute as a spreadsheet formula when the CSV is opened. Only
    ``writerow`` is provided because that is the sole method the codebase uses.
    """

    def __init__(self, handle: IO[str], **kwargs: Any) -> None:
        self._writer = csv.writer(handle, **kwargs)

    def writerow(self, row: Iterable[Any]) -> Any:
        return self._writer.writerow([sanitize_csv_cell(cell) for cell in row])


def csv_writer(handle: IO[str], **kwargs: Any) -> SanitizingCSVWriter:
    """Return a :class:`csv.writer` that sanitizes every cell (CWE-1236).

    Drop-in replacement for ``csv.writer`` used by every ``format_*_report_csv``
    helper so formula-triggering values are prefixed with a single quote.
    """
    return SanitizingCSVWriter(handle, **kwargs)
