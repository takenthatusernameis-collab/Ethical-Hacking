# Next task — none pending; repo fully green on 3.10, 3.13, and 3.14

## State
- HEAD `c71aab2` (== origin/main); working tree clean. `c345ade` is handoff/doc-only; `c71aab2` is a docs-only commit on top. `3680cfe` carries the packaging fix (`MANIFEST.in` ships `check_readme.py`). `9f7344b`/`d19999d` are doc commits.
- No `ethscan/` runtime changes in this lineage; no behavior change. Do not revert the `MANIFEST.in` fix.

## Verified this session (CPython 3.13.18, via uv-managed interpreter in a clean venv)
- `pip install -e ".[dev,dns]"` → click 8.5.1, dnspython 2.9.2, pytest 9.2.0, coverage 7.18.1, mypy 2.5.0, ruff 0.17.8.
- Focused core tests (`test_version`, `test_cidr`, `test_radix`, `test_validate`, `test_target`) → 791 passed.
- Full suite with branch coverage (`coverage run --branch --source=ethscan -m pytest -q`) → **77889 passed, 148 skipped, 0 failed** (~11m26s); TOTAL 100% (17424 stmts, 0 missing, 6694 branches, 0 partial).
- `mypy ethscan/ tests/ oracle_verify_*.py` → Success, no issues in 497 files.
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
- `check_readme.py` → 54 commands, 0 drift, exit 0.
- `scripts/verify_oracles.sh` under 3.13 → all 58 exit 0 (`SWEEP_DONE`).
- 3.10.22 floor (prior handoff, re-confirmed): in-repo full suite `77884 passed, 153 skipped, 0 failed`, coverage 100% (17424/6694/0); pristine sdist from `git archive HEAD` extracted with nothing copied in: same 77884/153/0; all 58 oracles exit 0.
- 3.14.4 baseline: 77889/148/0, coverage 100%. The 3.10 vs 3.13/3.14 count delta (5 tests) is skip redistribution (same 78037 total), not failures.
- This session (3.14.4, `/usr/bin/python3.14`): independently re-verified the full gate first-hand at true HEAD `c71aab2` rather than trusting the handoff claim — `pytest -q` → 77889 passed, 148 skipped, 0 failed; `mypy ethscan/ tests/ oracle_verify_*.py` → Success (497 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed; `python3 check_readme.py` → 54 commands, no drift, exit 0. Baseline confirmed green, not stale.

## Do not do
- Do not revert the `MANIFEST.in` change or restore the old "omit check_readme.py" decision.
- Do not run a pristine-sdist probe with `check_readme.py` (or any shipped file) copied in and call it green; that hid the original defect.
- Do not commit manually (controller commits/pushes); do not modify `.github/workflows/**`; do not weaken validation or safety controls.
- Do not count handoff/doc-only edits as project progress; do not fabricate a defect on a green repo.

## Next task
- **None pending.** The full gate is green on the declared floor 3.10 (including the pristine-sdist full suite) and on 3.13 and 3.14. Resume only with a concrete, reproducible issue: reproduce it with a focused failing check, apply the smallest safe fix to one module at a time, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, and rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme) on the affected interpreter. Preserve the packaging fix and the 100% coverage/mypy/ruff/check_readme gates.
- Optional forward task only if explicitly requested: incremental migration toward `disallow_untyped_defs` for `tests/` (4108 residual errors / 81 files), batched by module, never enabled globally in one step. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not add coverage pragmas/exemptions to force 100%.