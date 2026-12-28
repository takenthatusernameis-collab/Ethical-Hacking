# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `a58ac28` on `main`; controller handles commits. This session completed 5 files (61 errors): `test_dnssec_hostile_sweep.py` (11), `test_subtake_branch_gaps.py` (12), `test_wifi.py` (12), `test_mongodb.py` (13), `test_urlcheck_branch_gaps.py` (13). Left uncommitted for the controller.
- Repo fully green after the batch: `pytest -q` → 75321 passed, 147 skipped, 0 failed; coverage TOTAL 100% (17326 stmts, 6648 branches, 0 missing); global `mypy ethscan/ tests/` clean (435 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` clean; `check_readme.py` 54/54 no drift.
- Strict-batch progress: `mypy --disallow-untyped-defs tests/` → 4108 errors/81 files before this session, 4003/71 after (-61/-5). The repo gate does not enable the flag for tests; only `ethscan.*` is overridden.

## One precise next task
- Continue the same batch with the next five smallest files (64 errors total), one file per edit:
  - `tests/test_max_workers_upper_bound.py` (14)
  - `tests/test_cli_http_unreachable_sweep.py` (15)
  - `tests/test_cli_trace_brute_unreachable_sweep.py` (15)
  - `tests/test_fuzz_run_property.py` (15)
  - `tests/test_postgresql.py` (15)
- For each: run `python -m mypy --disallow-untyped-defs <file>`, `python -m ruff check <file>`, and focused pytest; fix only missing annotations (no behavior changes). After the five, rerun the full gate (pytest, coverage, global mypy, ruff, check_readme).
- Optional after the batch: add per-module mypy overrides (or a documented gate invocation) so migrated files stay enforced; do not enable `disallow_untyped_defs` globally in one step (4003 errors / 71 files remain).

## Constraints / known limitations
- No source/behavior change; annotations only. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the 5-file batch (61 errors) and re-verified the full gate; no speculative source changes.
- Re-probing closed paths unchanged: rejected.

## What was actually verified (evidence)
- Full pytest 75321/147/0; coverage TOTAL 100% (17326/6648/0); global mypy clean (435 files); ruff clean; check_readme 54 commands no drift; per-file mypy/ruff/focused-pytest green on all 5 edited files; strict batch 4108/81 → 4003/71.
