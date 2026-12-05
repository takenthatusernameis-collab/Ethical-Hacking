#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

Verifies:
- sanitize_csv_cell (CWE-1236 formula-injection sanitizer — security-relevant)
- read_text / read_lines / load_json / is_utf8 (via temporary files)

The script runs silently on success, prints mismatches on failure, and exits
non-zero if any mismatch is found.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any

from ethscan.fileio import (
    is_utf8,
    load_json,
    read_lines,
    read_text,
    sanitize_csv_cell,
)


def oracle_sanitize_csv_cell(value: object) -> object:
    if not isinstance(value, str) or not value:
        return value
    if value[0] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


mismatches = 0


def check(label: str, actual: Any, expected: Any) -> None:
    global mismatches
    if actual != expected:
        mismatches += 1
        if mismatches <= 20:
            print(f"MISMATCH {label}: actual={actual!r} expected={expected!r}")


# --- sanitize_csv_cell hostile matrix ---
hostile_values = [
    "",
    "hello",
    "=cmd",
    "+1",
    "-1",
    "@sum",
    "\tfoo",
    "\rfoo",
    "-1.5",
    "+2",
    "3.14",
    42,
    None,
    True,
    ["a", "b"],
    {"k": "v"},
    "=HYPERLINK(\"x\")",
    "normal text",
    "-",
    "+",
    "=",
    "@",
    "\t",
    "\r",
]
for v in hostile_values:
    check("sanitize_csv_cell", sanitize_csv_cell(v), oracle_sanitize_csv_cell(v))

# randomized strings
import random

rng = random.Random(12345)
for _ in range(2000):
    n = rng.randint(0, 12)
    s = "".join(chr(rng.choice([9, 13, 32] + list(range(33, 127)))) for _ in range(n))
    check("sanitize_csv_cell_rand", sanitize_csv_cell(s), oracle_sanitize_csv_cell(s))
    # non-str
    for val in (rng.randint(-5, 5), rng.random(), None, rng.choice([True, False])):
        check("sanitize_csv_cell_nonstr", sanitize_csv_cell(val), oracle_sanitize_csv_cell(val))


# --- file reading helpers via tmp files ---
def tmp_file(content: bytes) -> str:
    fd, path = tempfile.mkstemp()
    os.close(fd)
    with open(path, "wb") as f:
        f.write(content)
    return path


cases = [
    b"hello\nworld\n",
    b"# comment\nline\n",
    b"caf\xc3\xa9\n",
    b"bad \xff byte\n",
    b"",
    b'{"a": 1, "b": [2,3]}',
    b"{not json}",
    b'{"x": ' + b"[" * 1001 + b"]" * 1001 + b"}",
]
for content in cases:
    p = tmp_file(content)
    # read_text
    expected_text = content.decode("utf-8", errors="replace")
    check("read_text", read_text(p), expected_text)
    # read_lines default
    lines = [ln for ln in expected_text.split("\n")]
    exp_lines = []
    for raw in lines:
        st = raw.strip()
        if not st:
            continue
        if st.startswith("#"):
            continue
        exp_lines.append(st)
    check("read_lines", read_lines(p), exp_lines)
    check("read_lines_nocomment", read_lines(p, skip_comments=False),
          [raw.strip() for raw in expected_text.split("\n") if raw.strip()])
    # is_utf8
    try:
        content.decode("utf-8")
        exp_utf8 = True
    except UnicodeDecodeError:
        exp_utf8 = False
    check("is_utf8", is_utf8(p), exp_utf8)
    # load_json
    if True:
        try:
            obj = json.loads(expected_text)
            # depth guard
            depth = 0
            maxd = 0
            in_str = False
            esc = False
            for ch in expected_text:
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch in "[{":
                    depth += 1
                    if depth > maxd:
                        maxd = depth
                elif ch in "]}":
                    if depth > 0:
                        depth -= 1
            if maxd > 1000:
                raise ValueError("too deep")
            exp_json = obj
            json_ok = True
        except (ValueError, json.JSONDecodeError, RecursionError):
            json_ok = False
            exp_json = None
        if json_ok:
            try:
                actual_json = load_json(p)
                check("load_json", actual_json, exp_json)
            except (OSError, RecursionError) as e:
                check("load_json_exc", str(e), "NO_EXCEPTION")
        else:
            try:
                load_json(p)
                check("load_json_noexc", "noexc", "exc")
            except ValueError:
                pass
            except (OSError, RecursionError) as e:
                check("load_json_wrongexc", type(e).__name__, "ValueError")
    os.unlink(p)

print(f"mismatches={mismatches}")
raise SystemExit(0 if mismatches == 0 else 1)
