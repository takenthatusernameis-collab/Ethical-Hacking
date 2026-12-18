# Next task

## Status: Repository fully green; oracle campaign now fully pytest-gated

This session closed the remaining oracle gating gap: 25 `oracle_verify_*.py` harnesses passed when run directly but had no corresponding `tests/test_oracle_verify_*.py`, so they were not part of the automated `pytest` regression gate. Added one test file per missing oracle (25 files, each asserting `oracle_verify_<module>.main() == 0`). Also brought the 3 non-conforming oracles (`cert`, `osdetect`, `ssl`) into the `main() -> int` convention (`osdetect` previously never exited non-zero on mismatch — silent-pass bug fixed). No `ethscan/` source changes. No implementation bugs found.

## Verification (this session, first-hand)

- `python -m pytest -q` → **71673 passed, 147 skipped, 0 failed**, exit 0 (325s). Baseline was 71648; the +25 is exactly the new oracle tests.
- All 51 `oracle_verify_*.py` harnesses pass when run directly (0 fail), and all 51 are now gated by `tests/test_oracle_verify_*.py` (171 passed).
- `python -m ruff check tests/ oracle_verify_*.py` → all passed.
- `check_readme.py` → 54 commands, 0 drift.
- `git status` → only the 25 new test files + 3 modified oracle files; no `ethscan/` source modifications.

### mypy note (pre-existing, not introduced this session)

`python -m mypy ethscan/ tests/` reports **86 errors in 12 root `oracle_verify_*.py` files** on the clean baseline too (87 before this session). These are pre-existing typing looseness in root oracle harnesses and were not introduced or worsened by this session. No new errors in any `tests/test_oracle_verify_*.py` file.

## What changed

- Added 25 `tests/test_oracle_verify_<module>.py` for: brute, cert, completion, config, cve, fileio, ftp, headers, ldap, netbios, nmap, oracle, osdetect, recon, report, s3, smtp, ssl, stale, tls, urlcheck, version, vuln, web, wifi.
- Modified `oracle_verify_cert.py`, `oracle_verify_osdetect.py`, `oracle_verify_ssl.py` to conform to `main() -> int`.
- Full oracle sweep now 51 pass / 0 fail, all gated in pytest.

## Next task

- **No remaining oracle campaign target.** The pure-helper oracle campaign is complete and now fully gated in pytest for all non-network-I/O modules that expose pure wire/parse helpers. `dns`, `fuzz`, `subdomains`, `subtake`, `trace` are network-I/O excluded by convention; `main` is a thin entry point with no pure helpers.
- If future work is needed, pick a single bounded, verifiable improvement outside the oracle campaign and reproduce it first. Do not fabricate work or re-run verification-only sessions as progress. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract.

## Out of scope

- `oracle`/`postgresql` empty-target handling (documented contract: exit 0, in-band error).
- Network-I/O modules (`dns`, `fuzz`, `subdomains`, `subtake`, `trace`) — excluded from the pure-helper campaign by convention.
- `main` — thin entry point, no pure helpers.
- The recurring `ethscan/cli.py:4318` "unreachable guard" note — inaccurate; line 4318 is a normal `format_config_report_csv(loaded)` call.

(End of file)
