# Handoff

## Prior session (Sat Dec 05 2026 — oracle-verify stale pure helpers)

### What changed
- Added `oracle_verify_stale.py` (standalone regression script for `ethscan.stale` pure helpers):
  - `_normalize_records` — hostile A/AAAA/stale_reasons value coercion
  - `format_stale_report_json` — JSON report serialization (`default=str`)
  - `format_stale_report_markdown` — Markdown report with stale/results table sections
  - `format_stale_report_csv` — CSV report (sanitizing cells for CWE-1236 formula injection via `SanitizingCSVWriter`)
- The oracle re-implements the same specification using only stdlib (`json`, `csv`, `io`, `random`), including an independent `sanitize_csv_cell`, then compares outputs exactly over a hostile matrix. No source or test changes.
- Note: an earlier oracle bug used `reasons_str` for the "All Results" markdown table's last column; the implementation correctly uses `Yes`/`No` from `stale` there (the "Stale Records" table uses `reasons_str`). Oracle fixed, no source change needed.

### What was actually verified (evidence, this session)
- `python oracle_verify_stale.py` → **0 mismatches** over hostile matrix (15,437 checks: `_normalize_records` hostile values + 3 formatters × hostile report dicts including non-dict top-level data, None/non-list/non-dict entries, hostile record fields, formula-injection cells, and 3000 randomized reports). Non-vacuous: all code paths exercised.
- `python -m pytest tests/test_stale.py -q` → 50 passed.
- `python -m mypy oracle_verify_stale.py` → Success: no issues.
- `python -m ruff check oracle_verify_stale.py` → All checks passed.
- Full gate: `python -m pytest -q` → **62572 passed, 147 skipped, 0 failed**.
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → **TOTAL 100% (16318 stmts, 6190 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift both directions.
- `git status` → clean except new `oracle_verify_stale.py`.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.

### Approaches already failed / exhausted (do not repeat)
- (See prior HANDOFF_NEXT entries — formatter crash hunts, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track all exhausted.)
- `stale` formatter hostile sweep: complete, 0 mismatches; no further hardening needed on this module.
- Modules with no oracle script but requiring network I/O (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`) are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Precise next task
- **None critical pending.** Repo is fully green. If future work is needed, pick a NEW module that still lacks an oracle and has non-trivial pure logic not already locked by a `*_property.py` test (prime candidate: `ethscan/version.py` formatters — no `oracle_verify_version.py`, no `test_version_*_property.py`, pure stdlib-logic formatters), write an independent stdlib oracle over a hostile matrix, then rerun the focused check plus the full gate (pytest/coverage/mypy/ruff/check_readme). Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually.

(End of file)
