# Next task

## This session (Sat Dec 05 2026 — oracle-verify headers pure helpers)

### What changed
- Added `oracle_verify_headers.py`: independent oracle for `ethscan.headers` pure helpers (`format_headers_report_json`, `format_headers_report_markdown`, `format_headers_report_csv`) over a hostile matrix (601 cases × 3 formatters = 1,803 checks). No source or test changes.
- The oracle re-implements the contract from scratch (stdlib `json`/`csv`/`io`, independent `sanitize_csv_cell`) and compares outputs exactly, including synchronized exception behavior.

### Verified first-hand
- `python oracle_verify_headers.py` → cases=1803 mismatches=0, ALL VERIFICATIONS PASSED.
- `python -m pytest tests/test_headers.py -q` → 31 passed.
- `python -m mypy ethscan/headers.py` → Success: no issues found.
- `python -m ruff check ethscan/headers.py oracle_verify_headers.py` → All checks passed.
- `python check_readme.py` → 54 commands, 0 drift.
- `git status` → clean except new `oracle_verify_headers.py`.

### Precise next task
- **None critical pending.** Repo is fully green. If future work is needed, pick a NEW module that still lacks an oracle and has non-trivial pure logic not already locked by a `*_property.py` test (only change source if a concrete mismatch is reproduced), write an independent stdlib oracle over a hostile matrix, then rerun the focused check plus the full gate (pytest/coverage/mypy/ruff/check_readme). Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes). Do not fabricate work or repeat verification-only sessions as progress.

(End of file)
