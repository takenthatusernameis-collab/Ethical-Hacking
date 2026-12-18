# Next task

## Status: Repository fully green; cli oracle coverage added this session

This session closed the `cli` coverage gap: `cli` exposes pure option-validator helpers (`_validate_s3_region`, `_validate_dns_resolver`, `_validate_api_url`, `_validate_whois_server`) but had no `oracle_verify_*.py`. Added `oracle_verify_cli.py` + `tests/test_oracle_verify_cli.py`; no `ethscan/` source changes. No implementation bugs found — the validators were already correct. One development mismatch resolved: `_validate_whois_server` is typed `value: str` (not Optional), so passing `None` raises `AttributeError` in both implementation and oracle — matched by design.

## Verification (this session, first-hand)

- `python -m pytest -q` → **71648 passed, 147 skipped, 0 failed**, exit 0 (312s).
- `python -m mypy ethscan/ tests/` → clean (388 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_cli.py tests/test_oracle_verify_cli.py` → all passed.
- `check_readme.py` → 54 commands, 0 drift.
- Full oracle sweep → **50 pass, 0 fail** (including the new cli harness).
- `git status` → only the two new oracle files added; no source modifications.

## What changed

- Added `oracle_verify_cli.py` (independent stdlib oracle for 4 pure option validators; hostile input matrices with blank/None, valid, invalid, case-variant, spacing-variant, unicode, and very-long inputs).
- Added `tests/test_oracle_verify_cli.py` (asserts `oracle_verify_cli.main() == 0`).

## Next task

- **No remaining oracle campaign target.** The pure-helper oracle campaign is complete for all non-network-I/O modules that expose pure wire/parse helpers (`cli` was the last one). `dns`, `fuzz`, `subdomains`, `subtake`, `trace` are network-I/O excluded by convention; `main` is a thin entry point with no pure helpers.
- If future work is needed, pick a single bounded, verifiable improvement outside the oracle campaign and reproduce it first. Do not fabricate work or re-run verification-only sessions as progress. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract.

## Out of scope

- `oracle`/`postgresql` empty-target handling (documented contract: exit 0, in-band error).
- Network-I/O modules (`dns`, `fuzz`, `subdomains`, `subtake`, `trace`) — excluded from the pure-helper campaign by convention.
- `main` — thin entry point, no pure helpers.
- The recurring `ethscan/cli.py:4318` "unreachable guard" note — inaccurate; line 4318 is a normal `format_config_report_csv(loaded)` call.

(End of file)
