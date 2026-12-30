# Next task — none pending; repo fully green on 3.10 and 3.14

## State
- HEAD `3680cfe` (== origin/main); working tree clean. The packaging fix is committed: `MANIFEST.in` ships `check_readme.py`, and `tests/test_packaging.py::test_sdist_runs_its_own_readme_drift_test` builds an sdist from a clean copy, extracts it, asserts the script is present, and runs the shipped README drift test with no external files.
- No `ethscan/` runtime changes; no behavior change. Do not revert the `MANIFEST.in` fix.

## Verified this session (CPython 3.10.22, the declared floor)
- In-repo full suite with branch coverage: 77884 passed, 153 skipped, 0 failed (~15m36s); coverage TOTAL 100% (17424 stmts, 0 miss, 6694 branches, 0 partial).
- Pristine sdist built from `git archive HEAD`, extracted with nothing copied in: 77884 passed, 153 skipped, 0 failed (~15m37s); coverage 100% (17424/6694/0). Contains `check_readme.py`, 378 test modules, 58 oracle scripts, 60 ethscan modules.
- `mypy ethscan/ tests/` → clean (439 files); `ruff check ethscan/ tests/ check_readme.py` → all passed; `check_readme.py` → 54/54 commands, 0 drift.
- `scripts/verify_oracles.sh` under 3.10 → all 58 exit 0 (`SWEEP_DONE`).
- 3.14 prior baseline: 77889 passed, 148 skipped, 0 failed; coverage 100%. The 5-test delta is skip redistribution (same 78037 total), not failures.

## Do not do
- Do not revert the `MANIFEST.in` change or restore the old "omit check_readme.py" decision.
- Do not run a pristine-sdist probe with `check_readme.py` (or any shipped file) copied in and call it green; that hid the original defect.
- Do not commit manually (controller commits/pushes); do not modify `.github/workflows/**`; do not weaken validation or safety controls.
- Do not count handoff/doc-only edits as project progress; do not fabricate a defect on a green repo.

## Next task
- **None pending.** Resume only with a concrete, reproducible issue: reproduce it with a focused failing check, apply the smallest safe fix to one module at a time, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, and rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme) on the affected interpreter. Preserve the packaging fix and the 100% coverage/mypy/ruff/check_readme gates.
- Optional forward task only if explicitly requested: run the full gate on CPython 3.13 (the 3.10 floor is verified; 3.11–3.13 are not execution-checked; 3.14 is the dev/ceiling) in a clean venv/container. If green, report pass/skip/coverage and mark none pending; if a real failure appears, fix it with the protocol above. Do not add coverage pragmas/exemptions to force 100%.