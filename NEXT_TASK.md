# Next task

## Status: Repository fully green; ruff gate extended to all oracle_verify_*.py scripts (13 lint errors fixed)

No concrete prior assignment existed; the last real work was the Dec 15 `config --validate` value-check fix, followed by a green verification/gap-probing session (71899 passed, 100% coverage). This session closed the remaining gate gap: 13 ruff errors in `oracle_verify_ldap.py` and `oracle_verify_subtake.py` that the documented `ruff check ethscan/ tests/ check_readme.py` gate never covered.

## Verification (this session, first-hand)

- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed (was 13 errors).
- `python -m mypy ethscan/ tests/` → clean; `mypy oracle_verify_ldap.py oracle_verify_subtake.py` → clean.
- `python oracle_verify_ldap.py` → exit 0; `python oracle_verify_subtake.py` → exit 0; both "ALL VERIFICATIONS PASSED".
- `python -m pytest tests/test_oracle_verify_scripts.py -q -k "ldap or subtake"` → 2 passed.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0.

## Next task

- **None pending.** Repository fully green with 100% coverage (71899 passed). Resume only if a concrete issue is reported; reproduce it concretely before fixing (per reliability rules). `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
