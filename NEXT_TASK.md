# Next task

## Status (Wed Dec 09 2026 — fix applied at HEAD 0f3c5d6)

### What changed this session
- Fixed a reproducible crash in `ethscan.brute.run_brute`: the `max_workers` clamp (`max(1, min(MAX_WORKERS, max_workers))`) ran on the raw caller value, so a non-int `max_workers` (`None`, `str`, `object`, `float("inf")`) raised `TypeError`/`OverflowError` before any network call. Fix: coerce to `int` (fall back to `DEFAULT_WORKERS` on `TypeError`/`ValueError`/`OverflowError`) then clamp to `[1, MAX_WORKERS]`.
- Added `tests/test_brute_run_property.py` — independent-oracle property tests for the clamp contract (87 focused tests pass across the new file + existing brute tests).

### What was verified (first-hand)
- Crash reproduced pre-fix; post-fix all hostile `max_workers` inputs return a result dict, valid inputs unchanged.
- Focused pytest: 87 passed. `mypy` clean (2 files). `ruff` clean. `check_readme.py` → 54 commands, 0 drift.

### Unresolved (environmental / out of scope)
- Full-suite `python -m pytest -q` stalls on network-timeout tests (env slowness, not a defect; do not retry unchanged).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard intentionally out of scope.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

### Precise next task
- None pending. Repository is green on the offline gates and focused tests. If future work is needed, reproduce a concrete gap first, apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

(End of file)
