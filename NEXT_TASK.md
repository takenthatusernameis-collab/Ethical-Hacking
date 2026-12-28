# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `50f906a` on `main`; controller handles commits. This session's 4 modified test files and these handoff docs are left uncommitted for the controller.
- Prior queued batch (`test_max_workers_upper_bound.py`, `test_cli_http_unreachable_sweep.py`, `test_cli_trace_brute_unreachable_sweep.py`, `test_fuzz_run_property.py`, `test_postgresql.py`) is already committed at `50f906a`.
- This session completed 4 files (80 errors): `test_cert.py` (8), `test_headers.py` (24), `test_mysql.py` (24), `test_report.py` (24). Annotations only, no behavior changes. `test_fileio_hostile_sweep.py` was already clean (0) when measured.
- Strict-batch progress: handoff recorded 3929/66 before the prior session, 3846/61 after it, 3749/56 in the handoff; full strict gate now 3631/51. The handoff's 118/5 delta included fileio's 22 errors that were already clean when this session measured the file.

## One precise next task
- Continue the same batch with the next five smallest regular files (172 errors total), one file per edit:
  - `tests/test_oracle.py` (33)
  - `tests/test_memcached.py` (34)
  - `tests/test_stale.py` (34)
  - `tests/test_mac.py` (35)
  - `tests/test_brute.py` (36)
- Cheap alternatives first if desired: the thin `tests/test_oracle_verify_*.py` shims (1–7 errors each).
- For each: reproduce with `python -m mypy --no-incremental --disallow-untyped-defs <file>` first, fix only missing annotations (no behavior changes), then `python -m ruff check <file>` and focused pytest. After the five, rerun the full gate (coverage pytest, global mypy, ruff, check_readme).
- Optional after the batch: add per-module mypy overrides (or a documented gate invocation) so migrated modules stay enforced; do not enable `disallow_untyped_defs` globally in one step (3631 errors / 51 files remain).

## Constraints / known limitations
- No source/behavior change; annotations only (plus local variable annotations needed by inference, e.g. `received: dict[str, Any]`). Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the 4-file batch (80 errors) and re-verified the full gate; no speculative source edits.
- Re-probing closed paths unchanged: rejected.