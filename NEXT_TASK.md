# Next task

## Precise next task
None pending. Repository is fully green:
- `pytest -q` -> 50252 passed, 147 skipped, 0 failed (100%)
- `mypy ethscan/ tests/` -> clean (314 source files)
- `ruff check ethscan/ tests/ check_readme.py` -> all checks passed
- `pytest --cov=ethscan --cov-report=term-missing` -> 100.00% coverage (fail_under = 100 gate reached)
- `check_readme.py` -> 54/54, README and CLI in sync
- `git diff --check` -> clean apart from the new test file below

## Current verified state
- Working tree has one new untracked file: `tests/test_trace_extract_hop_ips_property.py` (6 tests), property-testing `ethscan.trace._extract_hop_ips`.
- All gates green as recorded in HANDOFF_NEXT.md.

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql` (out of scope per their documented contract).
- Do not add duplicate oracle/property files or repeat exhausted hostile-formatter sweeps.
- After a mutation check, clear `__pycache__` and restore source before rerunning tests.
- If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls.

(End of file)