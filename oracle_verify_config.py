#!/usr/bin/env python3
"""Independent oracle verification for ethscan.config pure helpers."""
from __future__ import annotations

import sys

from ethscan.config import (
    _merge,
    _normalize_format_key,
    config_path_string,
    validate_config,
    format_config_report_json,
    format_config_report_markdown,
    format_config_report_csv,
)

MISMATCHES = 0


def check(label, actual, expected):
    global MISMATCHES
    if actual != expected:
        MISMATCHES += 1
        print(f"MISMATCH [{label}]: actual={actual!r} expected={expected!r}")


# _merge
check("merge basic", _merge({"a": 1}, {"b": 2}), {"a": 1, "b": 2})
check("merge override", _merge({"a": 1}, {"a": 2}), {"a": 2})
check("merge empty", _merge({}, {}), {})

# _normalize_format_key
check("nfk no format", _normalize_format_key({"timeout": 5}), {"timeout": 5})
check("nfk format", _normalize_format_key({"format": "json"}), {"fmt": "json"})
check("nfk non-dict", _normalize_format_key(5), 5)  # type: ignore[arg-type]
check("nfk no clobber", _normalize_format_key({"format": "json", "fmt": "md"}), {"fmt": "md"})

# config_path_string
check("cps str", config_path_string({"_path": "/x"}), "/x")
check("cps none", config_path_string({}), None)
check("cps nonstr", config_path_string({"_path": 5}), None)

# validate_config
check("vc parse error", validate_config({"_parse_error": "bad"}), ["bad"])
check("vc valid", validate_config({"defaults": {}, "commands": {}}), [])
check("vc defaults not mapping", validate_config({"defaults": 5}), ["'defaults' must be a mapping"])
check("vc commands not mapping", validate_config({"commands": 5}), ["'commands' must be a mapping"])
cfg = {"commands": {"scan": {"timeot": 1}}, "defaults": {"x": 1}}
wo = validate_config(cfg, known_commands=["scan"], known_options={"scan": {"timeout"}})
# formatters basic
j = format_config_report_json({"_path": "/x", "defaults": {"timeout": 5}, "commands": {}}, ["w"])
check("json contains", '"config_file": "/x"' in j, True)
md = format_config_report_markdown({"defaults": {"timeout": 5}, "commands": {}}, ["w"])
check("md contains", "timeout" in md, True)
csvv = format_config_report_csv({"defaults": {"timeout": 5}, "commands": {}})
check("csv contains", "defaults,timeout,5" in csvv, True)

if MISMATCHES:
    print(f"FAIL: {MISMATCHES} mismatches")
    sys.exit(1)
print("ALL VERIFICATIONS PASSED")
sys.exit(0)
