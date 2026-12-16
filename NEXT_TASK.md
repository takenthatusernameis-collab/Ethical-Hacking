## Next Task

**No evidenced defect — repository fully green. Uncommitted this session: `tests/test_netbios_response_differential_property.py` (5 tests) plus handoff docs. HEAD is `de4dc55`; the controller commits.**

This session (Wed Dec 16 2026):
- Added an independent RFC 1001/1002 full-response oracle for `netbios._parse_nbns_response` (3,000 valid + 6,000 mutated + 3,000 hostile deterministic cases; 0 divergences). A temporary 50k-valid + 200k-mutated run also had 0 mismatches.
- No `ethscan/` source change. No defect found.
- Verified: new test 5 passed; existing NetBIOS tests 469 passed; full suite 71610 passed / 147 skipped / 0 failed; mypy 383 source files clean; ruff all checks passed; `check_readme.py` 54 commands, 0 drift; `git diff --check` clean.
- Re-verified README deterministic examples and the empty-target contract (oracle/postgresql in-band exit 0; other 41 target commands exit 2), and the S3 IPv6 example; all match.
- All existing `oracle_verify_*.py` scripts pass.

### Constraints honored
- No `ethscan/` source or behavior changes this session; only a new test plus handoff docs. Do not modify `.github/workflows/**`. `oracle`/`postgresql` empty-target handling and the `cli.py` unreachable defensive guard remain intentionally out of scope.

### Next task
- Add a standalone `oracle_verify_netbios.py` (runnable as `python3 oracle_verify_netbios.py`, no pytest) containing the same independent RFC 1001/1002 oracle used by the new test, then run a larger deterministic campaign (e.g., 100k valid structured messages + 100k mutated messages) and the hostile-input guard. Report 0 mismatches or fix a demonstrated divergence in `ethscan/netbios.py` with the smallest reversible change. Update `ORACLE_VERIFICATION_TARGET.md` with the totals.
- Reuse the oracle from `tests/test_netbios_response_differential_property.py` rather than re-deriving a divergent one; keep the generator deterministic and the runtime bounded. Do not weaken validation or add tolerance for malformed input; multiple NBSTAT answers remain unspecified and should stay excluded from the generator unless the behavior is explicitly defined first.
- If no standalone-script work is wanted, the equivalent next task is to extend the seeded pytest differential to the larger campaign and investigate any divergence.

### If future work is needed
- Pick a single bounded, high-value, verifiable improvement and reproduce it first. Do not speculate or weaken safety/validation controls. The repository is fully green; prefer a concrete gap (failing check/test or behavioral evidence vs documented contract) over speculative source changes.