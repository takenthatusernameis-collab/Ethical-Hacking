# Next task

## This session (Sat Dec 05 2026 — oracle-verify cert pure helpers)

### What changed
- Added `oracle_verify_cert.py`: independent oracle for `ethscan.cert` pure helpers (`_normalize_target`, `_is_cache_valid`, `_extract_subdomains`) over hostile matrices. No source or test changes.

### Verified first-hand
- `python oracle_verify_cert.py` → 0 mismatches, ALL VERIFICATIONS PASSED.
- `python -m ruff check ethscan/cert.py oracle_verify_cert.py` → All checks passed.
- `python -m mypy ethscan/cert.py` → Success: no issues.

### Precise next task
- Pick another NEW module lacking an oracle with non-trivial pure logic (e.g. `dns._normalize_domain` / `resolve_a_records`, `headers._parse_security_headers`, `subtake._fingerprint_service`, `wifi._parse_scan_output`) and write an independent oracle; change source only on a reproduced mismatch.
