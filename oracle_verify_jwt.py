#!/usr/bin/env python3
"""Independent oracle verification for ethscan.jwt pure helpers.

Stdlib only.
"""

from __future__ import annotations

import base64
import json
import math
import random
import string
import sys
import time

from ethscan.jwt import (
    _b64url_decode,
    _decode_json_segment,
    _escape,
    _format_timestamp,
    _format_value,
    _is_numeric_claim,
    parse_jwt,
)


def oracle_b64url_decode(segment: str) -> bytes | None:
    if not segment:
        return None
    padded = segment + "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(padded)
    except (ValueError, TypeError):
        return None


def oracle_exceeds_max_segment_depth(value: object) -> bool:
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > 500:
            return True
        if isinstance(item, dict):
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)
    return False


def oracle_decode_json_segment(segment: str) -> dict[str, object] | None:
    raw = oracle_b64url_decode(segment)
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or oracle_exceeds_max_segment_depth(data):
        return None
    return data


def oracle_is_numeric_claim(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def oracle_format_timestamp(timestamp: float) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))
    except (OverflowError, OSError, ValueError):
        return f"<out-of-range ({timestamp})>"


def oracle_escape(value: str) -> str:
    return value.replace("|", "\\|")


def oracle_format_value(value: object) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return str(value)


def main() -> int:
    # _b64url_decode
    mism = 0
    cases = ["", "aGVsbG8", "aGVsbG8gd29ybGQ", "!!!", "YWJj", "YWJjZA==".rstrip("=")]
    # random hostile
    rng = random.Random(0)
    for _ in range(2000):
        n = rng.randint(0, 40)
        seg = "".join(rng.choice(string.ascii_letters + string.digits + "-_") for _ in range(n))
        cases.append(seg)
    for seg in cases:
        got = _b64url_decode(seg)  # type: ignore[assignment]
        exp = oracle_b64url_decode(seg)  # type: ignore[assignment]
        if got != exp:
            mism += 1
            if mism < 10:
                print("b64url mismatch:", repr(seg), got, exp)
    print(f"_b64url_decode: {len(cases)} cases, {mism} mismatches")

    # _decode_json_segment
    mism2 = 0
    # Build base64url segments from raw json strings
    segs = []
    for js in ['{"a":1}', '{"x":"y"}', '[]', '42', '"str"', '{bad', '']:
        segs.append(base64.urlsafe_b64encode(js.encode()).rstrip(b"=").decode())
    segs.append("")
    segs.append("!!!!")
    segs.append(base64.urlsafe_b64encode(b'{"x":' + b"[" * 10 + b"]" * 10 + b"}").rstrip(b"=").decode())
    segs.append(base64.urlsafe_b64encode(b'{"x":' + b"[" * 2000 + b"]" * 2000 + b"}").rstrip(b"=").decode())
    for seg in segs:
        got = _decode_json_segment(seg)  # type: ignore[assignment]
        exp = oracle_decode_json_segment(seg)  # type: ignore[assignment]
        if got != exp:
            mism2 += 1
            if mism2 < 10:
                print("jsonseg mismatch:", repr(seg), got, exp)
    print(f"_decode_json_segment: {len(segs)} cases, {mism2} mismatches")

    # parse_jwt
    mism3 = 0
    tokens = [
        "a.b",
        "a.b.c",
        "a.b.c.d",
        "",
        "x.y.z",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig",
    ]
    for t in tokens:
        got = parse_jwt(t)  # type: ignore[assignment]
        # oracle reimpl
        t2 = t.strip()
        parts = t2.split(".")
        if len(parts) not in (2, 3):
            exp = {"valid_structure": False, "parts": len(parts), "header": None, "payload": None, "has_signature": False}  # type: ignore[assignment]
        else:
            exp = {  # type: ignore[assignment]
                "valid_structure": True,
                "parts": len(parts),
                "header": oracle_decode_json_segment(parts[0]),
                "payload": oracle_decode_json_segment(parts[1]),
                "has_signature": bool(parts[2]) if len(parts) == 3 else False,
            }
        if got != exp:
            mism3 += 1
            if mism3 < 10:
                print("parse_jwt mismatch:", repr(t), got, exp)
    print(f"parse_jwt: {len(tokens)} cases, {mism3} mismatches")

    # _is_numeric_claim
    mism4 = 0
    vals = [True, False, 1, 0, 1.0, float("nan"), float("inf"), float("-inf"), "1", None, 1.5, -3]
    for v in vals:
        got = _is_numeric_claim(v)  # type: ignore[assignment]
        exp = oracle_is_numeric_claim(v)  # type: ignore[assignment]
        if got != exp:
            mism4 += 1
            print("numeric mismatch:", v, got, exp)
    print(f"_is_numeric_claim: {len(vals)} cases, {mism4} mismatches")

    # _format_timestamp
    mism5 = 0
    ts_cases = [0.0, 1.0, 1e9, 1e30, float("nan"), float("inf"), -1.0]
    for ts in ts_cases:
        got = _format_timestamp(ts)  # type: ignore[assignment]
        exp = oracle_format_timestamp(ts)  # type: ignore[assignment]
        if got != exp:
            mism5 += 1
            print("ts mismatch:", ts, got, exp)
    print(f"_format_timestamp: {len(ts_cases)} cases, {mism5} mismatches")

    # _escape
    mism6 = 0
    for s in ["a|b", "no pipe", "", "||"]:
        if _escape(s) != oracle_escape(s):
            mism6 += 1
    print(f"_escape: {mism6} mismatches")

    # _format_value
    mism7 = 0
    fv_cases = [{"a": 1}, [1, 2], "str", 5, None]
    for v in fv_cases:
        if _format_value(v) != oracle_format_value(v):
            mism7 += 1
    print(f"_format_value: {mism7} mismatches")

    total = mism + mism2 + mism3 + mism4 + mism5 + mism6 + mism7
    if total:
        print(f"TOTAL MISMATCHES: {total}")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
