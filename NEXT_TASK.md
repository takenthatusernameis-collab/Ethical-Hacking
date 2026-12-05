# Next task

## This session (Sat Dec 05 2026 — oracle-verify fileio pure helpers)

### What changed
- Added `oracle_verify_fileio.py`: independent stdlib oracle for `ethscan.fileio` pure helpers over a hostile matrix, mirroring `oracle_verify_version.py`.
- Functions verified: `sanitize_csv_cell` (CWE-1236 formula-injection sanitizer), `read_text`, `read_lines`, `load_json`, `is_utf8`, `write_text`, `write_json` (tmp files for file helpers; no source file touched).

### Verified first-hand
- `python oracle_verify_fileio.py` → ALL VERIFICATIONS PASSED (0 mismatches, 168 checks).
- Non-vacuous (reverted mutation): `sanitize_csv_cell` quote prefix `'` → `"` ⇒ mismatches, oracle exit 1; source restored via `git checkout -- ethscan/fileio.py`; oracle green again.
- Full gate: `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed (baseline unchanged).
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except new `oracle_verify_fileio.py` (uncommitted; the controller stages/commits/pushes).

### Precise next task
- **One precise next task:** write `oracle_verify_config.py` — an independent stdlib oracle for `ethscan.config` pure helpers over a hostile matrix, mirroring `oracle_verify_fileio.py`:
  - Pure helpers: `_merge`, `_normalize_format_key`, `config_path_string`, `validate_config`; optionally `find_config_file` / `load_config` / `build_default_map` (use tmp files for the file-reading ones; `_candidate_paths` is environment-dependent).
  - Evidence it is a valid, unclaimed target: `ethscan/config.py` has these pure defs; there is **no** `oracle_verify_config.py`; `config` is not in the excluded network-I/O list (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`).
  - Then rerun the focused check (`python oracle_verify_config.py`) plus the full gate (pytest / coverage / `mypy ethscan/ tests/` / `ruff check .` / `check_readme.py`). Prove non-vacuous with a reverted source mutation. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually.
  - Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify.

(End of file)
