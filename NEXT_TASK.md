# Next task — fix shipped sdist missing check_readme.py; now done and fully verified

## State
- HEAD `9f7344b`; working tree has uncommitted `MANIFEST.in`, `tests/test_packaging.py`, and handoff/doc edits. No `ethscan/` runtime changes. Controller commits; do not commit manually.
- Defect found and fixed: the sdist shipped `tests/test_check_readme_script.py` but not the root `check_readme.py` it imports, so a pristine sdist's own suite failed at collection with `ModuleNotFoundError`. Earlier probes copied the script in and hid this.
- Fix: `MANIFEST.in` now includes `check_readme.py`; the manifest test asserts it; a new test builds an sdist from a clean copy, extracts it, asserts the file is present, and runs the shipped README drift test from the extracted tree with no external files.

## Verified evidence
- Before fix: pristine extracted sdist → `pytest tests/test_check_readme_script.py` → collection error `ModuleNotFoundError: No module named 'check_readme'`.
- After fix:
  - `pytest tests/test_packaging.py -q` → 14 passed (focused manifest/new tests → 2 passed).
  - Full in-repo suite with branch coverage → 77889 passed, 148 skipped, 0 failed; coverage 100% (17424 stmts, 6694 branches, 0 missing).
  - `mypy ethscan/ tests/` clean (439 files); `ruff check ethscan/ tests/ check_readme.py` all passed; `check_readme.py` 54/54 commands, 0 drift.
  - Pristine sdist built from the working tree (no files copied in) contains `check_readme.py`; extracted full suite → 77889 passed, 148 skipped, 0 failed; coverage 100%; no `.git`.

## Do not do
- Do not revert the `MANIFEST.in` change or restore the old "omit check_readme.py" decision.
- Do not rerun a pristine-sdist probe with `check_readme.py` copied in and call it green; that hid the defect.
- Do not commit manually (controller commits/pushes); do not modify `.github/workflows/**`; do not weaken validation or safety controls.
- Do not count handoff/doc-only edits as project progress.

## Next task
- **Primary:** run the full suite with branch coverage under a real CPython 3.10 interpreter for floor gate parity (prior optional item (a)). Treat any 3.10-only missing branch that is genuinely 3.11+ guarded as platform-specific; do not add pragmas merely to force 100%.
- Only if a concrete issue is reported: reproduce it with a focused failing check, fix one module minimally, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, and rerun focused then the full gate. Keep the packaging fix intact and preserve the 100% coverage/mypy/ruff/check_readme gates.
