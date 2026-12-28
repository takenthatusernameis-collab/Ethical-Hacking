# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `50f906a` on `main`; controller handles commits. This session's 5 modified test files and these handoff docs are left uncommitted for the controller.
- Prior queued batch (`test_max_workers_upper_bound.py`, `test_cli_http_unreachable_sweep.py`, `test_cli_trace_brute_unreachable_sweep.py`, `test_fuzz_run_property.py`, `test_postgresql.py`) is already committed at `50f906a`.
- This session completed 5 files (97 errors): `test_max_workers_hostile_siblings.py` (19), `test_scanner.py` (19), `test_scanner_service_detect.py` (19), `test_fuzz.py` (20), `test_mssql.py` (20). Annotations only, no behavior changes.
- Strict-batch progress: `mypy --disallow-untyped-defs tests/` → 3929 errors/66 files before the prior session, 3846/61 after it, 3749/56 now (-97/-5 this session). The repo gate still does not enable the flag for tests (only `ethscan.*` is overridden).

## One precise next task
- Continue the same batch with the next five smallest files (118 errors total), one file per edit:
  - `tests/test_fileio_hostile_sweep.py` (22)
  - `tests/test_cert.py` (24)
  - `tests/test_headers.py` (24)
  - `tests/test_mysql.py` (24)
  - `tests/test_report.py` (24)
- For each: reproduce with `python -m mypy --disallow-untyped-defs <file>` first, fix only missing annotations (no behavior changes), then `python -m ruff check <file>` and focused pytest. After the five, rerun the full gate (pytest, coverage, global mypy, ruff, check_readme).
- Optional after the batch: add per-module mypy overrides (or a documented gate invocation) so migrated modules stay enforced; do not enable `disallow_untyped_defs` globally in one step (3749 errors / 56 files remain).

## Constraints / known limitations
- No source/behavior change; annotations only (plus local variable annotations needed by inference, e.g. `received: dict[str, Any]`). Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the 5-file batch (97 errors) and re-verified the full gate; no speculative source edits.
- Re-probing closed paths unchanged: rejected.

## What was actually verified (evidence)
- Full pytest 75321 passed / 147 skipped / 0 failed (~9m30s); coverage TOTAL 100% (17326 stmts, 6648 branches, 0 missing); global mypy clean (435 files); ruff clean; `check_readme.py` 54 commands, no drift, exit 0.
- Per-file `mypy --disallow-untyped-defs`, `ruff check`, and focused pytest green on all 5 edited files (375 passed, 1 skipped focused).
- Strict batch 3929/66 → 3846/61 → 3749/56.