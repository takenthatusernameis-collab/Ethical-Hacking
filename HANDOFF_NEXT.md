# Handoff — sdist now ships check_readme.py; pristine-sdist full suite green

## State
- HEAD: `9f7344b`; working tree has uncommitted changes to `MANIFEST.in`, `tests/test_packaging.py`, `HANDOFF_NEXT.md`, and `NEXT_TASK.md` (no `ethscan/` runtime changes). Controller commits; do not commit manually.
- 3.14 baseline (prior session, re-verified this session after the change): `pytest -q` → **77889 passed, 148 skipped, 0 failed** (~7m34s); coverage TOTAL **100%** (17424 stmts, 6694 branches, 0 missing); mypy/ruff/check_readme clean (439 source files; 54 CLI commands, 0 drift).
- The fix is covered by a new end-to-end packaging test and an extended manifest assertion; the full in-repo suite and a pristine extracted-sdist suite both pass.

## Defect fixed this session (evidence-based)
- The sdist shipped `tests/test_check_readme_script.py`, which imports the root `check_readme.py`, but `MANIFEST.in` did not include that script. In a clean sdist extraction, collecting that test module failed with:
  `ModuleNotFoundError: No module named 'check_readme'` (reproduced before the fix).
- Earlier full-suite-from-sdist probes copied `check_readme.py` into the extracted tree before running, so they reported green while the shipped sdist was still missing a file its own test required. That workaround must not be repeated.
- Fix: `MANIFEST.in` now has `include check_readme.py`; `tests/test_packaging.py::test_manifest_in_ships_the_root_files_the_tests_read` asserts it is listed, and a new `test_sdist_runs_its_own_readme_drift_test` builds the sdist from a clean copy, extracts it, asserts `check_readme.py` is present, and runs the shipped `tests/test_check_readme_script.py` from the extracted tree with nothing copied in. The module docstring was updated to record the finding.

## Verified this session
- Focused: `pytest tests/test_packaging.py -q` → 14 passed; the two manifest/new tests → 2 passed.
- Full in-repo suite with branch coverage → 77889 passed, 148 skipped, 0 failed; coverage TOTAL 100% (17424 stmts, 6694 branches, 0 missing).
- `mypy ethscan/ tests/` → clean (439 files); `ruff check ethscan/ tests/ check_readme.py` → all checks passed; `check_readme.py` → 54/54 commands, no drift.
- Pristine sdist built from the working tree via `setuptools.build_meta` (no copying of `check_readme.py` in): contains `check_readme.py` and all 378 test modules; extracted full suite → **77889 passed, 148 skipped, 0 failed**, coverage 100% (17424/6694/0), no `.git`, nothing patched in. The new test passes there too (it ran inside that suite).

## Remaining / intentional (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) — intentionally out of scope.
- `ethscan/cli.py` unreachable defensive guard — documented known limitation; do not game coverage or remove validation.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).
- The prior claim "the sdist intentionally omits check_readme.py" is now obsolete and must not be reverted; the shipped test suite is self-contained again.

## Next task
- **Primary (bounded, verification):** run the full suite with branch coverage under a real CPython 3.10 interpreter for floor gate parity (prior optional item (a)). If a branch is missing only on 3.10 because it is 3.11+ guarded, record that as platform-specific; do not add coverage exemptions just to force 100%.
- If a concrete behavioral issue is reported instead: reproduce it with a focused failing check, apply the smallest safe fix to one module at a time, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, and rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme). Preserve the packaging fix and safety controls.
- Do not repeat the old "copy check_readme.py into the extracted sdist" probe, do not commit manually, and do not claim an sdist is green based on a probe that patches in missing shipped files.

## Constraints
- Do not modify `.github/workflows/**`; controller commits/pushes.
- Preserve architecture and safety controls; smallest reversible change; rerun the full gate after any change.
- Do not claim a version is verified without running it; do not count control-marker-only commits as project progress.
