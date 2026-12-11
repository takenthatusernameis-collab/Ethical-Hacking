# Next Task

## Current State
Repository fully green (Fri Dec 11 2026):
- `pytest -q` → 70117 passed, 147 skipped, 0 failed
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean; changed files: `ethscan/mysql.py`, `tests/test_mysql.py`, `README.md`, handoff docs
- Coverage: branch-coverage subset run shows `ethscan/mysql.py` at 100% (only module changed); full-repo coverage run NOT repeated this session

## Completed this session (do not re-probe speculatively)
- **MySQL old-version false-positive fix** (`ethscan/mysql.py:_assess_handshake`): oldness for major==5 was a substring test (`"5.0."/"5.1."/"4." in v_lower`), flagging modern `5.5.5-10.4.6-MariaDB` (MariaDB `5.5.5-` compat prefix; `"4."` matched inside the `10.4.` suffix) and `5.7.4.1-log` as old, and missing bare `"5"`. Now parses leading major/minor numerically (pre-`-` portion) and flags `major < 5 or (major == 5 and minor <= 1)`; MariaDB detection, finding text, `str()` hostile coercion, and the unparseable-leading substring fallback (`foo-5.0.bar`) preserved. 20 new tests in `tests/test_mysql.py` (mutation-verified: 4 fail pre-fix).
- **Oracle README drift fix** (`README.md:63`, doc-only): removed false "flags old versions (major < 12 / Oracle 11g)" claim; sentence now matches `ethscan/oracle.py:_assess_version` (Accept version is the TNS protocol version integer, reported as-is, no old-version assessment). README old-version thresholds for redis/mssql/postgresql/memcached/ntp/mysql/mongodb cross-checked against code — all match; oracle was the only drift.

## Next Task
1. **Memcached single-component version miss (reproduced, small)** — `ethscan/memcached.py:_assess_version` (~line 220): `_assess_version("1")` emits no old finding because `split(".")[1]` raises `IndexError`, swallowed by the except-pass, even though bare `1` (minor absent ⇒ 0) is `< 1.5` and `1.4.0` is flagged. Siblings handle bare majors (`redis "6"`, `postgresql "9"`, `mongodb "2"`, mysql `"5"`). Fix: default missing minor to 0, flag `major < 1 or (major == 1 and minor < 5)`, preserve never-raise hostile behaviour. Tests: `"1"`/`"1.4"`/`"0.9"` flagged; `"1.5"`/`"1.6.0"`/`"2"` not flagged; mutation-check, then focused + full gates. Real banners are always dotted, so keep it small — or record a decision that it is not worth changing.
2. Otherwise: README-vs-code drift audit of non-threshold descriptive claims (per-command "detects/flags" clauses), verifying each against assessor code/tests before editing. Do not fabricate findings.

## Constraints
- Reproduce a concrete gap first (done for item 1 — evidence in HANDOFF_NEXT.md)
- Apply the smallest safe fix; one module at a time
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md history); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
