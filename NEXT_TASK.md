# Next task

None blocking. Repository is fully green with no demonstrated gap.

## This session (Sun Nov 29 2026 — closed the missing-oracle-wrapper coverage gap)

Prior handoff assignment was "None blocking; repo fully green; do NOT fabricate work, add redundant tests, refactor do-not-repeat helpers, make empty/control-marker commits, or re-probe config/completion/stale/subtake." I re-verified the gate first-hand at the CURRENT HEAD (`ebca1b2`, clean, up to date with `origin/main`) and then closed a GENUINE, non-redundant gap.

First-hand verification at HEAD `ebca1b2` (before my change):
- `python -m pytest -q` -> 50180 passed, 147 skipped, 0 failed (198.18s).
- HEAD `ebca1b2` only edits the two handoff docs; `25b1924` added 6 `oracle_verify_*.py` scripts; `32ea103` fixed `ethscan/mongodb.py`; `b33925b` is the single initial commit with the full codebase.

Genuine gap (evidence):
- Convention: every `oracle_verify_*.py` has a matching `tests/test_oracle_verify_*.py` wrapper that runs its `verify_*()` mismatch checks inside the pytest gate (14 older scripts each had one).
- The 7 NEW oracle scripts (`memcached`, `mssql`, `ntp`, `postgresql`, `redis`, `snmp`, `ssh`) had NO wrapper and were referenced by NO test — their 2772 lines of independent verification ran only when a human ran the scripts manually (dead in CI). Real regression-coverage gap, not a redundant test.
- Each of the 7 passes standalone (`ALL VERIFICATIONS PASSED`, exit 0) and is import-safe (`if __name__ == "__main__"` guard; only stdlib + `ethscan.*` imports).

What changed:
- Added 7 wrapper files mirroring `test_oracle_verify_cidr.py`/`test_oracle_verify_whois.py`: `test_oracle_verify_{memcached,mssql,ntp,postgresql,redis,snmp,ssh}.py` (4+2+6+3+4+14+3 = 36 tests). No source or existing-test changes; 7 new files only; no commit (controller stages/commits).

## Approaches already tried / ruled out (do not repeat unchanged)
- `web._assess_web_server_version`: already property-tested; TASK.md says do not repeat.
- `fileio.sanitize_csv_cell` (CWE-1236): already property-tested — NOT a gap.
- `report`/`urlcheck`/`headers`/`version` formatters: hostile-contract-safe; no defect.
- Refactor of `_assess_web_server_version` dead-data/triplication: REJECTED (naive table lookup adds an unreachable branch that breaks the 100% branch-coverage gate).
- All prior fresh-angle sweeps (CSV injection, parser/formatter/assessor/CLI hostile sweeps, radix/target/hash/passwords/jwt/scanner/cidr/whois/s3/mac/nmap/tls/version/netbios/config/service/redis/cert/osdetect/wifi): clean; not repeated.
- Semantic-correctness hunt on vuln/tls/ssl/resolve/nmap/osdetect/trace/fuzz/brute/subdomains/target — clean; do not repeat on those functions.
- Byte-exact stdlib-oracle hunt of wire-format builders lacking `oracle_verify_*.py` — `mongodb`, `ldap`, `smb`, `netbios` all match spec; `mysql`/`ftp`/`smtp` assessed (no hand-rolled binary builder). Do not repeat on these functions.
- Property-test track exhausted (18 `*_property.py` files incl. embedded property tests in fileio/jwt/target/web). Do NOT add a duplicate property test.
- NEW this session: adding oracle wrappers is DONE for all 21 `oracle_verify_*.py` scripts (14 old + 7 new). Do NOT add more wrappers for these same scripts.

## Constraints / do-not-touch
- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col `finding` block after a blank separator); pinned by `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT "fix" it to be rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract. Do not add defensive coercion there.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry pre-existing BLE001 warnings — expected, out of scope. (The new `tests/test_oracle_verify_*.py` wrappers ARE inside the ruff/mypy gate and are clean.)
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent; do not force it green (that would weaken the assertion).
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).
- Do NOT re-probe `config.py`, `completion.py`, `stale.py`, `subtake.py` or the 13 semantic-hunt functions listed above.

## Environment / critical notes
- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8; `pyyaml` 6.0.3; `dnspython` 2.9.2; `setuptools` 78.1.1; `hashlib.md4` NOT available; `build` module installed (1.6.1); network available (PyPI reachable).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50216 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — HEAD advanced d297128 -> d3ff553 -> 25b1924 -> ebca1b2 across sessions.

## Next task
- None blocking. Repository is fully green (50216 passed, 147 skipped, 0 failed at HEAD `ebca1b2` + 7 new wrappers; mypy 313 files / ruff / check_readme clean) and the bounded task — wire the 7 untested `oracle_verify_*.py` scripts into the pytest gate — is complete.
- Precise next task (only if a genuine gap is demonstrated; do NOT fabricate): mutation-kill check the 7 new wrappers to prove non-vacuousness. For one representative helper per new script (e.g. `ethscan/redis._build_resp_array`, `ethscan/snmp._encode_length`, `ethscan/ssh._parse_ssh_banner`), inject a deliberate 1-line bug, confirm the matching `tests/test_oracle_verify_*.py` test FAILS, then restore the source and `rm -rf __pycache__ tests/__pycache__ ethscan/__pycache__` before re-running. Do NOT commit the injected bug; leave the tree clean. Do NOT add redundant tests, refactor explicitly-"do-not-repeat" helpers, or make empty/control-marker commits.