# Next task

## This session (Sat Dec 05 2026 — oracle-verify osdetect pure helpers)

### What changed
- Added `oracle_verify_osdetect.py`: independent oracle for `ethscan.osdetect._match_os_from_banner`, `_match_os_from_ttl`, and `_match_os_from_behavior` over a hostile matrix (4302 cases).
- No source or test changes.

### Verified first-hand
- `python oracle_verify_osdetect.py` → 0 mismatches, ALL VERIFICATIONS PASSED.

### Precise next task
- Pick another NEW module lacking an oracle with non-trivial pure logic and write an independent oracle; change source only on a reproduced mismatch. Otherwise reproduce a concrete gap first.
