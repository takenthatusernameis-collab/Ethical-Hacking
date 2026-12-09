# Next task

## Status (Wed Dec 09 2026 — fix applied at HEAD 5f0c0a9)

### What changed this session
- Fixed a test-isolation regression in `tests/test_brute_run_property.py` introduced by the previous session's commit: `_run()` now patches `run_brute.__globals__` (`ThreadPoolExecutor` + `_attempt_ftp`) instead of `ethscan.brute` module attributes. `test_brute.py::test_paramiko_import_error/success` reload `ethscan.brute`, creating a new module object; patching the module attributes patched the wrong object, so `run_brute` used the real executor and `last_max_workers` stayed `None`.
- Source `ethscan/brute.py` (the `max_workers` int-coercion + clamp fix) is correct and untouched; verified standalone and via the property tests.

### What was verified (first-hand)
- Reproduced the regression: `test_brute.py` + `test_brute_run_property.py` → 16 failed, 71 passed (`last_max_workers is None`); each file alone passes.
- After the fix: all three brute test files → **87 passed**, hermetic and fast (0.19s).
- `mypy ethscan/ tests/` → Success (373 files). `ruff check ethscan/ tests/ check_readme.py` → All checks passed. `check_readme.py` → 54 commands, 0 drift.

### Unresolved (environmental / out of scope)
- Full-suite `python -m pytest -q` stalls on network-timeout tests (env slowness, not a defect; do not retry unchanged).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard intentionally out of scope.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

### Precise next task
- None pending. Repository is green on the offline gates (mypy 373 files clean; ruff clean; check_readme 0 drift) and the focused brute suite passes (87). If future work is needed, reproduce a concrete gap first, apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

(End of file)
