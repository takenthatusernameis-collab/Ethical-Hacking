#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

Functions verified:
- sanitize_csv_cell (CWE-1236)
- read_text
- read_lines
- load_json
- is_utf8

File-reading helpers are exercised via tmp files.
"""

from __future__ import annotations

import random
import sys
import tempfile
from pathlib import Path
from typing import Any

from ethscan.fileio import is_utf8, load_json, read_lines, read_text, sanitize_csv_cell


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


TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
rng = random.Random(20261205)

mismatches = 0
total = 0


def check(name: str, actual: Any, expected: Any) -> None:
    global mismatches, total
    total += 1
    if actual != expected:
        mismatches += 1
        if mismatches <= 20:
            print(f"MISMATCH {name}: actual={actual!r} expected={expected!r}")


# sanitize_csv_cell hostile matrix
vals: list[Any] = [None, 0, 1, -1, 1.5, True, False, [], {}, b"abc", ""]
for v in vals:
    check("sanitize_csv_cell", sanitize_csv_cell(v), oracle_sanitize_csv_cell(v))

for _ in range(5000):
    trigger = rng.choice(TRIGGERS)
    tail_len = rng.randint(0, 20)
    tail = "".join(rng.choice("abcXYZ0123 .,!?") for _ in range(tail_len))
    v = trigger + tail
    check("sanitize_csv_cell", sanitize_csv_cell(v), oracle_sanitize_csv_cell(v))

for _ in range(5000):
    v = "".join(rng.choice("abcXYZ0123 .,!?") for _ in range(rng.randint(1, 20)))
    check("sanitize_csv_cell", sanitize_csv_cell(v), oracle_sanitize_csv_cell(v))

# file helpers
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "t.txt"
    # utf8 valid
    p.write_text("hello\n# comment\n\nworld  \n", encoding="utf-8")
    check("read_text", read_text(p), "hello\n# comment\n\nworld  \n")
    check("read_lines", read_lines(p), ["hello", "world"])
    check("read_lines_nocomment", read_lines(p, skip_comments=False), ["hello", "# comment", "world"])
    check("is_utf8_true", is_utf8(p), True)
    # invalid utf8
    p2 = Path(d) / "bad.txt"
    p2.write_bytes(b"hello \xff world")
    check("read_text_replace", read_text(p2), "hello \ufffd world")
    check("is_utf8_false", is_utf8(p2), False)
    # json
    p3 = Path(d) / "j.json"
    p3.write_text('{"a": [1,2,3], "b": "x"}', encoding="utf-8")
    check("load_json", load_json(p3), {"a": [1, 2, 3], "b": "x"})
    # deep nesting
    deep = "[" * 1001 + "]" * 1001
    p4 = Path(d) / "deep.json"
    p4.write_text(deep, encoding="utf-8")
    try:
        load_json(p4)
        check("deep_json_raises", "no-raise", "raised")
    except ValueError:
        check("deep_json_raises", "raised", "raised")
    # missing file
    try:
        read_text(Path(d) / "nope.txt")
        check("missing_raises", "no-raise", "raised")
    except OSError:
        check("missing_raises", "raised", "raised")

if mismatches:
    print(f"\n=== {mismatches} MISMATCHES out of {total} checks ===", file=sys.stderr)
    sys.exit(1)
print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
sys.exit(0)
