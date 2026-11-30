# Next task

## Precise next task
None pending. Repository is fully green:
- `pytest -q` -> 50246 passed, 147 skipped, 0 failed (100%)
- `mypy ethscan/ tests/` -> clean
- `ruff check ethscan/ tests/` -> all checks passed
- `pytest --cov=ethscan --cov-report=term-missing` -> 100.00% coverage (fail_under = 100 gate reached)
- `check_readme.py` -> 54/54, README and CLI in sync
- `git diff --check` -> clean apart from the two test-file additions below

## Current verified state
- Working tree has two modified test files: `tests/test_ssl.py` (+1 test) and `tests/test_web.py` (+1 test), closing `ethscan/ssl.py:268-269` and `ethscan/web.py:350-351`.
- All gates green as recorded in HANDOFF_NEXT.md.

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql` (out of scope per their documented contract).
- Do not add duplicate oracle/property files or repeat exhausted hostile-formatter sweeps.
- After a mutation check, clear `__pycache__` before rerunning tests.
- If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls.

(End of file)
