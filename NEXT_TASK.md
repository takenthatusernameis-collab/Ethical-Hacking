# Next Task

## Current State
Repository fully green (Fri Dec 11 2026):
- `pytest -q` → 70097 passed, 147 skipped, 0 failed
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean; changed files: `ethscan/mongodb.py`, `tests/test_mongodb.py`, handoff docs
- Branch coverage: full run NOT repeated this session; subset run shows no missing lines in the changed block (missing lines are pre-existing, covered by other test files in a full run)

## Completed this session (do not re-probe speculatively)
- **MongoDB old-version false-positive fix** (`ethscan/mongodb.py:_assess_buildinfo`): oldness was a substring test (`'2.0'/'2.2'/'2.4'/'2.6' in v_lower`), flagging modern `4.2.6`, `7.2.0`, `8.2.0`, `5.2.2`, `12.6.0` as old and missing odd 2.x minors. Now parses major/minor numerically and flags `major < 2 or (major == 2 and minor <= 6)`; finding text unchanged. 16 new tests in `tests/test_mongodb.py` (mutation-verified: 9 fail pre-fix).
- **Assessor-vs-caller audit**: every other `_assess_*` helper receives the input shape it expects (banner assessors get full banners; memcached/redis/mssql/postgresql/ntp parse numerically; oracle is report-only by design). Only mysql remains on substring matching — see next task.

## Next Task
1. **Fix the MySQL assessor substring false positive** (`ethscan/mysql.py:_assess_handshake`, ~line 301). Reproduced evidence: `_assess_handshake({"server_version": "5.5.5-10.4.6-MariaDB"})` → "Old MySQL version detected (potentially unsupported)" because major parses as 5 and `"4."` substring-matches inside the `10.4.` suffix; the `5.5.5-` prefix is MariaDB's standard MySQL-compat prefix, so modern MariaDB servers are flagged old (contrived `"5.7.4.1-log"` also flags). Fix like the mongodb fix: numeric leading major/minor, flag `major < 5 or (major == 5 and minor <= 1)`, keep MariaDB detection and hostile-shape coercion. Tests: `4.x`/`5.0.x`/`5.1.x` flagged; `5.5.44`, `5.7.44`, `8.0.36`, `5.5.5-10.4.6-MariaDB`, `10.4.6-MariaDB` not flagged; plus one end-to-end `run_mysql` test. Mutation-check, then focused + full gates.
2. **Oracle README drift (after MySQL)** — `README.md:63` claims `oracle` flags old versions (major < 12 / Oracle 11g), but `ethscan/oracle.py:_assess_version` never assesses (Accept version is the integer TNS protocol version, e.g. 317/1007; `tests/test_oracle.py:1624` asserts no "Old Oracle" finding). Correct the README sentence to match the code. README-only change.

## Constraints
- Reproduce a concrete gap first (done for both items above — evidence in HANDOFF_NEXT.md)
- Apply the smallest safe fix; one module at a time
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md history); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
