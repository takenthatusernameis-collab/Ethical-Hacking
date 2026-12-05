# Next task

## This session (Sat Dec 05 2026 — oracle-verify recon pure helpers)

### What changed
- Completed `oracle_verify_recon.py`: independent stdlib oracle for `ethscan.recon` pure helpers (`_normalize_domain`, `_markdown_escape`, `_as_dict`, `_as_list`, `format_recon_report_json`, `format_recon_report_markdown`, `format_recon_report_csv`) over a hostile matrix.
- Fixed unused `collections.abc.Callable` import (ruff F401) in `oracle_verify_recon.py:30`.

### Verified first-hand
- `python oracle_verify_recon.py` → ALL VERIFICATIONS PASSED (0 mismatches).
- Non-vacuous (reverted mutation): JSON `indent=2`→`4` ⇒ 3003 mismatches, oracle exit 1; source restored via `git checkout -- ethscan/recon.py`; oracle green again.
- `python -m pytest tests/test_recon*.py -q` → 197 passed.
- Full gate: `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed (baseline unchanged).
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide, includes the import fix).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except `oracle_verify_recon.py` (includes the import fix).

### Precise next task
- **One precise next task:** write `oracle_verify_fileio.py` — an independent stdlib oracle for `ethscan.fileio` pure helpers over a hostile matrix, mirroring `oracle_verify_version.py`:
  - `sanitize_csv_cell` (CWE-1236 formula-injection sanitizer — security-relevant), and optionally `read_text`/`read_lines`/`load_json`/`is_utf8` (use tmp files for the file-reading ones).
  - Evidence it is a valid, unclaimed target: `ethscan/fileio.py` has these pure defs; there is **no** `oracle_verify_fileio.py`; `fileio` is not in the excluded network-I/O list (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`).
  - Then rerun the focused check (`python oracle_verify_fileio.py`) plus the full gate (pytest / coverage / `mypy ethscan/ tests/` / `ruff check .` / `check_readme.py`). Prove non-vacuous with a reverted source mutation. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually.
  - Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify.

(End of file)
