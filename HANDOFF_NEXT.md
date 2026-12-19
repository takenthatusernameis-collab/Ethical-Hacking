# Handoff

## Session (Sat Dec 19 2026): fixed `run_fuzz` duplicate-path reordering

### Status

Concrete defect reproduced and fixed (not a verification-only session):

- `ethscan/run_fuzz` reordered `all_results` (and therefore `findings`) when the wordlist contained duplicate paths, violating its documented "Sort results to maintain consistent order (by original path order)" contract. Reproduced with `["/a", "/b", "/a", "/c"]` at both `workers=1` and `workers=4`: result order was `["/b", "/a", "/a", "/c"]`.
- Root cause: results were sorted with a path → last-occurrence index map, so a duplicate took the index of its final occurrence and unrelated entries shifted before it.
- Fix (`ethscan/fuzz.py:171-190`): collect results by submission index. `workers <= 1` builds results in path order; `workers > 1` maps each future to its submission index, collects `(index, result)`, and sorts by that index. Duplicates remain counted in `paths_tested` and preserved in input order; findings follow input order.
- Regression test added: `tests/test_fuzz.py::test_run_fuzz_duplicate_paths_preserve_input_order` (workers=4, mocked `fuzz_path`, asserts both `all_results` and `findings` order). It fails deterministically against the old last-index logic and passes with the fix.
- Regression check confirmed first-hand: with `ethscan/fuzz.py` temporarily stashed (pre-fix), the new test fails with exactly `['/b', '/a', '/a', '/c']` vs input `['/a', '/b', '/a', '/c']`; restoring the fix makes it pass (1 passed).

### What was actually verified

- Focused: `tests/test_fuzz.py tests/test_fuzz_run_property.py` → 64 passed; broader `tests/test_fuzz*.py` set → 228 passed.
- Full gated suite (coverage-enabled, branch): `python -m coverage run --branch --source=ethscan -m pytest -q` → **71905 passed, 147 skipped, 0 failed** (312.24s on the final exact tree); `python -m coverage report --fail-under=100` → **TOTAL 100% (16769 stmts, 6368 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` → clean (416 source files); `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed; `python3 check_readme.py` → 54 commands, 0 drift; `git diff --check` clean.
- Working tree: only `ethscan/fuzz.py` and `tests/test_fuzz.py` modified. Not committed (controller commits).

### What remains unresolved

- None from this fix. Known intentional out-of-scope: `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) and the `ethscan/cli.py:4318` unreachable defensive guard. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

### Approaches already tried / ruled out

- Leaving the reorder: rejected — it violates the function's own stated ordering contract and is deterministically observable with duplicates.
- Deduplicating the wordlist instead: rejected — `paths_tested`/results intentionally count every entry and callers may rely on duplicates; ordering is the actual contract.
- Dropping the sort entirely for `workers > 1`: rejected — it would reintroduce completion-order dependence for unique paths.

### Next task

- Add a deterministic ordering property test in `tests/test_fuzz_run_property.py`: for generated wordlists containing duplicates (with at least one unique path before the last duplicate) and workers in {1, 2, 4, 8}, assert `all_results` and `findings` paths equal the input order, using a fake `fuzz_path` with per-path delays/controlled completion and no network. Confirm it fails with the old last-index sort (reversible scratch patch/worktree) and passes with the current fix, then rerun the full gate (coverage-enabled pytest, `coverage report --fail-under=100`, mypy, ruff including `oracle_verify_*.py`, `check_readme.py`, `git diff --check`).
- No other pending work; the repository is green. Resume only with a newly reproduced defect.

(End of file)