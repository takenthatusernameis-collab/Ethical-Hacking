#!/usr/bin/env python3
"""Independent oracle verification for ethscan.cve pure helpers.

Functions verified:
- _is_cache_valid
- _extract_cve_summary

Runs silently on success; exits non-zero on any mismatch.
"""

from __future__ import annotations

import math
import random
import time
import sys
from typing import Any

from ethscan.cve import (
    _exceeds_max_fetch_depth,
    _extract_cve_summary,
    _is_cache_valid,
)

random.seed(20261205)

mismatches = 0


def oracle_is_cache_valid(entry: object, ttl: int = 3600) -> bool:
    if not isinstance(entry, dict) or "timestamp" not in entry:
        return False
    try:
        timestamp = float(entry["timestamp"])  # type: ignore[index]
    except (TypeError, ValueError):
        return False
    if not math.isfinite(timestamp):
        return False
    return (time.time() - timestamp) < ttl


def oracle_extract_cve_summary(cve_data: object) -> dict[str, Any]:
    if not isinstance(cve_data, dict):
        return {}
    vulns_raw = cve_data.get("vulnerabilities")
    vulns = vulns_raw if isinstance(vulns_raw, list) else []
    if not vulns:
        return {}
    first = vulns[0]
    if not isinstance(first, dict):
        return {}
    cve_raw = first.get("cve")
    cve = cve_raw if isinstance(cve_raw, dict) else {}
    if not cve:  # type: ignore[truthy-bool]
        return {}

    cve_id = cve.get("id") or ""
    descriptions_raw = cve.get("descriptions")
    descriptions = descriptions_raw if isinstance(descriptions_raw, list) else []
    description = ""
    for entry in descriptions:
        if isinstance(entry, dict) and entry.get("lang") == "en":
            description = entry.get("value") or ""
            break
    if not description and descriptions and isinstance(descriptions[0], dict):
        description = descriptions[0].get("value") or ""

    metrics_raw = cve.get("metrics")
    metrics = metrics_raw if isinstance(metrics_raw, dict) else {}
    cvss: dict[str, Any] = {}
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        entries_raw = metrics.get(key)
        entries = entries_raw if isinstance(entries_raw, list) else []
        if entries and isinstance(entries[0], dict):
            cvss_raw = entries[0].get("cvssData")
            cvss = cvss_raw if isinstance(cvss_raw, dict) else {}  # type: ignore[assignment]
            break

    severity_raw = cvss.get("baseSeverity")
    severity = str(severity_raw).upper() if severity_raw else None
    score = cvss.get("baseScore")
    published = cve.get("published") or ""
    last_modified = cve.get("lastModified") or ""

    references_raw = cve.get("references")
    references = [
        r.get("url")
        for r in (references_raw if isinstance(references_raw, list) else [])
        if isinstance(r, dict) and r.get("url")
    ]

    return {
        "id": cve_id,
        "description": description,
        "severity": severity,
        "score": score,
        "published": published,
        "last_modified": last_modified,
        "references": references,
    }


def oracle_exceeds_max_fetch_depth(value: object) -> bool:
    """Independent re-implementation of ethscan.cve._exceeds_max_fetch_depth.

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


def gen_inputs() -> tuple[list[object], list[object]]:
    cases: list[object] = []
    for _ in range(2000):
        cases.append(None)
        cases.append(random.choice([{}, {"vulnerabilities": []}, {"vulnerabilities": "x"}, 42, "str", [1, 2]]))
    # random nested dicts
    for _ in range(3000):
        d: dict[str, Any] = {}
        if random.random() < 0.5:
            d["vulnerabilities"] = []
            if random.random() < 0.5:
                d["vulnerabilities"].append(random.choice([None, 5, {}, {"cve": None}, {"cve": {"id": "CVE-2020-1", "descriptions": [{"lang": "en", "value": "desc"}], "metrics": {"cvssMetricV31": [{"cvssData": {"baseSeverity": "high", "baseScore": 7.5}}]}, "published": "p", "lastModified": "m", "references": [{"url": "http://x"}]}}]))
        cases.append(d)
    # cache valid entries
    cache_cases: list[object] = []
    for _ in range(2000):
        cache_cases.append(random.choice([None, 42, "s", {}, {"timestamp": None}, {"timestamp": "abc"}, {"timestamp": float("nan")}, {"timestamp": float("inf")}, {"timestamp": time.time() - 10}, {"timestamp": time.time() + 100000}]))
    return cases, cache_cases


def main() -> int:
    global mismatches
    cases, cache_cases = gen_inputs()

    for c in cases:
        a = _extract_cve_summary(c)
        b = oracle_extract_cve_summary(c)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print("MISMATCH extract:", repr(c)[:200], "impl=", a, "oracle=", b)

    for e in cache_cases:
        ttl = random.choice([1, 10, 3600])
        ra = _is_cache_valid(e, ttl)
        rb = oracle_is_cache_valid(e, ttl)
        if ra != rb:
            mismatches += 1
            if mismatches <= 5:
                print("MISMATCH cache:", repr(e), "ttl", ttl, "impl=", ra, "oracle=", rb)

    # fetch depth guard: shallow accepted, 500-deep and 2000-deep rejected
    def deep_lists(n: int) -> list:
        root: list = []
        cur: list = root
        for _ in range(n - 1):
            nxt: list = []
            cur.append(nxt)
            cur = nxt
        return root

    depth_cases: list[object] = [
        {},
        {"vulnerabilities": []},
        {"vulnerabilities": [{"cve": {"id": "CVE-X"}}]},
        {"cve": deep_lists(499)},
        deep_lists(499),
        {"cve": deep_lists(500)},
        deep_lists(500),
        {"cve": deep_lists(2000)},
        deep_lists(2000),
        "string",
        42,
        None,
    ]
    for cd in depth_cases:
        ra = _exceeds_max_fetch_depth(cd)  # type: ignore[arg-type]
        rb = oracle_exceeds_max_fetch_depth(cd)
        if ra != rb:
            mismatches += 1
            if mismatches <= 5:
                print("MISMATCH fetch depth:", repr(cd)[:120], "impl=", ra, "oracle=", rb)

    if mismatches:
        print(f"FAIL: {mismatches} mismatches")
        return 1
    print("ALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
