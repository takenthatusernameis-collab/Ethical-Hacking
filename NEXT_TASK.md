# Next Task

## Current State
Repository fully green:
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 70358 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Executed the queued full-test-suite-from-extracted-sdist task: built the sdist from a `/tmp` tree copy via a throwaway `build` venv (declared `setuptools.build_meta` backend), extracted fresh, and ran the FULL suite under coverage from the extracted tree in a clean venv (pytest/coverage + click/PyYAML/dnspython; `ethscan.__file__` verified to resolve to the extracted tree). Pre-fix: 70357 passed, 147 skipped, 0 failed — identical counts to in-repo; shipped/unshipped diff vs the source tree is only intentionally unshipped docs/`check_readme.py` plus generated `PKG-INFO`/`setup.cfg`/egg-info, so no shipped-file gap and no `MANIFEST.in` change.
- One miss reproduced and classified as an environment artifact, not a shipped-file gap: extracted-tree coverage was 99% with only `ethscan/version.py:32,46` missing — the git returncode-0 success assignments, previously covered only when the checkout had an ambient `.git` (no mocked returncode-0 test existed). Fixed with `test_get_git_info_zero_returncode_includes_commit_and_date` in `tests/test_version.py` (arg-aware mocked `subprocess.run`, returncode 0), verified cheap-first in the no-`.git` extracted tree (new test passes; lines 32/46 leave the missing list).
- Rebuilt the sdist from the updated tree and re-ran the FULL extracted suite: 70358 passed, 147 skipped, TOTAL 100% coverage. In-repo full gate re-run identically green (70358/147, mypy 377 files, ruff clean, check_readme 54/0). Only repo changes: `tests/test_version.py` (+21, one test) and a +16-line evidence paragraph in the `tests/test_packaging.py` docstring. No new packaging test (the invariant belongs in `test_version.py`; packaging metadata invariants already guarded). `/tmp` probe artifacts and repo caches deleted. Not committed (controller commits).

## Next task
- Post-commit confirmation gate (no code change expected): once the controller commits this session's two test files, re-run the in-repo full gate on the committed tree in a fresh venv (`pip install -e ".[dev,dns]"`, then `coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py`, `python3 check_readme.py`, `git diff --check`) and confirm the recorded baseline still holds exactly: 70358 passed, 147 skipped, TOTAL 100% coverage (16527 stmts, 6274 branches), mypy clean in 377 files, ruff clean, 54 README commands with 0 drift. If any count differs, classify first (shipped-file gap vs environment artifact) before editing anything, following this session's pattern. Do not re-run the wheel/sdist-runtime/editable/extras/full-sdist packaging probes unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits). If the confirmation passes clean, no further task is queued: pick a single bounded, high-value improvement, reproduce it first, and do not speculate or weaken safety controls.
