# Next task

None pending from demonstrated evidence.

### This session (Thu Dec 17 2026)
- Independently re-verified baseline (git clean): `mypy ethscan/ tests/` → clean (383 source files); `ruff check ethscan/ tests/` → all checks passed; `python3 check_readme.py` → 54/54, README and CLI in sync.
- Offline pytest subset → 69238 passed, 148 skipped, 0 failed (no regressions).
- dns test files (no dnspython installed) → 511 passed, 9 skipped, 0 failed.
- Concrete gap found and fixed: `ethscan/__main__.py` (the `python -m ethscan` entry point documented in the README) had zero test coverage.
- Added `tests/test_cli_cov_gaps.py::test_ethscan___main___guard_executes`, mirroring `test_cli_main_guard_executes`, running `runpy.run_module("ethscan.__main__", run_name="__main__")` with `sys.argv = ["ethscan", "version", "--output-format", "json"]` and asserting `SystemExit` code 0.
- Verified: new test passes; `tests/test_cli_cov_gaps.py` → 21 passed; `mypy tests/test_cli_cov_gaps.py` → clean; `ruff check tests/test_cli_cov_gaps.py` → all checks passed.
- `git status` → only `tests/test_cli_cov_gaps.py` modified. Not committed (controller commits).

### Environment limitations
- `dnspython` is NOT installed; dns-dependent test files skip instead of failing. Full `pytest -q` stalls on network-timeout tests (environmental); not retried unchanged.
- Coverage gate (`fail_under = 100`) cannot reach 100% in this environment without dnspython/network; not a code defect.

### If future work is needed
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py` in the same change, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually.
