# Next task

## This session (Sat Dec 05 2026 — oracle-verify version pure helpers)

### What changed
- Added `oracle_verify_version.py`: independent oracle for `ethscan.version` pure helpers (`_as_dict`, `format_version_report_json`, `format_version_report_markdown`, `format_version_report_csv`) over a hostile matrix (10,308 checks). No source or test changes.
- The oracle re-implements the contract from scratch (stdlib `json`/`csv`/`io`, independent `sanitize_csv_cell`) and compares outputs exactly, including exception parity (identical `TypeError` from `json.dumps` on a tuple key is a match).

### Verified first-hand
- `python oracle_verify_version.py` → checks=10308 mismatches=0, ALL VERIFICATIONS PASSED.
- Non-vacuous (reverted mutations): JSON indent 2→4 ⇒ 3240 mismatches; Markdown Git section disabled ⇒ 1383 mismatches; source restored clean; oracle green again.
- `python -m pytest tests/test_version.py -q` → 24 passed.
- `python -m mypy oracle_verify_version.py` → Success: no issues found.
- `python -m ruff check oracle_verify_version.py` → All checks passed.
- Full gate: `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed.
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check .` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift both directions.
- `git status` → clean except new `oracle_verify_version.py`.

### Precise next task
- **One precise next task:** write `oracle_verify_recon.py` — an independent stdlib oracle for `ethscan.recon` pure helpers (`_normalize_domain`, `_markdown_escape`, `_as_dict`, `_as_list`, `format_recon_report_json`, `format_recon_report_markdown`, `format_recon_report_csv`) over a hostile matrix, mirroring `oracle_verify_version.py`. Evidence: no `oracle_verify_recon.py`, no `tests/test_recon*_property.py`, `recon` not in the excluded network-I/O list. Then rerun the focused check plus the full gate (pytest/coverage/mypy/ruff/check_readme) and prove non-vacuous with a reverted source mutation. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate work or repeat verification-only sessions as progress.

(End of file)