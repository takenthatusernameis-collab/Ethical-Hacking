# Next Task

## Current State
Repository fully green (unchanged by this session; no source, test, oracle, or README changes were required by the probe):
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` → 70338 passed, 147 skipped, 0 failed (baseline 70263; +75 from the previous session)
- TOTAL 100% coverage (16518 stmts, 6268 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` → Success: no issues in 375 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` → All checks passed
- `python3 check_readme.py` → 54 commands, 0 drift both directions
- `python3 oracle_verify_oracle.py` / `oracle_verify_target.py` → ALL VERIFICATIONS PASSED
- `git diff --check` clean

## Completed this session
- Executed the task assigned by the previous agent: the scoped probe of the `normalize_host`-based commands for the bare `host:port` non-numeric-port inconsistency, evidence-first and per command (all 43 target-taking commands invoked with `--target host:notaport`; per-module target-normalization functions called directly).
- Result: no command outside the already-fixed set requires the rejection. The reject set matches the README scope exactly: the URL-target commands (`web`, `headers`, `urlcheck`, `ssh`, `fuzz`) reject with `Port could not be cast to integer value as 'notaport'`; the protocol commands (`ftp`, `ldap`, `memcached`, `mongodb`, `mssql`, `mysql`, `netbios`, `ntp`, `redis`, `smb`, `smtp`, `snmp`) reject with `Invalid port 'notaport'`; `oracle`/`postgresql` keep the in-band contract (exit 0, `"error": "Invalid port 'notaport'"`).
- The remaining commands (`ssl`, `tls`, `brute`, `trace`, `scan`, `service`, `report`, `vuln`, `osdetect`, `s3`, `dns`, `cert`, `geo`, `whois`, `dnssec`, `stale`, `subdomains`, `subtake`, `recon`, `resolve`, `mac`, `ping`) ignore a bare `host:notaport` suffix (host/domain extracted) because their documented target forms carry no port; valid target ports are ignored by them too (codified for `ssl`: `tests/test_ssl.py:344`). `mac._normalize_target` is the sole outlier (keeps the raw target string).

## Next task
`ethscan/mac.py:_normalize_target` is the sole outlier: `_normalize_target("host:notaport")` returns `'host:notaport'` unchanged, while every other `normalize_host`-based command strips the single-colon suffix to the host part. Decide and align mac's bare-target handling with the family (strip like the others, or reject a non-numeric port like the protocol modules), mirroring any `oracle_verify_*.py` model if applicable, with unit + CLI tests, then rerun focused tests and the full gate. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
