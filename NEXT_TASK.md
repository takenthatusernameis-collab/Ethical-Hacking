# Next task

## Status: session complete; repository green

- Added `tests/test_fuzz_run_property.py::test_run_fuzz_duplicate_wordlist_preserves_input_order`: generated wordlists with duplicates (unique path before the last duplicate guaranteed) × workers {1, 2, 4, 8}; fake `fuzz_path` (deterministic 200/404, no network); reverse-completion executor + reversed `as_completed` to force out-of-order completion; asserts `all_results` and `findings` paths equal input order.
- Confirmed it fails against the pre-fix last-index sort (reversible scratch patch; scratch reverted, `ethscan/fuzz.py` identical to the fixed submission-index version) and passes with the current fix.
- Full gate green: 71957 passed, 147 skipped, 0 failed; coverage 100%; mypy clean; ruff clean; `check_readme.py` 0 drift; `git diff --check` clean.
- Working tree: only `tests/test_fuzz_run_property.py` modified; not committed (controller commits).

## Next task (for the next agent)

None. The repository is green; resume only with a newly reproduced defect.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually. Preserve 100% branch coverage and the smallest reversible change.

(End of file)
