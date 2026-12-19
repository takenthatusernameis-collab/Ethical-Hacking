# Next task

## Status: session complete; repository green

Independently re-confirmed baseline green at start: `pytest -q` → 71960 passed, 147 skipped, 0 failed; `mypy ethscan/ tests/` → clean (416 source files); `ruff check` → all checks passed; `check_readme.py` → 54 commands, 0 drift, exit 0.

## This session

Extended the independent-oracle regression layer to `ethscan.fuzz` (pattern-following option from the prior next task): added `oracle_verify_fuzz.py` with stdlib-only oracles for `format_fuzz_report_{json,markdown,csv}` over a hostile input matrix (6,600 checks). The script mirrors each formatter (`json.dumps(..., indent=2, default=str)` for JSON; a `SanitizingCSVWriter`-equivalent `csv.writer` + `oracle_sanitize_csv_cell` CWE-1236 sanitizer for CSV; the markdown target/base_url/paths_tested/findings/all_results rendering including `_is_finding_status` semantics) and compares against the implementation, treating both-raising-the-same-exception-type as identical behaviour. Auto-discovered and run by `tests/test_oracle_verify_scripts.py`, so it now runs in the pytest gate.

## Verification

- `python oracle_verify_fuzz.py` → exit 0, ALL VERIFICATIONS PASSED (6600 checks).
- `python -m ruff check oracle_verify_fuzz.py` → All checks passed.
- `python -m mypy oracle_verify_fuzz.py` → Success: no issues found.
- `python -m pytest tests/test_oracle_verify_scripts.py -q` → 57 passed (56 scripts incl. new fuzz + discovery-count guard), exit 0.
- Full gate: `python -m pytest -q` → **71961 passed, 147 skipped, 0 failed** (306.38s; +1 vs baseline is the new fuzz oracle test case); `python -m mypy ethscan/ tests/` → clean (416 source files); `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed; `python3 check_readme.py` → 54 commands, 0 drift, exit 0.
- Working tree: only `oracle_verify_fuzz.py` added (untracked). No `ethscan/` or `tests/` source changes; baseline gates unchanged. Not committed (controller commits).

## Next task (for the next agent)

None pending. Repository fully green. Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), or — as a pattern-following bounded option — extend `oracle_verify_*.py` to one of `subdomains`/`trace` (the remaining ethscan modules without an independent oracle script; `main` is CLI-arg focused), reproducing against the module's pure formatters first and confirming `tests/test_oracle_verify_scripts.py` stays green.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.
