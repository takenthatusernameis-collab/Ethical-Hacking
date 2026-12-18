# Next task

## Status: Repository fully green; mongodb oracle coverage added this session

This session closed a real gap: `mongodb` (and `mysql`/`smb`) had no `oracle_verify_*.py` despite pure wire builders/parsers, unlike the analogous mssql/postgresql/redis/snmp/ntp/memcached harnesses. Added `oracle_verify_mongodb.py` + `tests/test_oracle_verify_mongodb.py`; no `ethscan/` source changes. Two initial mismatches were bugs in my own oracle (BSON doc size and parser end offset), confirmed against the correct implementation (doc size 22 == actual 22; message length 61 == actual 61).

## Verification (this session, first-hand)

- `pytest` with coverage → **71640 passed, 147 skipped, 0 failed** (71787 collected), exit 0; coverage **TOTAL 16764 stmts, 0 missing, 100%**.
- `mypy ethscan/ tests/` → clean (384 files).
- `ruff check ethscan/ tests/ check_readme.py` + new files → all passed.
- `check_readme.py` → 54 commands, 0 drift.
- Full oracle sweep → **47 pass, 0 fail** (including the new mongodb harness; the prior session's never-run `oracle_verify_s3.py` also passes).
- `git status` → only the two new oracle files untracked (plus handoff doc edits); no source changes.

## What changed

- Added `oracle_verify_mongodb.py` (independent stdlib oracle for `_build_mongodb_message`, `_build_buildinfo_request`, `_parse_buildinfo_response`, `_assess_buildinfo`; 500+ build cases, exact buildInfo request, 300+ well-formed replies vs an independent BSON walker, hostile inputs).
- Added `tests/test_oracle_verify_mongodb.py` (repo convention: asserts `oracle_verify_mongodb.main() == 0`).

## Next task

- **Add `oracle_verify_mysql.py` + `tests/test_oracle_verify_mysql.py`**, mirroring the mongodb/mssql pattern. Read `ethscan/mysql.py` first; verify the pure handshake/parse helpers (`_parse_handshake`, `_assess_handshake`, builders) against an independent stdlib oracle with a hostile matrix, and add the regression test. Change source only if the oracle reproduces a genuine mismatch (smallest fix + test + mirrored oracle); otherwise leave source untouched.
- Then run focused tests, the full gate (`pytest`/coverage/mypy/ruff/check_readme), and the full oracle sweep. Next candidate after mysql: `smb`.
- Do not modify `.github/workflows/**`; do not commit manually (controller commits). Do not fabricate work or re-run verification-only sessions as progress.
- Out of scope: `oracle`/`postgresql` empty-target handling (documented contract), and the recurring `ethscan/cli.py:4318` "unreachable guard" note — line 4318 is a normal `format_config_report_csv(loaded)` call, so no such guard exists.

(End of file)