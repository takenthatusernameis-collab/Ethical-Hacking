# Next task

## This session (Sat Dec 05 2026 — oracle-verify cve pure helpers)

### What changed
- Added `oracle_verify_cve.py`: independent oracle for `ethscan.cve._is_cache_valid` and `ethscan.cve._extract_cve_summary` over a hostile input matrix (~5000 CVE-shaped cases + 2000 cache entries).
- No source or test changes.

### Verified first-hand
- `python oracle_verify_cve.py` → 0 mismatches, ALL VERIFICATIONS PASSED.
- `python -m ruff check oracle_verify_cve.py` → All checks passed.
- `python -m mypy oracle_verify_cve.py` → Success: no issues found.

### Precise next task
- Pick another NEW module lacking an oracle with non-trivial pure logic (e.g. `osdetect._match_os_from_ttl` / `_match_os_from_behavior`) and write an independent oracle; change source only on a reproduced mismatch. Otherwise reproduce a concrete gap first.
