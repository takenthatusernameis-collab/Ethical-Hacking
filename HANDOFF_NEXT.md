# Handoff

## This session (Fri Dec 11 2026)
Executed the prior session's assigned next tasks: (1) fixed the reproduced MySQL assessor substring false positive in `ethscan/mysql.py`, and (2) fixed the Oracle README drift. Both were done one bounded change at a time with mutation/repro evidence. No other modules touched.

## What changed
- **`ethscan/mysql.py` `_assess_handshake` old-version false positives (real defect, reproduced pre-fix)**: oldness for major==5 was tested by substring (`"5.0."/"5.1."/"4." in v_lower`), so modern `5.5.5-10.4.6-MariaDB` (MariaDB's standard `5.5.5-` MySQL-compat prefix; the `"4."` came from the real `10.4.` suffix) and `5.7.4.1-log` were flagged "Old MySQL version detected", while bare `"5"` was missed. Fix: parse leading major/minor numerically from the pre-`-` portion and flag `major < 5 or (major == 5 and minor <= 1)` (documented 4.x/5.0/5.1 intent), matching the mongodb fix pattern. MariaDB detection and the `str()` hostile coercion are preserved; the unparseable-leading-version substring fallback (e.g. `foo-5.0.bar`, `b'5.0.0'`) is deliberately kept so `test_assess_handshake_unparseable_version_marker` and hostile-bytes behaviour are unchanged. Dead `major == 4` defensive branch removed. Finding text unchanged.
- **`tests/test_mysql.py`**: added parametrized assessor tests — `4.x`/`5.0.x`/`5.1.x`/`5`/`4` flagged; `5.5.44`, `5.6.51`, `5.7.44`, `5.7.4.1-log`, `8.0.36`, `8`, `5.5.5-10.4.6-MariaDB`, `5.5.5-10.11.2-MariaDB`, `10.4.6-MariaDB`, `10.11.2-MariaDB` not flagged — plus unparseable-without-marker (`unknown-build`) not flagged, and an end-to-end `run_mysql` MariaDB-compat-prefix test (MariaDB finding kept, no old finding). 20 new tests total.
- **`README.md:63` Oracle drift (doc-only)**: claimed `oracle` "flags old versions (major < 12, i.e. Oracle 11g and earlier)", but `ethscan/oracle.py:_assess_version` deliberately never assesses (Accept-packet `version` is the negotiated TNS protocol version integer, e.g. 317/1007; `tests/test_oracle.py:1624` asserts no "Old Oracle" finding). Sentence corrected to match code: version reported as-is, no old-version assessment, DB version would require authenticated queries. No `11g`/`Old Oracle` claims remain in README or `ethscan/`.

## What was actually verified (evidence)
- Repro pre-fix: `_assess_handshake({"server_version": "5.5.5-10.4.6-MariaDB"})` and `"5.7.4.1-log"` emitted "Old MySQL version detected"; bare `"5"` did not. Post-fix: both modern versions clean (MariaDB finding kept), `4.x`/`5.0`/`5.1`/`5` flagged, hostile shapes (int/float/bool/bytes/list/dict/None) never raise and match pre-fix behaviour.
- Mutation check: restoring pre-fix `ethscan/mysql.py` fails 4 of the 20 new tests (`[5]`, `[5.7.4.1-log]`, `[mariadb-compat-10.4]`, end-to-end MariaDB test); fixed file restored, all pass.
- `python -m pytest tests/test_mysql.py tests/test_mysql_hostile_sweep.py tests/test_mysql_branch_gaps.py tests/test_mysql_handshake_property.py tests/test_mysql_formatter_hostile_sweep.py tests/test_all_assessors_hostile_contract.py -q` → 630 passed.
- `python -m pytest -q` (full) → **70117 passed, 147 skipped, 0 failed** (baseline 70097; +20 new).
- `python -m mypy ethscan/ tests/` → Success: no issues in 374 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0. `git diff --check` clean.
- Coverage: branch-coverage subset run (`--branch --source` via include on `ethscan/mysql.py`, over mysql + hostile-sweep + assessor-contract tests) → `ethscan/mysql.py` 100% (237 stmts, 90 branches, 0 missing). Full-repo coverage run NOT repeated this session; only `mysql.py` changed and it is at 100% branch coverage in the subset.

## Blockers
- None.

## Approaches already tried / ruled out (cumulative)
- Oracle verification campaign complete for offline-verifiable pure helpers.
- Mixed-type-key `sorted()` audit, hostile nested-subfield sweeps, CLI file-input hostile shapes, test-isolation reload pollution, per-key formatter hostile sweeps, all-formatter novel-shape probe: all closed with regression tests.
- Assessor-vs-caller shape audit (prior session): ftp/smtp/snmp/ssh/web banner assessors receive the full banner they expect; memcached/redis/mssql/postgresql/ntp/oracle assessors parse numerically or report-only. Substring version matching existed only in `mongodb` (fixed prior session) and `mysql` (fixed this session — the only remaining substring old-version check is mysql's unparseable-leading fallback). Do not re-probe the other assessors speculatively.
- README old-version thresholds cross-checked this session against code: redis `major < 7`, mssql `major < 12`, postgresql `major < 10`, memcached `< 1.5`, ntp `version < 4`, mysql `4.x/5.0/5.1`, mongodb `2.0-2.6` — all match. Oracle was the only drift.
- Fabricating work or repeating verification-only sessions as progress: avoided per reliability rules 6/8.

## Next task
1. **Memcached single-component version miss (reproduced, not yet fixed)** — `ethscan/memcached.py:_assess_version` (line ~220): `int(str(version).split(".")[1])` raises `IndexError` for a bare `"1"`, which is swallowed by the `except (ValueError, AttributeError, IndexError): pass`, so `_assess_version("1")` reports the version but emits no old-version finding even though `1` (minor absent ⇒ 0) is `< 1.5` under the documented heuristic and `1.4.0` is correctly flagged. Probe evidence this session: `"1"` → no finding; `"1.4.0"` → flagged; `"2"` → correctly no finding. Sibling assessors handle bare majors correctly (`redis "6"`, `postgresql "9"`, `mongodb "2"` all flagged; mysql `"5"` now flagged). Fix the same way as mongodb/mysql: default missing minor to 0 (`minor = int(parts[1]) if len(parts) > 1 else 0`), flag `major < 1 or (major == 1 and minor < 5)`, preserve hostile-shape never-raise behaviour. Add tests (`"1"` and `"1.4"`/`"1.4.0"`/`"0.9"` flagged; `"1.5"`/`"1.6.0"`/`"2"`/`"2.0"` not flagged) + mutation check, then focused + full gates. Note real memcached banners are always dotted, so this is a contrived-shape correctness fix — keep it small; if judged not worth changing, record that decision in the handoff instead of churning.
2. If the memcached item is judged not worth it, the remaining substantive area is a README-vs-code drift audit of non-threshold descriptive claims (e.g. per-command "detects X / flags Y" clauses beyond old-version thresholds) — verify each against its assessor code/tests before editing; do not fabricate findings.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.
- Do not modify `.github/workflows/**`; do not commit manually.
