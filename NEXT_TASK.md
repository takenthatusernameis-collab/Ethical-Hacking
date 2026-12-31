# Next task — CPython 3.15.3 full gate at exact HEAD c6647e8

## Why this task
- 3.10 floor and 3.14 are green at/around the true HEAD (`c6647e8`, docs-only on `66ec79a`): 3.10 pristine-sdist full suite 78063/153/0 with 100% branch coverage (17627/6788/0); the 5-skip delta vs 3.14 (78068/148) is exactly the five intentional 3.11+ int-to-str digit-limit skips, confirmed individually.
- 3.15.3 has never been gated. `requires-python = ">=3.10"` has no upper bound, so 3.15 is in scope; it is the newest interpreter and the highest-risk untested cell (possible stdlib removals/deprecations). Prior 3.11–3.13 evidence references commit `87e9110`, absent from this truncated 10-commit clone, so current-HEAD parity for those is also not established; 3.15 is the primary next cell.

## Task
1. Provision CPython 3.15.3 if needed: `uv python install 3.15` (`/opt/hostedtoolcache/Python/3.15.3` exists).
2. Build a pristine sdist from `git archive HEAD` (`c6647e8`) and extract it to a clean directory.
3. Create a clean venv with Python 3.15.3; install pytest, coverage, click, PyYAML, dnspython, setuptools, pip (include pip — uv venvs omit it and `tests/test_packaging.py` needs it).
4. Run from the extracted sdist: `python -m coverage run --branch --source=ethscan -m pytest -q`, then `coverage report -m`. Expect ~78063+ passed / ~153 skipped / 0 failed and 100% coverage (17627/6788/0); the five 3.11+-only skips should still skip. Investigate any new 3.15 skip/failure rather than assuming.
5. Run `python -m mypy ethscan/ tests/ oracle_verify_*.py`, `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, `python3 check_readme.py`, and `git diff --check` at the same commit.

## Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually (controller commits).
- Smallest reversible change; reproduce before fixing; one module at a time; mirror affected `oracle_verify_*.py`/tests; rerun focused then full gate after any change.
- Do not add coverage pragmas/exemptions to force 100%.
- If 3.15 provisioning or a full run is impossible, record the blocker and stop; do not fabricate a pass.
- If a fix is needed, after 5 consecutive failures with the same approach, record evidence and choose a materially different approach.
- Optional secondary: re-run 3.11–3.13 full gates at exact `c6647e8` if full interpreter parity is wanted.

## Expected result / handoff
- Green: 3.15 full gate 0 failures, 100% coverage, quick gates clean → next task becomes "none pending"; record exact counts/skips in HANDOFF_NEXT.md/NEXT_TASK.md/TASK.md.
- Red: minimal fix + full re-gate; if a real 3.15 incompatibility exists, decide whether to raise `requires-python`/add compatibility shim (smallest reversible change) or document the supported ceiling — do not silently weaken tests.