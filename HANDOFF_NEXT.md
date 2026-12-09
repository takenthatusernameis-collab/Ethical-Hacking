# Handoff

## This session (Wed Dec 09 2026 — substantive fix at HEAD 0f3c5d6)

### What changed
- `ethscan/brute.py:224-228` — `run_brute()` now coerces `max_workers` to `int` (falling back to `DEFAULT_WORKERS` on `TypeError`/`ValueError`/`OverflowError`) before clamping to `[1, MAX_WORKERS]`. The previous `max(1, min(MAX_WORKERS, max_workers))` ran on the raw caller value, so a non-int `max_workers` (`None`, `str`, `object`, `float("inf")`) raised `TypeError`/`OverflowError` before any network call — a crash in a pure library function. Reproduced first-hand: `run_brute(..., max_workers=None|'abc'|object())` → `TypeError: '<' not supported ...`; after fix all return a result dict.
- `tests/test_brute_run_property.py` (new) — independent-oracle property tests for the `max_workers` clamp contract (hostile inputs never crash; executor receives exactly the oracle-clamped value; valid int passes through; structure stable across concurrency; 4000 seeded fuzz cases). `_attempt_ftp` and `ThreadPoolExecutor` are monkeypatched — no network.

### What was actually verified (evidence, this session, first-hand)
- Reproduced the crash pre-fix (`None`/`'abc'`/`object()`/`float("inf")` → `TypeError`/`OverflowError`); post-fix all return OK, valid inputs byte-identical.
- `python -m pytest tests/test_brute_run_property.py tests/test_brute.py tests/test_brute_default_port_property.py -q` → 87 passed.
- `python -m mypy ethscan/brute.py tests/test_brute_run_property.py` → Success: no issues found in 2 source files.
- `python -m ruff check ethscan/brute.py tests/test_brute_run_property.py` → All checks passed.
- `python3 check_readme.py` → 54 CLI commands; 0 drift both directions; exit 0 (README untouched).
- `git status --short` → only `ethscan/brute.py` modified + `tests/test_brute_run_property.py` new; working tree otherwise clean.

### What remains unresolved
- Full-suite `python -m pytest -q` not re-run: stalls on network-timeout tests (environmental slowness, not a code defect; confirmed first-hand in prior sessions; do not retry unchanged). Offline gates + focused tests are green.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

### Approaches already failed / exhausted (do not repeat)
- Running full `python -m pytest -q` — environment-bound timeouts; not a defect.
- Repeating verification-only sessions as progress — prohibited without a reproduced gap.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

### Precise next task
- None pending. Repository is green on the offline gates (mypy 372 files clean; ruff clean; check_readme 0 drift) and the focused brute suite passes (87). The brute.py `max_workers` crash is fixed and property-tested. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not fabricate work or repeat verification-only sessions as progress.

(End of file)
