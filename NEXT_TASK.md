# Next Task

## Current State
Repository fully green after this session's fix (Sun Dec 13 2026):
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` → 70338 passed, 147 skipped, 0 failed (baseline 70263; +75)
- TOTAL 100% coverage (16518 stmts, 6268 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` → Success: no issues in 375 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` → All checks passed
- `python3 check_readme.py` → 54 commands, 0 drift both directions
- `python3 oracle_verify_oracle.py` / `oracle_verify_target.py` → ALL VERIFICATIONS PASSED
- `git diff --check` clean

## Completed this session
- Fixed bare `host:port` non-numeric port handling in the 14 protocol modules' `_normalize_target` (`ftp`, `ldap`, `memcached`, `mongodb`, `mssql`, `mysql`, `netbios`, `ntp`, `oracle`, `postgresql`, `redis`, `smb`, `smtp`, `snmp`): the suffix is now checked unconditionally via `check_port`, so `redis --target host:notaport` is a usage error (exit 2, `Invalid port 'notaport'`) instead of an exit-0 probe of the literal host string; `oracle`/`postgresql` keep their in-band contract (exit 0, same message in `error`). Bracketed `[IPv6]:notaport` behaves the same; unbracketed IPv6 literals unchanged.
- Updated 22 codified old-behavior tests (12 files, incl. branch-gap files and the ftp curated table), added parametrized regression tests in `tests/test_target.py` and `tests/test_cli.py`, mirrored the oracle model in `oracle_verify_oracle.py`, and clarified the README port paragraph to name the exact command sets and both target forms.
- Mutation-verified: restoring the old `isdigit()` guard in redis makes the new tests fail; restored → pass.

## Next task
Probe the `normalize_host`-based commands for the same bare-port inconsistency, evidence-first and scoped per command: commands that read a port from the target only via a separate option (`ssl`/`tls`/`brute`/`trace` have `--port`; `scan`/`service`/`report`/`vuln`/`osdetect` have `--ports`) currently strip/ignore a bare `host:notaport` suffix (e.g. `normalize_host("host:notaport") == "host"`). For each such command, determine from its documented contract whether a non-numeric target port must be a usage error (as now for the scheme form in `web`/`ssh`) or is legitimately ignored (as codified for `s3`, which never reads the port); fix only a command where a concrete misleading-probe reproduces, one module at a time, mirroring any `oracle_verify_*.py` model and adding unit + CLI tests, then rerun focused tests and the full gate. Do not change `s3`/`dns`-style port-ignoring behavior without contradicting evidence. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
