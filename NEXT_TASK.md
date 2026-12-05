# Next task

## This session (Sat Dec 05 2026 — oracle-verify completion pure helpers)

### What changed
- Added `oracle_verify_completion.py`: independent stdlib oracle for `ethscan.completion` pure helpers (`format_completion_report_json/markdown/csv`, `format_install_report_json/markdown/csv`) over a hostile matrix (36,864 checks). Mirrors the established `oracle_verify_version.py`/`oracle_verify_recon.py`/`oracle_verify_fileio.py` pattern. `generate_completion_script`, `run_completion`, `install_completion` (click internals / filesystem I/O) are out of scope.

### Verified first-hand
- `python oracle_verify_completion.py` → ALL VERIFICATIONS PASSED (0 mismatches, 36,864 checks).
- Non-vacuous (mutation, reverted via `git checkout -- ethscan/completion.py`): dropping CSV sanitization in `format_completion_report_csv` ⇒ oracle exit 1 with 6,082+ mismatches; source restored clean; oracle green again.
- Full gate green: `pytest -q` → 62,568 passed, 151 skipped, 0 failed; `mypy ethscan/ tests/` → clean (364 source files); `ruff check .` → all checks passed; `python3 check_readme.py` → 54/54, 0 drift, exit 0.
- `git status` → clean except new `oracle_verify_completion.py`; `ethscan/completion.py` restored (no diff).

### Precise next task
- Continue the oracle campaign for the remaining pure-helper module without an oracle script: `ethscan.report` (`format_report_json/markdown/csv`). Add `oracle_verify_report.py` mirroring `oracle_verify_completion.py`, reproduce with a hostile matrix, prove non-vacuous via mutation, then run the full gate (pytest/mypy/ruff/check_readme). Only proceed if the reproduction confirms a gap worth guarding; otherwise the repository remains fully green with no pending task. `oracle`/`postgresql` empty-target handling remains intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually.

(End of file)
