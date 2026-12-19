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

## Session (Sat Dec 19 2026): added duplicate-wordlist ordering property test

### Status

- Added `tests/test_fuzz_run_property.py::test_run_fuzz_duplicate_wordlist_preserves_input_order`: generated wordlists with duplicates (unique path before the last duplicate guaranteed) × workers {1, 2, 4, 8}; fake `fuzz_path` (deterministic 200/404, no network); a reverse-completion executor stand-in plus reversed `as_completed` force out-of-order completion; asserts `all_results` and `findings` paths equal input order.
- Confirmed it fails against the pre-fix last-index sort (39/52 cases fail at workers 2/4/8 via reversible scratch patch; scratch reverted, `ethscan/fuzz.py` identical to fixed version) and passes with the current fix (74 passed).
- Full gate: coverage-enabled `pytest -q` → **71957 passed, 147 skipped, 0 failed**; `coverage report --fail-under=100` → **100% (16769 stmts, 6368 branches, 0 missing)**; mypy clean (416 source files); ruff clean (including `oracle_verify_*.py`); `check_readme.py` 0 drift; `git diff --check` clean.
- Working tree: only `tests/test_fuzz_run_property.py` modified. Not committed (controller commits).

### What remains unresolved

- None. Known intentional out-of-scope: `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) and the `ethscan/cli.py:4318` unreachable defensive guard. Do not modify `.github/workflows/**`. Do not commit manually.

### Approaches already tried / ruled out

- Leaving the reorder: rejected — violates the function's ordering contract, deterministically observable with duplicates.
- Deduplicating the wordlist: rejected — `paths_tested`/results intentionally count every entry.
- Dropping the sort for `workers > 1`: rejected — reintroduces completion-order dependence for unique paths.

### Next task

- None. The repository is green; resume only with a newly reproduced defect.

# Session (Sat Dec 19 2026): independent re-verification + oracle layer confirmed green

## Status

No prior agent assignment; HANDOFF_NEXT/NEXT_TASK said "none pending; repo fully green". Independently re-verified the true baseline rather than trusting the handoff:

- `python -m pytest -q` -> **71958 passed, 147 skipped, 0 failed** (baseline; HANDOFF's 71957 was off by one).
- `python -m coverage run --branch --source=ethscan -m pytest -q` then `coverage report --fail-under=100` -> **TOTAL 100% (16770 stmts, 6368 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` -> **Success: no issues found in 416 source files**.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> **All checks passed**.
- `python3 check_readme.py` -> **54 commands, 0 drift both directions; exit 0**.
- All **53 `oracle_verify_*.py` standalone oracle scripts** -> **PASS** (independent-oracle regression layer, previously not part of the automated gate; now confirmed green and documented).
- Gap scan: every `ethscan/` module has a matching `tests/test_*.py` file; no `TODO`/`FIXME`/`XXX`/`HACK` markers in `ethscan/`; no reproducible defect found.

## What was actually verified

All gates above green first-hand in this session. No source or test changes were made (no reproducible gap; refusing to fabricate work on a green repo per reliability rules).

## What remains unresolved

- None. `oracle`/`postgresql` empty-target handling remains intentionally out of scope (exit 0, in-band error) per their documented contract. `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation (leave uncovered; do not add `# pragma: no cover` or delete it).

## Approaches already tried / ruled out

- Fabricating a bounded task: rejected — no reproducible defect found after full-gate + oracle-layer + module/coverage/TODO scan; making speculative changes to a fully green repo violates rules 5/6.
- Integrating `oracle_verify_*.py` into the pytest gate: rejected — infrastructure change not required by the task; scripts retained as standalone regression tests per ORACLE_VERIFICATION_TARGET.md.

## Next task

- None pending. Repository fully green. Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix, rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and 100% coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.

(End of file)

(End of file)