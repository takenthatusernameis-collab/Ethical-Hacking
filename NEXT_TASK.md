# Next task

## Status: one concrete defect fixed; full gate green; one follow-up test remains

- Fixed `ethscan/run_fuzz` result reordering for duplicate wordlist entries (`ethscan/fuzz.py:171-190`, submission-index collection instead of a path→last-index map). Reproduced before the fix: `["/a","/b","/a","/c"]` → `["/b","/a","/a","/c"]` at workers 1 and 4, contradicting the documented original-path-order contract.
- Added `tests/test_fuzz.py::test_run_fuzz_duplicate_paths_preserve_input_order` (workers=4, mocked `fuzz_path`, asserts `all_results` and `findings` order).
- Full gate: coverage-enabled `pytest -q` → **71905 passed, 147 skipped, 0 failed**; `coverage report --fail-under=100` → **100% (16769 stmts, 6368 branches, 0 missing)**; mypy clean (416 files); ruff clean (including `oracle_verify_*.py`); `check_readme.py` 54 commands / 0 drift; `git diff --check` clean.
- Working tree: only `ethscan/fuzz.py` + `tests/test_fuzz.py` modified; not committed (controller commits).

## Next task (for the next agent)

1. Add a deterministic ordering property test to `tests/test_fuzz_run_property.py`: generated wordlists containing duplicates (including a unique path before the last duplicate) and workers in {1, 2, 4, 8}; assert `all_results` and `findings` paths equal the input order using a fake `fuzz_path` with per-path delays/controlled completion and no network.
2. Confirm the new test fails against the pre-fix last-index sorting (reversible scratch patch or separate worktree; do not leave the working tree dirty) and passes on the current fix.
3. Rerun the full gate: coverage-enabled pytest, `coverage report --fail-under=100`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, `check_readme.py`, `git diff --check`.
4. Preserve 100% branch coverage and the smallest reversible change. Do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits).

No other pending work. The repository is green; resume only with a newly reproduced defect.

(End of file)