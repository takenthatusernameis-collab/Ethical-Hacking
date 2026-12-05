# Next task

## This session (Sat Dec 05 2026 — oracle-verify report pure helpers)

### What changed
- Added `oracle_verify_report.py`: independent stdlib oracle for `ethscan.report` pure helpers (`format_report_json`, `format_report_markdown`, `format_report_csv`) over a hostile matrix, mirroring `oracle_verify_completion.py`. Includes an independent `oracle_sanitize_csv_cell` matching `SanitizingCSVWriter` (CWE-1236 protection) and `_oracle_as_list` mirroring `_as_list`. `run_report` / `scan_ports` / `audit_passwords` / `_resolve_ports_and_defaults` (network I/O / password files) are out of scope.
- No source or test changes.

### Verified first-hand
- `python oracle_verify_report.py` → ALL VERIFICATIONS PASSED (0 mismatches, 6,951 checks).
- Non-vacuous (mutation, reverted via `git checkout -- ethscan/report.py`): `format_report_json` `indent=2`→`4` ⇒ oracle exit 1 with 2,227 mismatches; source restored clean; oracle green again.
- Full gate green: `pytest -q` → 62,568 passed, 151 skipped, 0 failed; `mypy ethscan/ tests/` → clean (364 source files); `ruff check ethscan/ tests/ check_readme.py` → all checks passed; `python3 check_readme.py` → 54/54, 0 drift, exit 0; coverage TOTAL 100%.
- `git status` → clean except new `oracle_verify_report.py`; `ethscan/report.py` restored (no diff).

### Precise next task
- **None pending.** The oracle campaign is complete for all offline-verifiable pure-helper modules. Repository is fully green with no demonstrated gap (62,568 passed, 100% coverage, mypy/ruff/check_readme clean). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Continuing the oracle campaign on the remaining network-adjacent-but-pure-formatter modules (`ethscan.brute`, `ethscan.fuzz`, `ethscan.smb`, `ethscan.subtake`, `ethscan.wifi` formatters) is the natural follow-up only if a concrete gap is reproduced; `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually.
