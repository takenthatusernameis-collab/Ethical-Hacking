# Next Task

## Current State
Repository fully green (baseline plus this session's test-only change):
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70341 passed, 147 skipped, 0 failed (275.64s)
- TOTAL 100% coverage (16522 stmts, 6272 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 375 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Removed the provably no-op `assert 0 <= result <= _MD4_MASK` (formerly line 157) in `tests/test_hash_md4_property.py::test_rol32_masks_to_32_bits`, which followed `assert result == _oracle_rol32(value, shift)`. The oracle (lines 43-48) returns `int()` of a zero-padded 32-bit binary string, provably in `[0, 0xFFFFFFFF]`, so equality entails the range. Kept `assert type(result) is int` — not redundant, since equality with an int also holds for bool/float.
- Ruled out (kept, verified not no-ops): the `assert 0 <= result <= 65535` at `tests/test_target.py:932` (`value` ranges over -5..65540, so `result == value` does not entail the range). An AST scan for exact-duplicate asserts found 97 textual hits that are loop/parametrize iterations or distinct-column checks (e.g. `tests/test_hash.py:1332-1333`, salt/pepper comments) — not confirmed no-ops; do not remove speculatively.

## Next task
Remove the provably no-op `assert 1 <= observed <= MAX_WORKERS` (line 173) in `tests/test_brute_run_property.py::test_seeded_fuzz_matches_oracle`, which immediately precedes `assert observed == _oracle_clamp(mw)` (line 174). The oracle (lines 28-34) returns `max(1, min(MAX_WORKERS, mw))` with `MAX_WORKERS == 512` (`ethscan/brute.py:25`), provably in `[1, 512]`, so equality entails the range — an out-of-range `observed` would fail the equality anyway. Baseline confirmed: `pytest tests/test_brute_run_property.py -q` -> 32 passed. Keep `assert isinstance(result, dict)` (line 171) — it concerns `result`, not `observed`, and is not redundant. Then rerun `tests/test_brute_run_property.py` plus the full gate. Constraints: test-only, single line, no production change, no README impact, do not modify `.github/workflows/**`, do not commit manually (controller commits).
