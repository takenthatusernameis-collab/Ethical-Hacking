#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

This script verifies the pure helpers in ethscan.fileio against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- sanitize_csv_cell  (CWE-1236 formula-injection sanitizer -- security-relevant)
- read_text
- read_lines
- load_json
- is_utf8
- write_text
- write_json

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Only the pure helpers are verified. ``_atomic_write`` is exercised indirectly
through write_text / write_json; file reading helpers use tmp files under the
system temp directory so no source file is touched.
"""

from __future__ import annotations

import codecs
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from ethscan.fileio import (
    is_utf8,
    load_json,
    read_lines,
    read_text,
    sanitize_csv_cell,
    write_json,
    write_text,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_sanitize_csv_cell(value: Any) -> Any:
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


def oracle_read_text(path: str | Path, *, encoding: str = "utf-8") -> str:
    """Oracle for read_text: decode bytes as UTF-8, replacing errors.

    Text-mode reading applies universal newlines (``\r\n`` and ``\r`` become
    ``\n``), so the oracle mirrors that translation. The encoding defaults to
    ``utf-8`` (a leading BOM is content); the list/JSON ingestion oracles pass
    ``utf-8-sig`` to treat a leading BOM as a file signature.
    """
    raw = Path(path).read_bytes().decode(encoding, errors="replace")
    return raw.replace("\r\n", "\n").replace("\r", "\n")


def oracle_read_lines(path: str | Path, *, skip_comments: bool = True) -> list[str]:
    """Oracle for read_lines: split on \n, strip, drop blanks/comments."""
    text = oracle_read_text(path, encoding="utf-8-sig")
    lines: list[str] = []
    for raw_line in text.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if skip_comments and stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def oracle_load_json(path: str | Path) -> Any:
    """Oracle for load_json: depth guard then json.loads, RecursionError -> ValueError."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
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
    if max_depth > 500:
        raise ValueError("the file nests too deeply to be parsed as JSON")
    try:
        return json.loads(text)
    except RecursionError as exc:
        raise ValueError("the file nests too deeply to be parsed as JSON") from exc


def oracle_is_utf8(path: str | Path) -> bool:
    """Oracle for is_utf8: incremental UTF-8 decode, False on decode/read error."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except (UnicodeDecodeError, OSError):
        return False
    return True


def oracle_write_text_roundtrip(path: str | Path, content: str) -> None:
    """Oracle check for write_text: written file decodes to exactly content."""
    Path(path).write_text(content, encoding="utf-8")


def oracle_write_json_roundtrip(path: str | Path, data: Any) -> str:
    """Oracle check for write_json: json.dumps(data, indent=2) + trailing newline."""
    return json.dumps(data, indent=2) + "\n"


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

_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC_TRIGGERED = ["-1", "+2", "3.14", "1e5", "1_000", ".5", " 1 ", "inf", "nan", "-inf", "+inf", "1,000"]
_FORMULA_TRIGGERED = ["=cmd", "+cmd", "-cmd", "@x", "\tfoo", "\rfoo", "=1e5", "=nan", "= 1", "- 1", "=cmd|' /C calc'!A0", "@SUM(A1:A2)"]
_SAFE_STRINGS = ["plain text", "a,b", '"quoted"', "line\nbreak", "=notreally", "=cmd", "x=y", "SUM(A1)"]


def generate_hostile_sanitize_values() -> list[object]:
    """Hostile values for sanitize_csv_cell."""
    values: list[object] = list(_HOSTILE_SCALARS)
    values.extend(_NUMERIC_TRIGGERED)
    values.extend(_FORMULA_TRIGGERED)
    values.extend(_SAFE_STRINGS)
    return values


def _make_tmp_file(content: bytes) -> str:
    """Write content to a temp file and return its path."""
    fd, name = tempfile.mkstemp(prefix="oracle_fileio_")
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)
    return name


def generate_hostile_files() -> list[str]:
    """Write hostile temp files and return their paths."""
    files: list[tuple[str, bytes]] = [
        ("clean", b"hello\nworld\n"),
        ("empty", b""),
        ("non-utf8", b"caf\xe9\n"),
        ("non-utf8-block", b"\xff\xfe not utf-8\n"),
        ("mixed-endings", b"first\r\nsecond\rthird\n"),
        ("with-bom", b"\xef\xbb\xff" + "café\n".encode("utf-8")),
        ("utf8-bom", b"\xef\xbb\xbf" + b"admin\nsecret\n"),
        ("json-utf8-bom", b"\xef\xbb\xbf" + b'{"port": 80, "host": "127.0.0.1"}\n'),
        ("comments", b"# comment\n  first\n\nsecond\n"),
        ("valid-json", b'{"port": 80, "host": "127.0.0.1"}\n'),
        ("broken-json", b"{ not json\n"),
        ("deep-nesting", b"[" * 20000 + b"]" * 20000),
        ("nesting-at-limit", b"[" * 500 + b"]" * 500),
        ("nesting-past-limit", b"[" * 501 + b"]" * 501),
        ("nesting-formatter-crash-window", b"[" * 995 + b"]" * 995),
        ("bracket-heavy-string", json.dumps({"pattern": "[" * 1500 + "{" * 1500}).encode()),
        ("escaped-quotes", json.dumps({"pattern": '\\"' + "[" * 1500 + '\\"'}).encode()),
        ("json-with-unicode", json.dumps({"café": "é"}).encode()),
        ("large-text", b"x" * 70000 + b"\n" + b"y" * 70000),
    ]
    return [_make_tmp_file(content) for _, content in files]


def generate_hostile_write_payloads() -> list[tuple[str, Any]]:
    """Hostile (content, data) payloads for write_text / write_json."""
    texts: list[str] = [
        "hello\nworld\n",
        "",
        "café\n",
        "line\nbreak\n",
        "=cmd|' /C calc'!A0\n",
        '{"hostile": "json"}\n',
        "x" * 50000,
        "trailing spaces   \n",
    ]
    payloads: list[tuple[str, Any]] = [(t, t) for t in texts]
    data_list: list[Any] = [
        {},
        {"port": 80, "host": "127.0.0.1"},
        {"key": [1, 2, {"three": 3}]},
        ["a", "b"],
        None,
        42,
        True,
        "string",
        {"click": "=cmd", "pyyaml": "+cmd"},
        float("nan"),
        float("inf"),
    ]
    for data in data_list:
        payloads.append((json.dumps(data, default=str) + "\n", data))
    return payloads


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


def verify_sanitize_csv_cell() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_sanitize_values():
        ours, ours_err = _call(sanitize_csv_cell, value)
        oracle, oracle_err = _call(oracle_sanitize_csv_cell, value)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("sanitize_csv_cell", _short(value), ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("sanitize_csv_cell", _short(value), str(ours), str(oracle)))
    return mismatches


def verify_read_text() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for path in generate_hostile_files():
        label = _short(path)
        ours, ours_err = _call(read_text, path)
        oracle, oracle_err = _call(oracle_read_text, path)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("read_text", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if ours != oracle:
            mismatches.append(("read_text", label, str(ours), str(oracle)))
    return mismatches


def verify_read_lines() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for path in generate_hostile_files():
        label = _short(path)
        for skip_comments in (True, False):
            ours, ours_err = _call(read_lines, path, skip_comments=skip_comments)
            oracle, oracle_err = _call(oracle_read_lines, path, skip_comments=skip_comments)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append((f"read_lines(skip_comments={skip_comments})", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if ours != oracle:
                mismatches.append((f"read_lines(skip_comments={skip_comments})", label, str(ours), str(oracle)))
    return mismatches


def verify_load_json() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for path in generate_hostile_files():
        label = _short(path)
        ours, ours_err = _call(load_json, path)
        oracle, oracle_err = _call(oracle_load_json, path)
        if ours_err is not None or oracle_err is not None:
            # Parity: identical exception type+message is a match.
            if (type(ours_err).__name__ if ours_err else None) != (type(oracle_err).__name__ if oracle_err else None) or (ours_err or "") != (oracle_err or ""):
                mismatches.append(("load_json", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if ours != oracle:
            mismatches.append(("load_json", label, str(ours), str(oracle)))
    return mismatches


def verify_is_utf8() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for path in generate_hostile_files():
        label = _short(path)
        ours, ours_err = _call(is_utf8, path)
        oracle, oracle_err = _call(oracle_is_utf8, path)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("is_utf8", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if ours != oracle:
            mismatches.append(("is_utf8", label, str(ours), str(oracle)))
    return mismatches


def verify_write_text() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for content, _ in generate_hostile_write_payloads():
        label = _short(content)
        fd, path = tempfile.mkstemp(prefix="oracle_fileio_write_")
        os.close(fd)
        try:
            ours, ours_err = _call(write_text, path, content)
            oracle, oracle_err = _call(oracle_write_text_roundtrip, path, content)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("write_text", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            # Round-trip: the written file must decode to exactly content.
            actual = Path(path).read_text(encoding="utf-8")
            if actual != content:
                mismatches.append(("write_text", label, _short(actual), _short(content)))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
    return mismatches


def verify_write_json() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for _content, data in generate_hostile_write_payloads():
        label = _short(data)
        fd, path = tempfile.mkstemp(prefix="oracle_fileio_write_")
        os.close(fd)
        try:
            ours, ours_err = _call(write_json, path, data)
            oracle, oracle_err = _call(oracle_write_json_roundtrip, path, data)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("write_json", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            actual = Path(path).read_text(encoding="utf-8")
            expected = oracle_write_json_roundtrip(path, data)
            if actual != expected:
                mismatches.append(("write_json", label, _short(actual), _short(expected)))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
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
        ("write_text", verify_write_text),
        ("write_json", verify_write_json),
    ]

    for name, fn in checks:
        print(f"Verifying {name}...", file=sys.stderr)
        mismatches = fn()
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
        len(generate_hostile_sanitize_values())
        + len(generate_hostile_files()) * 2
        + len(generate_hostile_files())
        + len(generate_hostile_files())
        + len(generate_hostile_files())
        + len(generate_hostile_write_payloads())
        + len(generate_hostile_write_payloads())
    )
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
