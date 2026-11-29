# Handoff

## This session (Sun Nov 29 2026 — closed the missing-oracle-wrapper coverage gap)

Prior handoff assignment was "None blocking; repo fully green; do NOT fabricate work, add redundant tests, refactor do-not-repeat helpers, make empty/control-marker commits, or re-probe config/completion/stale/subtake." I re-verified the gate first-hand at the CURRENT HEAD (`ebca1b2`, working tree clean, up to date with `origin/main`) and then found and closed a GENUINE, non-redundant gap rather than inventing work.

### First-hand verification at HEAD `ebca1b2` (before my change)
- `python -m pytest -q` -> **50180 passed, 147 skipped, 0 failed** (198.18s).
- HEAD `ebca1b2` only edits the two handoff docs; `25b1924` added 6 `oracle_verify_*.py` scripts (memcached, mssql, ntp, postgresql, redis, snmp, ssh — 2772 lines); `32ea103` fixed `ethscan/mongodb.py` + test; earlier commits added the other oracle scripts. `b33925b` is the single initial commit with the full codebase.

### Genuine gap found (evidence)
- The repo convention: every `oracle_verify_*.py` has a matching `tests/test_oracle_verify_*.py` wrapper that runs its `verify_*()` mismatch checks inside the pytest gate (14 older scripts each had one).
- The 7 NEW oracle scripts (`memcached`, `mssql`, `ntp`, `postgresql`, `redis`, `snmp`, `ssh`) had **NO** wrapper and were referenced by **no** test (`grep -rl` over `tests/` returned nothing). Their 2772 lines of independent verification ran only when a human manually executed the scripts — effectively dead in CI. This is a real regression-coverage gap, not a redundant test.
- Confirmed each of the 7 scripts passes standalone (`python oracle_verify_<x>.py` -> `ALL VERIFICATIONS PASSED`, exit 0) and is import-safe (all guarded by `if __name__ == "__main__":`, only stdlib + `ethscan.*` imports).

### What changed
- Added 7 wrapper files mirroring the existing `test_oracle_verify_cidr.py`/`test_oracle_verify_whois.py` pattern (import `verify_*` from the oracle module, `_fail_on_mismatches` helper, one test per function, `pytest.main` guard):
  - `tests/test_oracle_verify_memcached.py` (4 tests)
  - `tests/test_oracle_verify_mssql.py` (2 tests)
  - `tests/test_oracle_verify_ntp.py` (6 tests)
  - `tests/test_oracle_verify_postgresql.py` (3 tests)
  - `tests/test_oracle_verify_redis.py` (4 tests)
  - `tests/test_oracle_verify_snmp.py` (14 tests)
  - `tests/test_oracle_verify_ssh.py` (3 tests)
- **No source or existing-test changes.** Only 7 new files (36 new tests). No commit made (workflow controller stages/commits).

## What was actually verified (evidence, this session, first-hand)
- New wrappers in isolation: `pytest` -> **36 passed** (0.24s).
- `ruff check` on the 7 new files -> **All checks passed!**
- `mypy` on the 7 new files -> **Success: no issues found in 7 source files.**
- FULL gate at HEAD + my change: `python -m pytest -q` -> **50216 passed, 147 skipped, 0 failed** (198.22s; +36 vs prior 50180).
- `python -m mypy ethscan/ tests/` -> **Success: no issues found in 313 source files** (was 306; +7).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> **All checks passed!**
- `python3 check_readme.py` -> **54 CLI commands, 0 drift both directions.**
- `git status --short` -> only the 7 new untracked test files; no source/temp changes.

## Blockers
- None.

## Approaches already tried / ruled out (do not repeat unchanged)
- Verification-only sessions and redundant property tests: not counted as progress (track exhausted — 18 `*_property.py` files plus embedded property tests).
- `web._assess_web_server_version` refactor: REJECTED (TASK.md "clean; do not repeat"; naive table lookup adds an unreachable branch that breaks the 100% branch-coverage gate).
- CSV formula injection, parser/adversarial STRING fuzz, formatter/assessor hostile contracts, CLI target/option hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix math, `target.py` parsers, hash/passwords/jwt/scanner/cidr wrong-output fuzz, whois/s3/mac/nmap/tls/version/netbios/config/service/redis/cert/osdetect/wifi probes, `cert._extract_subdomains`, `snmp` varbinds: clean in prior sessions; not repeated.
- Semantic-correctness hunt on vuln/tls/ssl/resolve/nmap/osdetect/trace/fuzz/brute/subdomains/target: clean; do not repeat on those functions.
- Byte-exact stdlib-oracle hunt of wire-format builders lacking `oracle_verify_*.py` — `mongodb`, `ldap`, `smb`, `netbios` all match spec; `mysql`/`ftp`/`smtp` assessed (no hand-rolled binary builder). Do not repeat on these functions.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent (ICMP Port Unreachable); forcing it green would weaken the assertion — do not.
- NEW this session: adding oracle wrappers is now DONE for all 21 `oracle_verify_*.py` scripts (14 old + 7 new). Do NOT add more wrappers for these same scripts.

## Next task
- None blocking. Repository is fully green (50216 passed, 147 skipped, 0 failed at HEAD `ebca1b2` + 7 new wrappers; mypy/ruff/check_readme clean) and the bounded task — wire the 7 untested `oracle_verify_*.py` scripts into the pytest gate — is complete.
- Precise next task (only if a genuine gap is demonstrated, do NOT fabricate): **mutation-kill check the 7 new wrappers to prove they are non-vacuous.** For one representative helper per new script (e.g. `ethscan/redis._build_resp_array`, `ethscan/snmp._encode_length`, `ethscan/ssh._parse_ssh_banner`), inject a deliberate 1-line bug, confirm the matching `tests/test_oracle_verify_*.py` test FAILS, then restore the source and `rm -rf __pycache__ tests/__pycache__ ethscan/__pycache__` before re-running (stale `.pyc` can mask a restore). This validates the new regression net actually catches regressions. Do NOT commit the injected bug; leave the tree clean.
- Do NOT add redundant tests, refactor explicitly-"do-not-repeat" helpers, or make empty/control-marker commits.

## Environment / critical notes
- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8; `pyyaml` 6.0.3; `dnspython` 2.9.2; `setuptools` 78.1.1; `hashlib.md4` NOT available here; `build` module installed (1.6.1); network available (PyPI reachable).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50216 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale (HEAD advanced d297128 -> d3ff553 -> 25b1924 -> ebca1b2 across sessions).
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).