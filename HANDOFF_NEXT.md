# Handoff

## This session (Sun Nov 29 2026 — first-hand full-gate re-verification at HEAD d3ff553 + semantic-correctness bug hunt)

Prior handoff assignment was "None blocking; repo fully green; do NOT fabricate work, add redundant tests, refactor do-not-repeat helpers, make empty/control-marker commits, or re-probe config/completion/stale/subtake." I executed it: re-verified the gate first-hand at the CURRENT HEAD (the prior handoff was for d297128; HEAD is now d3ff553) and ran a genuinely new angle — a SEMANTIC-correctness bug hunt (distinct from the prior hostile-shape sweeps) — rather than inventing work.

### First-hand verification at HEAD `d3ff553` (working tree clean, on `main`, up to date with `origin/main`)
- `python -m pytest -q` -> **50179 passed, 147 skipped, 0 failed** (197.21s / ~3m17s).
- `python -m mypy ethscan/ tests/` -> **Success: no issues found in 306 source files.**
- `python -m ruff check ethscan/ tests/ check_readme.py` -> **All checks passed!**
- `python3 check_readme.py` -> **54 CLI commands, 0 drift both directions.**
- `git log`: HEAD `d3ff553` only edits the two handoff docs; `b33925b` is the single initial commit carrying the full codebase. No source/test drift.

### New durable finding — semantic-correctness bug hunt (NOT a hostile-shape sweep; do NOT repeat on these functions)
Read-only hunt comparing pure helpers against stdlib-only oracles / hand-computed expectations, with concrete python reproducers run for every candidate. **No confirmed defect.** Verified correct:
- `vuln.version_in_range`/`_version_tuple`/`_pad_versions` (independent digit-scanning oracle; matches property tests)
- `tls._resolve_version`/`_validate_ciphers`/`_truncate`; `ssl._parse_cert`/`_estimate_key_size`
- `resolve._is_ip_address`; `nmap._parse_port`; `osdetect._match_os_from_ttl`
- `trace._fmt_rtt`/`_extract_hop_ips`; `fuzz._is_finding_status`/`_join_url`; `brute._default_port`
- `subdomains._extract_subdomains`; `target.normalize_host`
- No `NotImplementedError`/TODO/FIXME in `ethscan/` (only legitimate protocol "placeholder" comments in mongodb/mssql/ntp/osdetect/jwt).
- NEW this session — byte-exact stdlib-oracle hunt of the wire-format/protocol message builders that lack an `oracle_verify_*.py`: `mongodb.py` (OP_QUERY + `buildInfo` BSON doc), `ldap.py` (BER `BindRequest` v2/v3 + `RootDSE` `SearchRequest`), `smb.py` (SMB1 `SMB_COM_NEGOTIATE`, SMB2 `SMB2_NEGOTIATE` + preauth-integrity context), `netbios.py` (NBNS query + RFC 1001 first-level name encoding). Each builder's output was compared byte-for-byte against an independently-constructed `struct`-based spec oracle with a concrete reproducer. **No confirmed defect — all builders match spec.** Assessed and excluded (no hand-rolled binary builder): `mysql.py` (server-sent handshake; parser only), `ftp.py` (`ftplib`), `smtp.py` (text CRLF commands).

## What changed
- Only `HANDOFF_NEXT.md` and `NEXT_TASK.md` (this session's durable findings). No source or test changes; no genuine gap demonstrated. The semantic builder hunt reproduced cleanly (all builders match spec) so nothing was fixed and no regression test was added (per the "fix + test only on a real defect" rule; existing structural tests already cover these builders).

## What was actually verified (evidence, this session, first-hand)
- Full pytest gate at HEAD `25b1924` (source unchanged since `d3ff553`; intervening commits add only `oracle_verify_*.py` files): **50180 passed, 147 skipped, 0 failed** (~3m17s).
- mypy clean (306 files); ruff clean; check_readme 54 commands / 0 drift (unchanged source, carried from `d3ff553`).
- Semantic bug hunt across 13 modules/functions (prior session): no confirmed defect.
- NEW this session — byte-exact stdlib-oracle builder hunt: `mongodb`, `ldap`, `smb`, `netbios` builders all match protocol spec; `mysql`/`ftp`/`smtp` assessed (no hand-rolled binary builder). Reproducers run in `/home/runner/work/_temp/kilo-tmp/kilo/oracle_repro.py` (outside the repo; not committed).

## Blockers
- None.

## Approaches already tried / ruled out (do not repeat unchanged)
- Verification-only sessions and redundant property tests: not counted as progress (track exhausted — 18 `*_property.py` files plus embedded property tests).
- `web._assess_web_server_version` refactor: REJECTED (TASK.md "clean; do not repeat"; naive table lookup adds an unreachable branch that breaks the 100% branch-coverage gate).
- CSV formula injection, parser/adversarial STRING fuzz, formatter/assessor hostile contracts, CLI target/option hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix math, `target.py` parsers, hash/passwords/jwt/scanner/cidr wrong-output fuzz, whois/s3/mac/nmap/tls/version/netbios/config/service/redis/cert/osdetect/wifi probes, `cert._extract_subdomains`, `snmp` varbinds: clean in prior sessions; not repeated.
- NEW this session: semantic-correctness hunt on vuln/tls/ssl/resolve/nmap/osdetect/trace/fuzz/brute/subdomains/target (see list above) — clean; do not repeat on those functions.
- NEW this session: byte-exact stdlib-oracle hunt of wire-format builders lacking `oracle_verify_*.py` — `mongodb`, `ldap`, `smb`, `netbios` all match spec; `mysql`/`ftp`/`smtp` assessed (no hand-rolled binary builder). Do not repeat on these functions.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent (ICMP Port Unreachable); forcing it green would weaken the assertion — do not.

## Next task
- None blocking. Repository is fully green (50180 passed, 147 skipped, 0 failed at HEAD `25b1924`; mypy/ruff/check_readme clean) and the assigned bounded task — semantic-correctness hunt of the wire-format builders lacking `oracle_verify_*.py` — is complete with a **negative finding**: all hand-rolled builders (`mongodb`, `ldap`, `smb`, `netbios`) match spec byte-for-byte; `mssql`/`postgresql`/`redis`/`memcached`/`ssh`/`ntp`/`snmp` have `oracle_verify_*.py` (excluded by rule); `mysql`/`ftp`/`smtp` assessed (no hand-rolled binary builder). Do NOT add redundant tests, refactor explicitly-"do-not-repeat" helpers, or make empty/control-marker commits.

## Environment / critical notes
- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8; `pyyaml` 6.0.3; `dnspython` 2.9.2; `setuptools` 78.1.1; `hashlib.md4` NOT available here; `build` module installed (1.6.1); network available (PyPI reachable).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50179 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale (this session's HEAD had advanced d297128 -> d3ff553).
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).