# Next task

## Precise next task
None pending. Repository is fully green (verified at HEAD `8804d41`, working tree clean):
- `pytest -q` -> 50267 passed, 147 skipped, 0 failed (baseline; full suite re-run this session).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 316 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed (2 pre-existing errors in `tests/test_snmp_tlv_property.py` fixed this session).
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

## Current verified state
- Fix applied this session to `tests/test_snmp_tlv_property.py:224`: renamed unused loop variable `value_tag` -> `_value_tag` (ruff B007) and added `strict=False` to `zip()` (ruff B905). Test-only change, zero runtime effect, fully reversible.
- Verified first-hand: ruff clean on the file; mypy clean on the file; `pytest tests/test_snmp_tlv_property.py -q` -> 5 passed; `check_readme.py` exit 0.
- Working tree clean. Not committed (controller commits).

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql` (out of scope per their documented contract).
- Do not add duplicate oracle/property files or repeat exhausted hostile-formatter sweeps (the `*_property.py` track is exhausted at 18+ files).
- `ethscan/cli.py` unreachable defensive guard remains intentionally out of scope.
- If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls.

## Approaches already tried / ruled out (this session)
- None; the only finding (2 pre-existing ruff errors in `tests/test_snmp_tlv_property.py`) was reproduced via `ruff check` and fixed minimally. No approach failed.

## Next task
None pending. Repository fully green. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error).
