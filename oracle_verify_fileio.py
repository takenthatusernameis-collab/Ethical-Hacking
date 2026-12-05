#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

This script verifies the pure helpers in ethscan.fileio against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- sanitize_csv_cell (CWE-1236 formula-injection sanitizer — security-relevant)
- read_text
- read_lines
- load_json
- is_utf8

File-reading helpers are exercised against temporary files. I/O-writing
helpers (write_text, write_json, _atomic_write) and SanitizingCSVWriter are
out of scope for an offline oracle (they touch the file system with side
effects).

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import codecs
import json
import os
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


def oracle_sanitize_csv_cell(value: Any) -> Any:
    if not isinstance(value, str) or not value:
        return value
    if value[0] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def oracle_read_text(path: str | Path) -> str:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def oracle_read_lines(path: str | Path, *, skip_comments: bool = True) -> list[str]:
    lines: list[str] = []
    for raw_line in oracle_read_text(path).split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if skip_comments and stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def oracle_load_json(path: str | Path) -> Any:
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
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
    if max_depth > 1000:
        raise ValueError("the file nests too deeply to be parsed as JSON")
    try:
        return json.loads(text)
    except RecursionError as exc:
        raise ValueError("the file nests too deeply to be parsed as JSON") from exc


def oracle_is_utf8(path: str | Path) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except (UnicodeDecodeError, OSError):
        return False
    return True


mismatches: list[str] = []


def check(label: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        mismatches.append(f"{label}: actual={actual!r} expected={expected!r}")


# sanitize_csv_cell hostile matrix
hostile_values = [
    "", "=", "+", "-", "@", "\t", "\r", "=cmd", "+1", "-1", "-1.5", "3.14",
    "1e3", "normal", None, 42, 3.14, True, ["a"], {"k": "v"}, "   ", "@SUM(A1)",
    "=1+1", "-0", "+2",
]
for v in hostile_values:
    check(f"sanitize_csv_cell({v!r})", sanitize_csv_cell(v), oracle_sanitize_csv_cell(v))

# file helpers over tmp files
cases = [
    ("hello\nworld\n", True),
    ("# comment\nline\n", True),
    ("", True),
    ("caf\xc3\xa9", True),
    (b"\xff\xfe", False),
]
for content, _ in cases:
    for _ in ("text", "bytes"):
        data = content.encode() if isinstance(content, str) else content
        fd, path = tempfile.mkstemp()
        os.close(fd)
        with open(path, "wb") as f:
            f.write(data)
        try:
            check(f"read_text({data!r})", read_text(path), oracle_read_text(path))
            for sc in (True, False):
                check(f"read_lines({data!r}, skip_comments={sc})",
                      read_lines(path, skip_comments=sc),
                      oracle_read_lines(path, skip_comments=sc))
            check(f"is_utf8({data!r})", is_utf8(path), oracle_is_utf8(path))
        finally:
            os.unlink(path)

# load_json cases
json_cases = [
    '{"a": 1}',
    '[1,2,3]',
    "not json",
    "",
    '{"s": "[[[["}',
    '{"n": ' + "[" * 1001 + "]" * 1001,
]
for jc in json_cases:
    fd, path = tempfile.mkstemp()
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        f.write(jc)
    try:
        try:
            actual = load_json(path)
        except Exception as e:  # noqa: BLE001
            actual = ("ERR", type(e).__name__, str(e))
        try:
            expected = oracle_load_json(path)
        except Exception as e:  # noqa: BLE001
            expected = ("ERR", type(e).__name__, str(e))
        check(f"load_json({jc[:40]!r})", actual, expected)
    finally:
        os.unlink(path)

if mismatches:
    print(f"{len(mismatches)} mismatches:")
    for m in mismatches[:50]:
        print(m)
    sys.exit(1)
print("ALL VERIFICATIONS PASSED")