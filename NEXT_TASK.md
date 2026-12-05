# Next task

## This session (Sat Dec 05 2026 — oracle-verify stale pure helpers)

### What changed
- Added `oracle_verify_stale.py`: independent oracle for `ethscan.stale` pure helpers (`_normalize_records`, `format_stale_report_json`, `format_stale_report_markdown`, `format_stale_report_csv`) over a hostile matrix (15,437 checks). No source or test changes.
- The oracle re-implements the contract from scratch (stdlib `json`/`csv`/`io`, independent `sanitize_csv_cell`) and compares outputs exactly, including synchronized exception behavior.

### Verified first-hand
- `python oracle_verify_stale.py` → checks=15437 mismatches=0, ALL VERIFICATIONS PASSED.
- `python -m pytest tests/test_stale.py -q` → 50 passed.
- `python -m mypy oracle_verify_stale.py` → Success: no issues found.
- `python -m ruff check oracle_verify_stale.py` → All checks passed.
- Full gate: `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed.
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift both directions.
- `git status` → clean except new `oracle_verify_stale.py`.

### Precise next task
- **None critical pending.** Repo is fully green. If future work is needed, pick a NEW module that still lacks an oracle and has non-trivial pure logic not already locked by a `*_property.py` test (only change source if a concrete mismatch is reproduced), write an independent stdlib oracle over a hostile matrix, then rerun the focused check plus the full gate (pytest/coverage/mypy/ruff/check_readme). Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes). Do not fabricate work or repeat verification-only sessions as progress.

(End of file)
