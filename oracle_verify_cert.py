"""Independent oracle for ethscan.cert pure helpers."""
import math
import random
import sys
import time
from urllib.parse import urlparse

from ethscan.cert import (
    _exceeds_max_fetch_depth,
    _normalize_target,
    _is_cache_valid,
    _extract_subdomains,
)
from ethscan.target import TargetSpecError


def o_normalize_target(target: str) -> str:
    s = target.strip()
    if "://" not in s:
        s = "https://" + s
    parsed = urlparse(s)
    host = (parsed.hostname or "").lower()
    if not host:
        raise TargetSpecError(f"no host {target!r}")
    return host


def o_is_cache_valid(entry: object, ttl: int = 3600) -> bool:
    if not isinstance(entry, dict) or "timestamp" not in entry:
        return False
    try:
        timestamp = float(entry["timestamp"])
    except (TypeError, ValueError):
        return False
    if not math.isfinite(timestamp):
        return False
    return (time.time() - timestamp) < ttl


def o_extract_subdomains(cert_data: object) -> list[str]:
    names = []
    seen = set()
    entries = cert_data.get("entries") if isinstance(cert_data, dict) else None
    entries = entries or []
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name_value") or entry.get("common_name") or ""
            if not name:
                continue
            for token in str(name).splitlines():
                token = token.strip().lower()
                if token and token not in seen:
                    seen.add(token)
                    names.append(token)
    return sorted(names)


def oracle_exceeds_max_fetch_depth(value: object) -> bool:
    """Independent re-implementation of ethscan.cert._exceeds_max_fetch_depth.

    Iterative over the parsed structure; top-level object is depth 1; True
    when nesting strictly exceeds 500.
    """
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


def main() -> int:
    rng = random.Random(7)
    mism = 0
    cases = 0

    # normalize target
    targets = ["example.com", "  EXAMPLE.COM  ", "https://example.com/path", "http://example.com:8080/",
               "https://[::1]:443/x", "127.0.0.1", "foo.bar.example.org"]
    for t in targets:
        cases += 1
        a = _normalize_target(t)
        b = o_normalize_target(t)
        if a != b:
            mism += 1
            print("MISMATCH normalize", repr(t), a, b)
    # empty -> raises
    for t in ["", "   "]:
        cases += 1
        try:
            _normalize_target(t)
            a_raised = False
        except Exception:  # noqa: BLE001
            a_raised = True
        try:
            o_normalize_target(t)
            b_raised = False
        except Exception:  # noqa: BLE001
            b_raised = True
        if a_raised != b_raised:
            mism += 1
            print("MISMATCH normalize raise", repr(t), a_raised, b_raised)

    # cache valid
    now = time.time()
    cache_cases = [
        ("notdict", 42),
        ({}, None),
        ({"timestamp": now - 10}, 3600),
        ({"timestamp": now - 100000}, 3600),
        ({"timestamp": "abc"}, 3600),
        ({"timestamp": float("inf")}, 3600),
        ({"timestamp": float("nan")}, 3600),
        ({"timestamp": None}, 3600),
        ({"timestamp": now - 10, "x": 1}, 10),
    ]
    for entry, ttl in cache_cases:
        cases += 1
        a = _is_cache_valid(entry, ttl) if ttl is not None else _is_cache_valid(entry)  # type: ignore[assignment, arg-type]
        b = o_is_cache_valid(entry, ttl if ttl is not None else 3600)  # type: ignore[assignment]
        if a != b:
            mism += 1
            print("MISMATCH cache", entry, ttl, a, b)
    # randomized
    for _ in range(5000):
        cases += 1
        if rng.random() < 0.5:
            entry = rng.choice([{}, {"timestamp": rng.choice([time.time()-rng.random()*10000, "x", None, float("inf")])}])
        else:
            entry = "notdict"
        ttl = rng.choice([1, 3600, 0, -5])
        a = _is_cache_valid(entry, ttl)  # type: ignore[assignment, arg-type]
        b = o_is_cache_valid(entry, ttl)  # type: ignore[assignment]
        if a != b:
            mism += 1
            print("MISMATCH cache rand", entry, ttl, a, b)
            if mism > 20:
                break

    # extract subdomains
    hostile = [
        {},
        {"entries": None},
        {"entries": []},
        {"entries": [1, 2, "x", None]},
        {"entries": [{"name_value": "a.example.com"}, {"common_name": "b.example.com"}]},
        {"entries": [{"name_value": "A.com\nB.com\n  C.com  "}]},
        {"entries": [{"name_value": ""}, {"common_name": None}]},
        {"foo": "bar"},
    ]
    for cd in hostile:
        cases += 1
        a = _extract_subdomains(cd)  # type: ignore[assignment, arg-type]
        b = o_extract_subdomains(cd)  # type: ignore[assignment]
        if a != b:
            mism += 1
            print("MISMATCH extract", cd, a, b)

    # randomized extract
    for _ in range(2000):
        cases += 1
        n = rng.randint(0, 6)
        entries: list[object] = []
        for _ in range(n):
            if rng.random() < 0.3:
                entries.append(rng.choice([None, 42, "str", {}]))
            else:
                nv = rng.choice(["", "X.com", "a.com\nb.com", "  c.com  ", None])
                cn = rng.choice(["", "d.com", None])
                entries.append({"name_value": nv, "common_name": cn})
        cd = {"entries": entries} if rng.random() < 0.8 else {}
        a = _extract_subdomains(cd)  # type: ignore[assignment]
        b = o_extract_subdomains(cd)  # type: ignore[assignment]
        if a != b:
            mism += 1
            print("MISMATCH extract rand", cd, a, b)
            if mism > 20:
                break

    # fetch depth guard: shallow accepted, 500-deep and 2000-deep rejected
    def deep_lists(n: int) -> list[object]:
        root: list[object] = []
        cur: list[object] = root
        for _ in range(n - 1):
            nxt: list[object] = []
            cur.append(nxt)
            cur = nxt
        return root

    depth_cases = [
        [],
        {},
        {"entries": [{"name_value": "a.com"}]},
        deep_lists(499),
        {"entries": deep_lists(499)},
        deep_lists(500),
        {"entries": deep_lists(500)},
        deep_lists(2000),
        {"entries": deep_lists(2000)},
        "string",
        42,
        None,
    ]
    for cd in depth_cases:
        cases += 1
        got = _exceeds_max_fetch_depth(cd)
        expected = oracle_exceeds_max_fetch_depth(cd)
        if got != expected:
            mism += 1
            print("MISMATCH fetch depth", repr(cd)[:120], got, expected)
            if mism > 20:
                break

    print(f"cases={cases} mismatches={mism}")
    if mism == 0:
        print("ALL VERIFICATIONS PASSED")
        return 0
    else:
        raise SystemExit(1)


if __name__ == "__main__":
    sys.exit(main())
