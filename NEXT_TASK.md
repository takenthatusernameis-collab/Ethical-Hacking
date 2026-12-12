# Next Task

## Current State
Repository fully green and independently re-verified (Sat Dec 12 2026):
- `pytest -q` (under branch coverage) → 70230 passed, 147 skipped, 0 failed; coverage TOTAL 100% (16458 stmts, 6254 branches)
- `mypy ethscan/ tests/` → Success: no issues in 375 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- Working tree clean apart from this session's 4 intended files (+ handoff docs); no TODO/FIXME/XXX/HACK in `ethscan/`; every real module has a matching test file.

## Completed this session
- Reproduced (YAML non-finite source missed by the Dec 11 `json.load`-only audit) and fixed non-strict JSON from `ethscan config --format json`: YAML `.inf`/`.nan`/`-.inf` values (or `--set ...=1e999`) were dumped as bare `Infinity`/`NaN` tokens. `format_config_report_json` now sanitizes with `ethscan.fileio._sanitize_nonfinite`. Also fixed `TypeError` on non-list `warnings` in the config Markdown formatter (both formatters now render only list/tuple warnings), and updated the `oracle_verify_config.py` mirrors. +3 regression tests (strict-JSON formatter, hostile warnings, CLI YAML). Valid-input output unchanged; mutation check confirms the tests are non-vacuous.

## Next task
None pending — no queued assignment remains and no reproduced gap is known. Per standing constraints, only start a new change with a reproduced concrete gap (input → wrong output or focused failing check) from a NEW angle first; do not re-probe closed sweeps (formatter top-level/nested hostile, numeric format-spec/timestamp, strict-JSON via `json.load` and YAML config sources, mixed-key `sorted()`) unchanged. When a formatter's intended behavior changes, mirror it in the matching `oracle_verify_*.py` in the same change. Probed and intentionally left: `passwords.format_audit_report_json` non-finite tokens under direct injection (no CLI-reachable source, cf. osdetect precedent). Do not batch snmp (explicit dotted-only contract). `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
