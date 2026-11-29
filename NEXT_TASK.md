# Next task

None blocking. Repository is fully green with no demonstrated gap.

## This session (Sun Nov 29 2026 — first-hand full-gate re-verification at HEAD d3ff553 + semantic-correctness bug hunt)

Prior handoff assignment was "None blocking; repo fully green; do NOT fabricate work, add redundant tests, refactor do-not-repeat helpers, make empty/control-marker commits, or re-probe config/completion/stale/subtake." I executed it: re-verified the gate first-hand at the CURRENT HEAD (prior handoff was for d297128; HEAD is now d3ff553) and ran a genuinely new angle — a SEMANTIC-correctness bug hunt (distinct from the prior hostile-shape sweeps) — rather than inventing work.

First-hand verification at HEAD `d3ff553` (working tree clean, up to date with `origin/main`):
- `python -m pytest -q` -> 50179 passed, 147 skipped, 0 failed (197.21s).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 306 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions.
- `git log`: HEAD `d3ff553` only edits the two handoff docs; `b33925b` is the single initial commit with the full codebase.

New durable finding — semantic-correctness bug hunt (NOT a hostile-shape sweep; do NOT repeat on these functions). No confirmed defect; verified correct against stdlib oracles / hand-computed expectations with concrete reproducers run:
- `vuln.version_in_range`/`_version_tuple`/`_pad_versions`; `tls._resolve_version`/`_validate_ciphers`/`_truncate`; `ssl._parse_cert`/`_estimate_key_size`; `resolve._is_ip_address`; `nmap._parse_port`; `osdetect._match_os_from_ttl`; `trace._fmt_rtt`/`_extract_hop_ips`; `fuzz._is_finding_status`/`_join_url`; `brute._default_port`; `subdomains._extract_subdomains`; `target.normalize_host`.
- No `NotImplementedError`/TODO/FIXME in `ethscan/` (only legitimate protocol "placeholder" comments).

## Approaches already tried / ruled out (do not repeat unchanged)
- `web._assess_web_server_version`: already property-tested; TASK.md says do not repeat.
- `fileio.sanitize_csv_cell` (CWE-1236): already property-tested — NOT a gap.
- `report`/`urlcheck`/`headers`/`version` formatters: hostile-contract-safe; no defect.
- Refactor of `_assess_web_server_version` dead-data/triplication: REJECTED (marginal; naive table lookup adds an unreachable branch that breaks the 100% branch-coverage gate).
- All prior fresh-angle sweeps (CSV injection, parser/formatter/assessor/CLI hostile sweeps, radix/target/hash/passwords/jwt/scanner/cidr/whois/s3/mac/nmap/tls/version/netbios/config/service/redis/cert/osdetect/wifi): clean; not repeated.
- NEW this session: semantic-correctness hunt on vuln/tls/ssl/resolve/nmap/osdetect/trace/fuzz/brute/subdomains/target — clean; do not repeat on those functions.
- Property-test track exhausted (18 `*_property.py` files incl. embedded property tests in fileio/jwt/target/web). Do NOT add a duplicate property test.

## Constraints / do-not-touch
- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col `finding` block after a blank separator); pinned by `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT "fix" it to be rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract. Do not add defensive coercion there.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry pre-existing BLE001 warnings — expected, out of scope.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent; do not force it green (that would weaken the assertion).
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).
- Do NOT re-probe `config.py`, `completion.py`, `stale.py`, `subtake.py` (read in full in a prior session; no defect) or the 13 functions listed above (semantic hunt clean this session).

## Environment / critical notes
- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8; `pyyaml` 6.0.3; `dnspython` 2.9.2; `setuptools` 78.1.1; `hashlib.md4` NOT available; `build` module installed (1.6.1); network available (PyPI reachable).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50179 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale (this session's HEAD had advanced d297128 -> d3ff553).

## Next task
- None blocking. Repository is fully green with 100% coverage and no demonstrated gap (50179 passed, 147 skipped, 0 failed; mypy/ruff/check_readme clean). Do NOT add redundant tests, refactor explicitly-"do-not-repeat" helpers, or make empty/control-marker commits.
- Precise bounded next task (genuinely new angle, highest remaining bug risk): a SEMANTIC-correctness hunt of the hand-rolled wire-format / protocol message builders that have NOT had a semantic hunt and lack an `oracle_verify_*.py`: `mongodb.py`, `mssql.py`, `mysql.py`, `postgresql.py`, `redis.py`, `memcached.py`, `ssh.py`, `ftp.py`, `smtp.py`, `ntp.py`, `snmp.py`, `ldap.py`, `smb.py`, `netbios.py`. Verify each builder's byte layout against the protocol spec with a stdlib oracle (e.g. `struct`) and a concrete reproducer; fix + add a regression test ONLY if a real defect is reproduced. If none, record the negative finding in HANDOFF_NEXT.md and hand off — do not fabricate.
- Constraints: `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually; the workflow controller stages and commits.