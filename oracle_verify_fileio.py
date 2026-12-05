#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

This script verifies the pure helpers in ethscan.fileio against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- sanitize_csv_cell   (CWE-1236 formula-injection sanitizer — security-relevant)
- read_text           (lenient UTF-8 text reader, bad bytes replaced)
- read_lines          (stripped, non-empty line reader with comment skipping)
- load_json           (JSON loader reporting unusable files as ValueError)
- is_utf8             (UTF-8 validity checker)

The script runs silently on success, prints mismatches on failure, and exits
with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``_atomic_write``, ``write_text``,
``write_json``, ``SanitizingCSVWriter`` and ``csv_writer`` perform file-system
I/O (atomic temp-file writes with rename) and are intentionally out of scope
for an offline oracle; their behavior is covered by tests/test_fileio.py.
"""

from __future__ import annotations

import json
import random
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from ethscan.fileio import (
    is_utf8,
    load_json,
    read_lines,
    read_text,
    sanitize_csv_cell,
)

TMP_ROOT = Path(tempfile.mkdtemp(prefix="oracle_fileio_"))


def _tmp_path(name: str) -> Path:
    return TMP_ROOT / name


def _write_tmp(name: str, content: str | bytes | None) -> Path:
    path = _tmp_path(name)
    if content is None:
        path.touch()
        return path
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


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
    if value[0] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def oracle_read_text(path: Path) -> str:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def oracle_read_lines(path: Path, *, skip_comments: bool = True) -> list[str]:
    lines: list[str] = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for raw_line in handle.read().split("\n"):
            stripped = raw_line.strip()
            if not stripped:
                continue
            if skip_comments and stripped.startswith("#"):
                continue
            lines.append(stripped)
    return lines


_JSON_MAX_DEPTH = 1000


def _json_depth_too_deep(text: str) -> bool:
    """Track bracket nesting depth ignoring brackets inside JSON strings.

    Mirrors ethscan.fileio.load_json's pre-guard: a file whose brackets nest
    deeper than ``_JSON_MAX_DEPTH`` cannot be safely parsed and is unusable.
    Brackets that appear inside a JSON string literal (honouring backslash
    escapes) do not contribute to depth.
    """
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
    return max_depth > _JSON_MAX_DEPTH


def oracle_load_json(path: Path) -> Any:
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    if _json_depth_too_deep(text):
        raise ValueError("the file nests too deeply to be parsed as JSON")
    try:
        return json.loads(text)
    except RecursionError as exc:
        raise ValueError(
            "the file nests too deeply to be parsed as JSON"
        ) from exc


def oracle_is_utf8(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────


_TEXT_CONTENTS: list[tuple[str, str | bytes]] = [
    ("clean", "hello\nworld\n"),
    ("empty", ""),
    ("non_utf8_stray", b"caf\xe9\n"),
    ("non_utf8_multi", b"\xff\xfe not utf-8\n"),
    ("bom", "\ufeffhello\n"),
    ("null_bytes", b"hel\x00lo\n"),
    ("crlf", "line1\r\nline2\r\n"),
    ("cr_only", "line1\rline2\r"),
    ("whitespace_only", "   \n\t\n \n"),
    ("replacement_kept", b"caf\xe9\nsecond\n"),
]

_LINES_CONTENTS: list[tuple[str, str | bytes, bool]] = [
    ("stripped_and_blanks_dropped", "  first  \n\nsecond\n", True),
    ("comments_skipped", "# comment\nfirst\n  # indented comment\nsecond\n", True),
    ("comments_kept", "# comment\nfirst\n", False),
    ("non_utf8_replacement", b"# comment\n\n  \nvalid\n\xff\xfe byte\n", True),
    ("crlf", "first\r\nsecond\r\n", True),
    ("cr_only", "first\rsecond\r", True),
    ("whitespace_only", "   \n\t\n \n", True),
    ("mixed", "first\n\n  second  \n", True),
]

_JSON_CONTENTS: list[tuple[str, str | bytes | None]] = [
    ("object", '{"port": 80, "host": "127.0.0.1"}'),
    ("array", "[1, 2, 3]"),
    ("scalar_int", "42"),
    ("scalar_str", '"hello"'),
    ("scalar_true", "true"),
    ("scalar_null", "null"),
    ("broken", "{ not json\n"),
    ("empty", ""),
    ("deep_nesting", "[" * 20000 + "]" * 20000),
    ("bracket_heavy_string", json.dumps({"pattern": "[" * 1500 + "{" * 1500})),
    ("trailing_garbage", '{} extra junk'),
    ("unreadable", None),
]

_UTF8_CONTENTS: list[tuple[str, str | bytes]] = [
    ("valid", "café\n"),
    ("valid_multiline", "héllo wörld\n日本語\n"),
    ("invalid_stray", b"caf\xe9\n"),
    ("invalid_multi", b"\xff\xfe not utf-8\n"),
    ("empty", ""),
    ("bom", "\ufeffhello\n"),
    ("ascii_only", "hello world\n"),
    ("straddling_block", "a" * 65535 + "é"),
]

_SANITIZE_VALUES: list[object] = [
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
    "+2",
    "3.14",
    "1e5",
    "=SUM(A1:A2)",
    "=cmd|' /C calc'!A0",
    "@SUM(A1:A2)",
    "=HYPERLINK(\"http://x\")",
    "  =cmd",
    "normal text",
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
]


# ──────────────────────────────────────────────────────────────────────────────
# Verification helpers
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _values_equal(a: object, b: object) -> bool:
    """Compare two values, treating two NaN floats as equal (nan != nan)."""
    if isinstance(a, float) and isinstance(b, float) and a != a and b != b:
        return True
    return a == b


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _call(fn, *args, **kwargs) -> tuple[Any, str | None]:
    try:
        return fn(*args, **kwargs), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────


def verify_sanitize_csv_cell() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in _SANITIZE_VALUES:
        label = _short(value)
        ours, ours_err = _call(sanitize_csv_cell, value)
        oracle, oracle_err = _call(oracle_sanitize_csv_cell, value)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("sanitize_csv_cell", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("sanitize_csv_cell", label, str(ours), str(oracle)))

    # Randomized matrix: strings starting with formula triggers must match the
    # float() oracle; non-trigger strings pass through unchanged.
    rng = random.Random(20261205)
    triggers = ("=", "+", "-", "@", "\t", "\r")
    non_triggers = tuple(c for c in ("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ") if c not in triggers)
    for _ in range(3000):
        if rng.random() < 0.5:
            trigger = rng.choice(triggers)
            rest = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789 .,()=+-@\t\r\n!") for _ in range(rng.randint(0, 40)))
            s = trigger + rest
        else:
            first = rng.choice(non_triggers)
            rest = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789 .,()=+-@\t\r\n!") for _ in range(rng.randint(0, 40)))
            s = first + rest
        label = _short(s)
        ours, ours_err = _call(sanitize_csv_cell, s)
        oracle, oracle_err = _call(oracle_sanitize_csv_cell, s)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("sanitize_csv_cell", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("sanitize_csv_cell", label, str(ours), str(oracle)))
    return mismatches


def verify_read_text() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in _TEXT_CONTENTS:
        path = _write_tmp(f"read_text_{name}.txt", content)
        label = f"read_text({name})"
        ours, ours_err = _call(read_text, path)
        oracle, oracle_err = _call(oracle_read_text, path)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("read_text", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("read_text", label, str(ours), str(oracle)))
    return mismatches


def verify_read_lines() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content, skip_comments in _LINES_CONTENTS:
        path = _write_tmp(f"read_lines_{name}.txt", content)
        label = f"read_lines({name}, skip_comments={skip_comments})"
        ours, ours_err = _call(read_lines, path, skip_comments=skip_comments)
        oracle, oracle_err = _call(oracle_read_lines, path, skip_comments=skip_comments)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("read_lines", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("read_lines", label, str(ours), str(oracle)))
    return mismatches


def verify_load_json() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in _JSON_CONTENTS:
        path = _write_tmp(f"load_json_{name}.json", content)
        label = f"load_json({name})"
        if name == "unreadable":
            mode = path.stat().st_mode
            path.chmod(mode & ~stat.S_IRUSR & ~stat.S_IRGRP & ~stat.S_IROTH)
            try:
                ours, ours_err = _call(load_json, path)
                oracle, oracle_err = _call(oracle_load_json, path)
            finally:
                path.chmod(mode)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("load_json", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        ours, ours_err = _call(load_json, path)
        oracle, oracle_err = _call(oracle_load_json, path)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("load_json", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("load_json", label, str(ours), str(oracle)))
    return mismatches


def verify_is_utf8() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in _UTF8_CONTENTS:
        path = _write_tmp(f"is_utf8_{name}.txt", content)
        label = f"is_utf8({name})"
        ours, ours_err = _call(is_utf8, path)
        oracle, oracle_err = _call(oracle_is_utf8, path)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("is_utf8", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("is_utf8", label, str(ours), str(oracle)))
    # Unreadable file -> False for both.
    path = _write_tmp("is_utf8_unreadable.txt", b"secret\n")
    mode = path.stat().st_mode
    path.chmod(mode & ~stat.S_IRUSR & ~stat.S_IRGRP & ~stat.S_IROTH)
    try:
        ours, ours_err = _call(is_utf8, path)
        oracle, oracle_err = _call(oracle_is_utf8, path)
    finally:
        path.chmod(mode)
    label = "is_utf8(unreadable)"
    if ours_err is not None or oracle_err is not None:
        if ours_err != oracle_err:
            mismatches.append(("is_utf8", label, ours_err or str(ours), oracle_err or str(oracle)))
    elif not _values_equal(ours, oracle):
        mismatches.append(("is_utf8", label, str(ours), str(oracle)))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[_MISMATCH] = []

    checks = [
        ("sanitize_csv_cell", verify_sanitize_csv_cell),
        ("read_text", verify_read_text),
        ("read_lines", verify_read_lines),
        ("load_json", verify_load_json),
        ("is_utf8", verify_is_utf8),
    ]

    total = 0
    for label, fn in checks:
        print(f"Verifying {label}...", file=sys.stderr)
        mismatches = fn()
        all_mismatches.extend(mismatches)
        print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    total = (
        len(_SANITIZE_VALUES) + 3000  # sanitize_csv_cell (hostile + randomized)
        + len(_TEXT_CONTENTS)  # read_text
        + len(_LINES_CONTENTS)  # read_lines
        + len(_JSON_CONTENTS)  # load_json
        + len(_UTF8_CONTENTS) + 1  # is_utf8 (+ unreadable)
    )

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
