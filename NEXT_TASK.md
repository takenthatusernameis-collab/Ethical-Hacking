# Next Task

## Current State
Repository fully green and independently re-verified (Sat Dec 12 2026):
- `pytest -q` (under branch coverage) → 70240 passed, 147 skipped, 0 failed; coverage TOTAL 100% (16472 stmts, 6264 branches)
- `mypy ethscan/ tests/` → Success: no issues in 375 source files
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_jwt.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- Working tree clean apart from this session's 4 intended files (+ handoff docs); no TODO/FIXME/XXX/HACK in `ethscan/`; every real module has a matching test file.

## Completed this session
- Reproduced and fixed the JWT deep-nesting formatter crash: a payload nested ~2000 deep parses (C scanner accepts it) but `format_jwt_report_json`/`format_jwt_report_markdown` raised `RecursionError` (CLI exit 1; CSV exit 0; measured CLI threshold ~990 lists, so a fileio-style 1000 guard would not have sufficed). `ethscan/jwt.py:_decode_json_segment` now rejects segments deeper than `MAX_SEGMENT_DEPTH = 500` via iterative `_exceeds_max_segment_depth` (post-parse structural depth; brackets in strings don't count), returning `None` like invalid JSON. `oracle_verify_jwt.py` mirrored. +5 regression tests (unit + CLI); mutation check confirms non-vacuous. Valid-token output unchanged.

## Next task
Probe/fix the same deep-nesting class in the network JSON fetchers, starting with cert (already reproduced): a fake-`urlopen` 2000-deep CT entry flows verbatim through `ethscan/cert.py:_fetch_cert_data` into `entries`/`cert_data` (and the on-disk cache), then `format_cert_report_json` raises `RecursionError`; reachable via a hostile/custom CT API (`--api-url`). Probe `ethscan/geo.py:_fetch_geo_data` and `ethscan/cve.py:_fetch_cve_data` the same way (fake `urlopen`, ~2000-deep body; check result and cache-write paths). For each fetcher that reproduces, apply the smallest iterative depth rejection at the fetcher (unreadable → existing `None` path, cf. jwt), mirror it in its `oracle_verify_*.py`, add unit (+CLI if reachable) tests, and rerun focused tests then the full gate. One module per change where practical. When a parser's intended behavior changes, mirror it in the matching `oracle_verify_*.py` in the same change. Probed and intentionally left: direct hand-built deep dicts to formatters (no untrusted-text source; cf. jwt parser fix); `passwords.format_audit_report_json` non-finite tokens under direct injection (no CLI-reachable source); `_parse_set_value` deep nesting (already exit 2, file intact). Do not batch snmp (explicit dotted-only contract). `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
