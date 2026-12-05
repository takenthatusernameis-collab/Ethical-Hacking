# Next task

## This session (Sat Dec 05 2026 — oracle-verify vuln pure helpers)

### What changed
- Added `oracle_verify_vuln.py`: independent oracle for 14 `ethscan.vuln` pure helpers over a hostile matrix (~12,000+ cases per function family).
- No source or test changes.

### Verified first-hand
- `python oracle_verify_vuln.py` → 0 mismatches, ALL VERIFICATIONS PASSED.

### Precise next task
- Pick another NEW module lacking an oracle with non-trivial pure logic and write an independent oracle; change source only on a reproduced mismatch. Otherwise reproduce a concrete gap first.