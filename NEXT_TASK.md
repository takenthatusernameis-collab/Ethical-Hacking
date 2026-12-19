# Next task

## Status: session complete; repository green

Independently re-confirmed baseline green at start: `pytest -q` → 71962 passed, 147 skipped, 0 failed; `mypy ethscan/ tests/` → clean (416 source files); `ruff check` → all checks passed; `check_readme.py` → 54 commands, 0 drift, exit 0.

## This session

Extended the independent-oracle regression layer to `ethscan.trace` (the last ethscan module with pure, deterministic formatters lacking an `oracle_verify_*.py` script; `main` is CLI-arg focused, `audit` has no report formatters): added `oracle_verify_trace.py` with stdlib-only oracles for `format_trace_report_{json,markdown,csv}` over a hostile input matrix (7,311 checks). The script mirrors each formatter (`json.dumps(..., indent=2, default=str)` for JSON; the markdown target/dst_ip/port/recursive/hop-table/_fmt_rtt rendering incl. recursive trace sections; an independent `csv.writer` + `oracle_sanitize_csv_cell` CWE-1236 sanitizer for CSV mirroring `ethscan.fileio.SanitizingCSVWriter`) and compares against the implementation, treating both-raising-the-same-exception-type as identical behaviour. Auto-discovered and run by `tests/test_oracle_verify_scripts.py`, so it now runs in the pytest gate.

## Verification

- `python oracle_verify_trace.py` → exit 0, `=== ALL VERIFICATIONS PASSED (7311 checks) ===`.
- `python -m ruff check oracle_verify_trace.py` → All checks passed.
- `python -m mypy oracle_verify_trace.py` → Success: no issues found.
- `python -m pytest tests/test_oracle_verify_scripts.py -q` → 59 passed (58 scripts incl. new trace + discovery-count guard), exit 0.
- Full gate: `python -m pytest -q` → **71963 passed, 147 skipped, 0 failed** (301.52s; +1 vs baseline is the new trace oracle test case); `python -m mypy ethscan/ tests/` → clean (416 source files); `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed; `python3 check_readme.py` → 54 commands, 0 drift; exit 0.
- Working tree: only `oracle_verify_trace.py` added (untracked). No `ethscan/` or `tests/` source changes; baseline gates unchanged. Not committed (controller commits).

## Next task (for the next agent)

None pending. Repository fully green. All ethscan modules with pure report formatters now have independent `oracle_verify_*.py` coverage; `main` (CLI-arg focused) and `audit` (no report formatters) are intentionally out of scope. Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract).

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.
