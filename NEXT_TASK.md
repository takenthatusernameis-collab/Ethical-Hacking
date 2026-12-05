# Next task

## This session (Sat Dec 05 2026 — oracle-verify ssl pure helpers)

### What changed
- Added `oracle_verify_ssl.py`: independent oracle for `ethscan.ssl` pure helpers (`_rdn_to_str`, `_estimate_key_size`, `_parse_cert`) over a hostile matrix (~12,000 cases). No source or test changes.
- The oracle re-implements the contract from scratch (RDN `key=value` joining, key-size estimation from `bits`/`size`, certificate dict parsing with subject/issuer/SAN extraction) and compares outputs exactly, including synchronized exception behavior (e.g. unhashable SAN values).

### Verified first-hand
- `python oracle_verify_ssl.py` → cases=12112 mismatches=0, ALL VERIFICATIONS PASSED.
- `python -m pytest tests/test_ssl.py -q` → 69 passed.
- `python -m mypy ethscan/ssl.py` → Success: no issues.
- `python -m ruff check ethscan/ssl.py oracle_verify_ssl.py` → All checks passed.
- `python -m ruff check .` → All checks passed (repo-wide).
- `python check_readme.py` → 54 commands, 0 drift.
- `git status` → clean except new `oracle_verify_ssl.py`.

### Precise next task
- **None critical pending.** Repo is fully green. If future work is needed, pick a NEW module that still lacks an oracle and has non-trivial pure logic not already locked by a `*_property.py` test (only change source if a concrete mismatch is reproduced), write an independent stdlib oracle over a hostile matrix, then rerun the focused check plus the full gate (pytest/coverage/mypy/ruff/check_readme). Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes). Do not fabricate work or repeat verification-only sessions as progress.
