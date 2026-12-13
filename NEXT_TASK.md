# Next Task

## Current State
Repository fully green:
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70341 passed, 147 skipped, 0 failed (274.39s)
- TOTAL 100% coverage (16522 stmts, 6272 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 375 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Removed the provably no-op `assert 1 <= observed <= MAX_WORKERS` (line 173) in `tests/test_brute_run_property.py::test_seeded_fuzz_matches_oracle`, which immediately preceded `assert observed == _oracle_clamp(mw)` (line 174). `_oracle_clamp` (lines 28-34) returns `max(1, min(MAX_WORKERS, mw))` and `MAX_WORKERS == 512` (`ethscan/brute.py:25`), so its result is provably in `[1, 512] == [1, MAX_WORKERS]`; equality therefore entails the range. Kept line 171 `assert isinstance(result, dict)` — it concerns `result`, not `observed`, and is NOT redundant. Test-only change (1 line deleted), no production change, no README impact.

## Next task
- None pending. Repository is fully green. If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error). Do not commit manually (controller commits).
