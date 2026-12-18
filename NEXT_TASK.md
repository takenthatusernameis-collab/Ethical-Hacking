# Next task

## Status: Repository fully green; smb oracle coverage added this session

This session closed the `smb` coverage gap: `smb` exposes pure wire parser/builder helpers but had no `oracle_verify_*.py`. Added `oracle_verify_smb.py` + `tests/test_oracle_verify_smb.py`; no `ethscan/` source changes. No implementation bugs found — the helpers were already correct. Two ruff findings in the new oracle file were fixed during development (unused import; bare except-pass → # noqa: BLE001).

## Verification (this session, first-hand)

- `pytest` with coverage → **71644 passed, 147 skipped, 0 failed**, exit 0; coverage **TOTAL 16764 stmts, 0 missing, 100%**.
- `mypy ethscan/ tests/` → clean (386 files).
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_smb.py tests/test_oracle_verify_smb.py` → all passed.
- `check_readme.py` → 54 commands, 0 drift.
- Full oracle sweep → **49 pass, 0 fail** (including the new smb harness).
- `git status` → only the oracle file modified; no source changes.

## What changed

- Added `oracle_verify_smb.py` (independent stdlib oracle for 13 pure helpers: SMB1/SMB2 request builders, response parsers, negotiate context parsers, banner formatters, and normalization helpers; hostile matrix with well-formed, truncated, short, random, and constant-pattern inputs).
- Added `tests/test_oracle_verify_smb.py` (asserts `oracle_verify_smb.main() == 0`).

## Next task

- **Pick the next module from `cli`, `subdomains`, `subtake`, `trace` that exposes pure wire/parse helpers** (or `dns` if it has any pure helpers — network I/O is conventionally excluded) and add `oracle_verify_<module>.py` + `tests/test_oracle_verify_<module>.py`, mirroring the mongodb/mysql/mssql/smb pattern. Read the module first; target pure helpers, not transport. Apply a source fix only if the oracle reproduces a genuine mismatch (smallest change + test + mirrored oracle); otherwise leave source untouched.
- Then run focused tests, the full gate (`pytest`/coverage/mypy/ruff/check_readme), and the full oracle sweep. Do not modify `.github/workflows/**`; do not commit manually (controller commits). Do not fabricate work or re-run verification-only sessions as progress.
- Out of scope: `oracle`/`postgresql` empty-target handling (documented contract), and the recurring `ethscan/cli.py:4318` "unreachable guard" note — line 4318 is a normal `format_config_report_csv(loaded)` call, so no such guard exists.
- Remaining modules without oracles after this: `cli`, `dns`, `fuzz`, `main`, `subdomains`, `subtake`, `trace` (network-I/O and fuzz excluded from the pure-helper campaign by convention).

(End of file)