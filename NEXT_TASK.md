# Next task

## Status: Repository fully green (oracle_verify coverage extended to completion uninstall formatters)

This session: no prior agent assignment existed. Independently re-verified the baseline: `pytest -q` → 71632 passed, 147 skipped, 0 failed; `mypy ethscan/ tests/` clean (383 files); `ruff check` clean; `check_readme.py` 54/54, 0 drift; coverage 100% statement + branch.

Extended `oracle_verify_completion.py` to cover the three uninstall report formatters (`format_uninstall_report_json`, `format_uninstall_report_markdown`, `format_uninstall_report_csv`), matching the existing coverage of completion and install formatters. Added `_UNINSTALL_SCALAR_FIELDS`, `generate_hostile_uninstall_reports()`, oracle implementations for all three uninstall formatters, and updated `main()` spec and `generate_randomized_reports()` accordingly. Verification passes with 73,590 checks.

## Next task
- None pending. Repository fully green. Do not fabricate work or repeat verification-only sessions as progress. If future work is needed, pick a single bounded, verifiable improvement, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not modify `.github/workflows/**`; do not commit manually (controller commits). Preserve the out-of-scope `oracle`/`postgresql` empty-target contract and the `ethscan/cli.py:4318` unreachable guard.
