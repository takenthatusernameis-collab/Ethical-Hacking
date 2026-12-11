# Handoff

## This session (Fri Dec 11 2026)
No prior agent assignment existed (board empty; prior HANDOFF/NEXT_TASK said "None pending", repo fully green at 70081 passed). Re-verified baseline first-hand, audited every `_assess_*` helper against its caller's real input shape (the ldap dead-finding pattern from the prior session), and found + fixed a real false-positive defect in `ethscan/mongodb.py` (below). A second instance of the same pattern in `ethscan/mysql.py` was reproduced but deliberately left as the next task (one module at a time).

## What changed
- **`ethscan/mongodb.py` `_assess_buildinfo` old-version false positives (real defect, reproduced pre-fix)**: oldness was tested by substring (`any(x in v_lower for x in ('2.0','2.2','2.4','2.6'))`), so any version merely *containing* those digit pairs was flagged old: modern `4.2.6`, `7.2.0`, `8.2.0`, `5.2.2`, `12.6.0` all produced "Old MongoDB version detected", while genuinely-old odd minors `2.1`/`2.3`/`2.5` were missed. Fix: parse major/minor numerically (same pattern as sibling assessors in `mssql`/`postgresql`/`redis`) and flag `major < 2 or (major == 2 and minor <= 6)`, matching the documented "2.0-2.6" heuristic. Finding text unchanged.
- **`tests/test_mongodb.py`**: added parametrized assessor tests — 2.0–2.6 (all minors incl. 2.1/2.3/2.5) flagged; `2.8.0`, `3.6.23`, `4.2.6`, `5.2.2`, `6.0.14`, `7.2.0`, `8.2.0`, `12.6.0` not flagged — plus an end-to-end `run_mongodb` modern-version (`7.2.0`) no-old-finding test. 16 new tests total.

## What was actually verified (evidence)
- Repro pre-fix: `_assess_buildinfo({"version": v})` flagged `4.2.6`/`7.2.0`/`8.2.0`/`5.2.2`/`12.6.0` as old, missed `2.8.0` (fine) and odd 2.x minors. Post-fix: 2.0–2.6 flagged, all modern versions above clean; hostile shapes (int/float/bool/bytes/list/dict/None) never raise.
- Mutation check: restoring the pre-fix `mongodb.py` fails 9 of the 16 new tests; fixed file restored, all pass.
- `python -m pytest tests/test_mongodb.py tests/test_mongodb_hostile_sweep.py tests/test_all_assessors_hostile_contract.py -k "mongodb or assessor"` → 514 passed.
- `python -m pytest -q` (full) → **70097 passed, 147 skipped, 0 failed** (baseline 70081; +16 new).
- `python -m mypy ethscan/ tests/` → Success: no issues in 374 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0. `git diff --check` clean.
- Coverage: full branch-coverage run NOT repeated this session. Subset run (`--source=ethscan.mongodb` over mongodb+cli tests) shows missing lines only at pre-existing `59->74, 70->74, 99->101, 180, 194->206, 211->206` (target-parse/buildinfo branches covered by other files in the full run); none in the new block.

## Blockers
- None.

## Approaches already tried / ruled out (cumulative)
- Oracle verification campaign complete for offline-verifiable pure helpers.
- Mixed-type-key `sorted()` audit, hostile nested-subfield sweeps, CLI file-input hostile shapes, test-isolation reload pollution, per-key formatter hostile sweeps, all-formatter novel-shape probe: all closed with regression tests.
- Assessor-vs-caller shape audit (this session): ftp/smtp/snmp/ssh/web banner assessors receive the full banner they expect; memcached/redis/mssql/postgresql/ntp/oracle assessors parse numerically or report-only. Only `mongodb` (fixed) and `mysql` (next, below) used substring version matching. Do not re-probe the other assessors speculatively.
- Fabricating work or repeating verification-only sessions as progress: avoided per reliability rules 6/8.

## Next task
1. **MySQL assessor substring false positive (reproduced, not yet fixed)** — `ethscan/mysql.py:_assess_handshake` (line ~301). Probe evidence: `_assess_handshake({"server_version": "5.5.5-10.4.6-MariaDB"})` emits "Old MySQL version detected" because major parsed as 5 and `"4."` matches inside the `10.4.` MariaDB compat suffix — the `5.5.5-` prefix is MariaDB's standard MySQL-compat version prefix, so modern MariaDB servers are flagged old. Also `"5.7.4.1-log"` (contrived) flagged via `"4."`. Fix the same way as mongodb: parse leading major/minor numerically, flag `major < 5 or (major == 5 and minor <= 1)` (documented intent: 4.x/5.0/5.1), keep the MariaDB-detection finding, preserve hostile-shape behaviour (`str()` coercion, never raise). Add parametrized assessor tests (`5.0.x`/`5.1.x`/`4.x` flagged; `5.5.x`, `5.7.x`, `8.0.x`, `5.5.5-10.4.6-MariaDB`, `10.4.6-MariaDB` not flagged) + one end-to-end `run_mysql` test. Mutation-check, then focused tests, full pytest/mypy/ruff/check_readme.
2. **Oracle README drift (doc-only, after the MySQL fix)** — `README.md:63` claims `oracle` "flags old versions (major < 12, i.e. Oracle 11g and earlier)", but `ethscan/oracle.py:_assess_version` (lines 326–340) deliberately never assesses: the Accept-packet version is the negotiated TNS *protocol* version (integer, e.g. `317`/`1007`), not the DB version, and `tests/test_oracle.py:1624` (`test_assess_version_tns_protocol_versions`) asserts no "Old Oracle" finding. Fix the README sentence to match code (reports the TNS protocol version; no old-version flagging — DB version would require authenticated queries). README-only; rerun `check_readme.py`.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.
- Do not modify `.github/workflows/**`; do not commit manually.
