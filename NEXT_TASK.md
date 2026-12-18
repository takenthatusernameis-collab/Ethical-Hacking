# Next task

## Status: Repository fully green; mysql oracle coverage added this session

This session closed the `mysql` coverage gap: `mysql` exposes pure wire parser/assessor helpers (`_parse_handshake`, `_assess_handshake`) but had no `oracle_verify_*.py`. Added `oracle_verify_mysql.py` + `tests/test_oracle_verify_mysql.py`; no `ethscan/` source changes. No implementation bugs found — the helpers were already correct. Two ruff findings in the new oracle file were fixed during development (unused import; bare except-pass → contextlib.suppress).

## Verification (this session, first-hand)

- `pytest` with coverage → **71642 passed, 147 skipped, 0 failed**, exit 0; coverage **TOTAL 16764 stmts, 0 missing, 100%**.
- `mypy ethscan/ tests/` → clean (385 files).
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_mysql.py tests/test_oracle_verify_mysql.py` → all passed.
- `check_readme.py` → 54 commands, 0 drift.
- Full oracle sweep → **48 pass, 0 fail** (including the new mysql harness).
- `git status` → only the two new oracle files untracked; no source changes.

## What changed

- Added `oracle_verify_mysql.py` (independent stdlib oracle for `_parse_handshake` and `_assess_handshake`; 400+ random well-formed handshakes vs an independent Protocol::HandshakeV10 encoder, truncated/random/hostile byte matrices, version × capability assess matrix, hostile-type suppression).
- Added `tests/test_oracle_verify_mysql.py` (asserts `oracle_verify_mysql.main() == 0`).

## Next task

- **Add `oracle_verify_smb.py` + `tests/test_oracle_verify_smb.py`**, mirroring the mongodb/mysql/mssql pattern. Read `ethscan/smb.py` first; verify the pure response parsers/builders against an independent stdlib oracle with a hostile matrix, and add the regression test. Change source only if the oracle reproduces a genuine mismatch (smallest fix + test + mirrored oracle); otherwise leave source untouched.
- Then run focused tests, the full gate (`pytest`/coverage/mypy/ruff/check_readme), and the full oracle sweep. Do not modify `.github/workflows/**`; do not commit manually (controller commits). Do not fabricate work or re-run verification-only sessions as progress.
- Out of scope: `oracle`/`postgresql` empty-target handling (documented contract), and the recurring `ethscan/cli.py:4318` "unreachable guard" note — line 4318 is a normal `format_config_report_csv(loaded)` call, so no such guard exists.
- Remaining modules without oracles after smb: `cli`, `dns`, `fuzz`, `main`, `subdomains`, `subtake`, `trace` (network-I/O and fuzz excluded from the pure-helper campaign by convention).

(End of file)