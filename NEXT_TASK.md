# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `50f906a` on `main`; controller handles commits. The prior queued batch (`test_max_workers_upper_bound.py`, `test_cli_http_unreachable_sweep.py`, `test_cli_trace_brute_unreachable_sweep.py`, `test_fuzz_run_property.py`, `test_postgresql.py`) is already committed.
- This session completed 5 files (83 errors): `test_geo.py` (16), `test_version.py` (16), `test_config_set_roundtrip_fuzz.py` (17), `test_http_hostile_sweep.py` (17), `test_trace_cli.py` (17). Left modified and uncommitted for the controller.
- Repo fully green after the batch: `pytest -q` → 75321 passed, 147 skipped, 0 failed; coverage TOTAL 100% (17326 stmts, 6648 branches, 0 missing); global `mypy ethscan/ tests/` clean (435 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` clean; `check_readme.py` 54/54 no drift.
- Strict-batch progress: `mypy --disallow-untyped-defs tests/` → 3929 errors/66 files before this session, 3846/61 after (-83/-5). The repo gate does not enable the flag for tests; only `ethscan.*` is overridden.

## One precise next task
- Continue the same batch with the next five smallest files (97 errors total), one file per edit:
  - `tests/test_max_workers_hostile_siblings.py` (19)
  - `tests/test_scanner.py` (19)
  - `tests/test_scanner_service_detect.py` (19)
  - `tests/test_fuzz.py` (20)
  - `tests/test_mssql.py` (20)
- For each: run `python -m mypy --disallow-untyped-defs <file>` to reproduce first, fix only missing annotations (no behavior changes), then `python -m ruff check <file>` and focused pytest. After the five, rerun the full gate (pytest, coverage, global mypy, ruff, check_readme).
- Optional after the batch: add per-module mypy overrides (or a documented gate invocation) so migrated files stay enforced; do not enable `disallow_untyped_defs` globally in one step (3846 errors / 61 files remain).

## Constraints / known limitations
- No source/behavior change; annotations only. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the 5-file batch (83 errors) and re-verified the full gate; no speculative source changes.
- Re-probing closed paths unchanged: rejected.

## What was actually verified (evidence)
- Full pytest 75321/147/0; coverage TOTAL 100% (17326/6648/0); global mypy clean (435 files); ruff clean; check_readme 54 commands no drift; per-file mypy/ruff/focused-pytest green on all 5 edited files; strict batch 3929/66 → 3846/61.
