# Next task

## Precise next task
None blocking. Repository is fully green (independently re-verified at HEAD `0db8e75`):
- `pytest -q` -> 50282 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 318 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `coverage run --branch --source=ethscan -m pytest -q` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).

## Current verified state
- This session independently re-verified the full gate at HEAD `0db8e75`; the handoff's green claim was accurate, not stale. No source or test changes were made; working tree clean.
- All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling intentionally in-band (exit 0) per their documented contract; `ethscan/cli.py` unreachable defensive guard out of scope; `ssl`/`tls` key_size/signature_algorithm always None on Python 3.14 (stdlib `_test_decode_cert` no longer returns those fields) — documented known limitation, needs DER parsing (cryptography not a dep).

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql` (out of scope per their documented contract).
- Do not add duplicate oracle/property files for already-covered helpers or repeat exhausted hostile-formatter sweeps (the `*_property.py` track is exhausted at 21 files; a NEW property file for a genuinely uncovered helper is the accepted way to add durable progress).
- `ethscan/cli.py` unreachable defensive guard remains intentionally out of scope.
- `ssl`/`tls` key_size/signature_algorithm are always None on Python 3.14 (stdlib limitation) — documented, out of scope.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error).