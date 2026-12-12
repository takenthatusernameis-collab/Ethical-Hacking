# Next Task

## Current State
Repository fully green (Sat Dec 12 2026):
- `pytest -q` → 70161 passed, 147 skipped, 0 failed (baseline from prior session)
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git status` clean; no files modified this session

## Completed this session
- **README-vs-code descriptive-claim drift audit** — audited all 56 README Features command bullets against assessor/formatter code + tests (smtp line 49 and ftp line 50 pre-verified in prior session). Zero drift found; every descriptive claim (version-flag thresholds, server lists, probe behaviors, flags present/absent) matches the code. No README or source edits required.
- `check_readme.py` passes (exit 0): 54 README commands == 54 CLI commands, no missing either direction.

## Next task
None — the assigned README audit is complete with no findings. Per standing constraints, only start a new assessor-semantics change with a reproduced concrete gap (input → wrong output) first; otherwise do not re-probe closed assessors speculatively. Do not batch snmp (explicit dotted-only contract). oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
