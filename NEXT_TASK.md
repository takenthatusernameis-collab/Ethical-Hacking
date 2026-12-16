## Next Task

**No evidenced defect — repository fully green. Working tree clean (HEAD `1a74a8e`, up to date with `origin/main`).**

This session (Wed Dec 16 2026):
- Verified the previously assigned NetBIOS oracle task end-to-end: `python3 oracle_verify_netbios.py` → **0 mismatches, exit 0** (100,000 valid + 100,000 seeded mutations + 30,000 hostile buffers).
- Re-confirmed `python3 check_readme.py` → **54 commands, 0 drift, exit 0**.
- No `ethscan/` source or behavior changes; no new files needed. `oracle_verify_netbios.py` and the `ORACLE_VERIFICATION_TARGET.md` NetBIOS section are already committed.

### Constraints honored
- No speculative source changes, no validation weakening, no added tolerance for malformed input.
- Multiple NBSTAT answers remain unspecified/excluded.
- Do not modify `.github/workflows/**`.

### Next task
- **Only act on a concrete gap:** a failing test/check, or behavioral evidence vs. the documented contract (e.g., a README example mismatch). Reproduce it first, then apply the smallest reversible fix.
- If no concrete gap exists, no work is needed — do not add speculative oracle scripts or source changes merely to stay active.
- Optional bounded candidate (only after a concrete gap is reproduced): standalone oracle verification for a pure-helper module that lacks an `oracle_verify_*.py` script.
