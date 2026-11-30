# Next task

## Precise next task
None pending. Repository is fully green (verified at HEAD `f3bcaa1`, working tree has the uncommitted `dns` fix + new property test, controller commits):
- `pytest -q` -> 50267 passed, 147 skipped, 0 failed (baseline 50257; +10 new tests in `tests/test_dns_record_types_property.py`).
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `python -m mypy tests/test_dns_record_types_property.py` -> Success; `ethscan/dns.py` clean.
- `python -m ruff check tests/test_dns_record_types_property.py` -> All checks passed.

## Current verified state
- Fix applied to `ethscan/dns.py:run_dns`: the record-type filter now skips non-string entries (`isinstance(rtype, str) and ...`) instead of crashing with `AttributeError`/`TypeError` on a hostile `record_types` argument. Reproduced first-hand before the fix; mutation-checked (reverting the fix fails 3 tests); restored.
- New `tests/test_dns_record_types_property.py` (10 tests, seed 20261130): independent-oracle property test over 5000 seeded random record-type lists + deterministic edge cases + non-string crash-resistance test.
- Working tree: `ethscan/dns.py` modified + `tests/test_dns_record_types_property.py` new (untracked). Not committed (controller commits).
- Full gate green: pytest 50267/147/0; coverage 100%; check_readme 54/54.

## Pre-existing conditions (NOT caused by this session; documented so they are not mistaken for a regression)
- `tests/test_snmp_tlv_property.py`: 3 mypy errors (lines 172 `call-overload`, 191 `misc` unpack, 213 `arg-type`) and 2 ruff errors (`unused variable value_tag`, `B905 zip without strict=`). File untouched by this session; left unfixed per the bounded-task / no-speculative-fix rule.

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql` (out of scope per their documented contract).
- Do not add duplicate oracle/property files or repeat exhausted hostile-formatter sweeps (the `*_property.py` track is exhausted at 18+ files).
- After a mutation check, clear `__pycache__` and restore source before rerunning tests.
- `ethscan/cli.py` unreachable defensive guard remains intentionally out of scope.
- If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls.

(End of file)
