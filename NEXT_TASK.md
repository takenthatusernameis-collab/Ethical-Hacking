# Next Task

## Current State
Repository fully green (Sat Dec 12 2026):
- `pytest -q` → 70205 passed, 147 skipped, 0 failed (265s; +44 new guard tests over the 70161 baseline)
- `mypy ethscan/ tests/` → Success: no issues in 375 source files
- `ruff check ethscan/ tests/ check_readme.py` (+ the two edited root scripts) → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- All 43 root `oracle_verify_*.py` scripts pass standalone and are now executed by pytest

## Completed this session
- **Fixed stale root oracle scripts**: `oracle_verify_ftp.py` and `oracle_verify_smtp.py` still required a dotted version (`{1,2}`) after commits `3c3f646`/`568cce2` intentionally relaxed the assessors to report bare majors (`{0,2}`); both exited 1 with 4–5 mismatches while pytest stayed green because neither script had a test wrapper (only 21 of 43 scripts did). Updated both oracle regexes to `{0,2}` and added explicit bare-major cases (fixed + random generator shapes) to each script.
- **Added `tests/test_oracle_verify_scripts.py`**: parametrized subprocess guard over every `oracle_verify_*.py` script (exit-code assertion per script) plus a discovery-count guard. Subprocess (not import) because `oracle_verify_ssl.py` executes at import time. Negative-tested: reverting the ftp regex to `{1,2}` makes the guard fail (151 mismatches); restored.
- No `ethscan/` source changes.

## Next task
None — no queued assignment remains and no reproduced gap is known. Per standing constraints, only start a new assessor-semantics change with a reproduced concrete gap (input → wrong output) first; otherwise do not re-probe closed assessors speculatively. Do not batch snmp (explicit dotted-only contract). oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
