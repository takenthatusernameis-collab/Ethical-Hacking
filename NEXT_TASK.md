# Next task — oracle `disallow-untyped-defs` batch COMPLETE (2026-12-29)

## State
- HEAD `543a14a` on `main`; working tree has uncommitted changes in `oracle_verify_passwords.py` and `oracle_verify_ssl.py` (this session's batch).
- The incremental `disallow-untyped-defs` batch on oracle verification scripts is COMPLETE: all 58 `oracle_verify_*.py` scripts pass `mypy --disallow-untyped-defs` (0 errors). Prior batches cleared headers/dns/cli/cert/osdetect (commit `543a14a`) and fuzz/mssql/oracle/subdomains/trace (commit `c184b65`); this session cleared the final two: `oracle_verify_ssl.py` (7 errors) and `oracle_verify_passwords.py` (4 errors).
- Full quality gate green at current HEAD + uncommitted changes:
  - `mypy ethscan/ tests/ oracle_verify_*.py` → Success, 493 source files
  - `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed
  - `python3 check_readme.py` → 54 commands, 0 drift, exit 0
  - `python -m pytest tests/test_oracle_verify_scripts.py -q` → 61 passed
  - `python -m pytest -q` → 75321 passed, 147 skipped, 0 failed
  - all 58 `oracle_verify_*.py` scripts exit 0 ("ALL VERIFICATIONS PASSED")

## Next task
- None pending for the oracle batch. If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls.
- Residual `--disallow-untyped-defs` errors remain only in `tests/test_cli.py` (1279 errors — too large for one batch; defer). Do not enable `disallow_untyped_defs` globally (4108 errors / 81 files remain).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
