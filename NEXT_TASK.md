# Next Task

## Current State
Repository fully green and independently re-verified (Sat Dec 12 2026):
- `pytest -q` (under branch coverage) → 70235 passed, 147 skipped, 0 failed; coverage TOTAL 100% (16458 stmts, 6254 branches)
- `mypy ethscan/ tests/` → Success: no issues in 375 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- Working tree clean apart from this session's 6 intended files (+ handoff docs); no TODO/FIXME/XXX/HACK in `ethscan/`; every real module has a matching test file.

## Completed this session
- Reproduced (new angle: Python's 4300-digit int-to-str limit) and fixed `ValueError: Exceeds the limit (4300 digits)...` tracebacks (exit 1) from integers with >4300 digits in untrusted text. `json.loads`/`yaml.safe_load` raise a plain `ValueError` for such values, which three call sites did not catch: `ethscan/config.py:load_config` (a discovered config with a huge int crashed every command; now an in-band `_parse_error`), `ethscan/config.py:_parse_set_value` (now falls back to the raw string), and `ethscan/jwt.py:_decode_json_segment` (now unreadable-segment, like invalid JSON). Each fix widens the caught type to `ValueError`; `oracle_verify_jwt.py` mirrored. +5 regression tests (unit + CLI, skipped on Python <3.11). Valid-input output unchanged; mutation check confirms the tests are non-vacuous. Other `json.loads` sites verified safe unchanged (`fileio.load_json` → exit 2 usage error; cert/geo/cve already catch `ValueError`).

## Next task
Fix the JWT deep-nesting formatter crash (reproduced, not yet fixed): a payload nesting ~2000 deep (`{"x": [[[...]]]}`) parses successfully, then the JSON/Markdown JWT formatters raise `RecursionError` (CLI exit 1; CSV exits 0). Reproduce with `python -m ethscan jwt --token <2000-deep payload> --format json`, then apply the smallest fix consistent with precedent (e.g. reject over-deep segments in `_decode_json_segment`, cf. `fileio.load_json`'s depth guard), mirror it in `oracle_verify_jwt.py`, add unit + CLI regression tests, and rerun focused tests then the full gate. When a formatter's/parser's intended behavior changes, mirror it in the matching `oracle_verify_*.py` in the same change. Probed and intentionally left: `passwords.format_audit_report_json` non-finite tokens under direct injection (no CLI-reachable source, cf. osdetect precedent); `_parse_set_value` deep nesting (already exit 2, file intact). Do not batch snmp (explicit dotted-only contract). `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
