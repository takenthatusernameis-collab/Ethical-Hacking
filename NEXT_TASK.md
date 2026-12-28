# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `49243d7` on `main`; 5 test files modified this session and left uncommitted (controller commits). Working tree otherwise clean.
- Repo fully green after the batch: `pytest -q` → 75321 passed, 147 skipped, 0 failed (~7m58s); coverage TOTAL 100% (17326 stmts, 6648 branches, 0 missing); global `mypy ethscan/ tests/` clean (435 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` clean; `check_readme.py` 54/54 no drift; all 58 oracles exit 0.
- Strict-batch progress: `mypy --disallow-untyped-defs tests/` → 4144 errors/86 files before this session, 4108/81 after (-36/-5). The repo gate does not enable the flag for tests; only `ethscan.*` is overridden.

## One precise next task
- Continue the same batch with the next five smallest files (36 errors total), one file per edit:
  - `tests/test_dns_run_property.py` (8)
  - `tests/test_mongodb_branch_gaps.py` (8)
  - `tests/test_osdetect_branch_gaps.py` (8)
  - `tests/test_cli_cov_gaps.py` (10)
  - `tests/test_urlcheck.py` (10)
- For each: run `python -m mypy --disallow-untyped-defs <file>`, `python -m ruff check <file>`, and focused pytest; fix only missing annotations (no behavior changes). After the five, rerun the full gate (pytest, coverage, global mypy, ruff, check_readme, oracles).
- Optional after the batch: add per-module mypy overrides (or a documented gate invocation) so migrated files stay enforced; do not enable `disallow_untyped_defs` globally in one step (4108 errors / 81 files remain).

## Constraints / known limitations
- No source/behavior change; annotations only. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the first 5-file batch (36 errors) and re-verified the full gate; no speculative source changes.
- Re-probing closed paths unchanged: rejected.

## What was actually verified (evidence)
- Full pytest 75321/147/0; coverage TOTAL 100% (17326/6648/0); global mypy clean (435 files); ruff clean; check_readme 54 commands no drift; focused 231 passed on the 5 edited files; strict mypy clean on the 5; strict batch 4144/86 → 4108/81.