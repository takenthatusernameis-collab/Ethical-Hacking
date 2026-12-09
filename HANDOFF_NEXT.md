# Handoff

## This session (Wed Dec 09 2026 — fixed test-isolation regression at HEAD 5f0c0a9)

### What changed
- `tests/test_brute_run_property.py` — `_run()` now patches `run_brute.__globals__` (`ThreadPoolExecutor` + `_attempt_ftp`) instead of `ethscan.brute` module attributes.
  - Root cause (reproduced first-hand): `test_brute.py::test_paramiko_import_error/success` reload `ethscan.brute`, creating a new module object. `test_brute_run_property.py` binds `run_brute` from the object present at collection, so patching `ethscan.brute.ThreadPoolExecutor` / `ethscan.brute._attempt_ftp` patched the *reloaded* object, not the one `run_brute.__globals__` reads. After the paramiko tests ran, `run_brute` used the real executor, so `_RecorderExecutor.__init__` never ran and `last_max_workers` stayed `None`.
  - Source `ethscan/brute.py` (the `max_workers` int-coercion + clamp fix from HEAD 0f3c5d6) is correct and untouched; verified standalone + via the property tests.
- No source (`ethscan/`) changes this session; test-only, fully reversible.

### What was actually verified (evidence, this session, first-hand)
- Reproduced the regression: `tests/test_brute.py tests/test_brute_run_property.py` → 16 failed, 71 passed (`last_max_workers is None`); each file alone passes, so the failure is order/cumulative, caused by the module reload in `test_brute.py`.
- After the fix: `tests/test_brute.py tests/test_brute_default_port_property.py tests/test_brute_run_property.py` → **87 passed** (now hermetic and fast, 0.19s; previously 22.92s because the real `_attempt_ftp` was being called).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 373 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift both directions; exit 0 (README untouched).
- `git status --short` → only `tests/test_brute_run_property.py` modified; working tree otherwise clean.

### What remains unresolved
- Full-suite `python -m pytest -q` not re-run: stalls on network-timeout tests (environmental slowness, not a code defect; confirmed first-hand in prior sessions; do not retry unchanged). Offline gates + focused brute suite are green.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

### Approaches already failed / exhausted (do not repeat)
- Patching `ethscan.brute.ThreadPoolExecutor` / `ethscan.brute._attempt_ftp` as module attributes — broken by `test_brute.py`'s `ethscan.brute` reload; do not revert to that.
- Running full `python -m pytest -q` — environment-bound timeouts; not a defect.
- Repeating verification-only sessions as progress — prohibited without a reproduced gap.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

### Precise next task
- None pending. Repository is green on the offline gates (mypy 373 files clean; ruff clean; check_readme 0 drift) and the focused brute suite passes (87, hermetic). The `max_workers` crash fix in `ethscan/brute.py` is correct and property-tested; the test-isolation regression in the new test file is fixed. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not fabricate work or repeat verification-only sessions as progress.

(End of file)
