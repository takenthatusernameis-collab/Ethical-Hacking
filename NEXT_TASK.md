# Next task — optional incremental `disallow-untyped-defs` batch (2026-12-29)

## State
- HEAD `3166961` on `main`; working tree clean. Prior handoff referenced stale HEAD `2090b22`; reconciled to true HEAD this session.
- Configured quality gate is green: `mypy ethscan/ tests/` clean (435 files); `ruff check` all passed; `check_readme.py` 54 commands, 0 drift; prior `pytest -q` 75321 passed / 147 skipped / 0 failed; coverage TOTAL 100%; all 58 oracle_verify_*.py exit 0.
- This session completed an incremental `disallow-untyped-defs` typing-hygiene batch on 5 oracle scripts (8 errors, annotations only). `mypy ethscan/ tests/ oracle_verify_*.py` clean (493 files); ruff clean; check_readme 0 drift; all 5 edited oracle scripts exit 0; `tests/test_oracle_verify_scripts.py` → 61 passed.

## One precise next task (optional, bounded)
- Continue the incremental `disallow-untyped-defs` batch on the remaining small `oracle_verify_*.py` scripts (~35 errors across 12 files), one small batch per session. Verify each file with `python -m mypy --disallow-untyped-defs <file>`, then `python -m ruff check <file>`, then run the script (`python <file> → exit 0`), then the focused `tests/test_oracle_verify_scripts.py`, then the full gate before declaring done.
  - Suggested next batch (smallest first): `oracle_verify_trace.py` (3), `oracle_verify_subdomains.py` (3), `oracle_verify_fuzz.py` (3), `oracle_verify_oracle.py` (2), `oracle_verify_mssql.py` (2).
- `tests/test_cli.py` carries 1279 `disallow-untyped-defs` errors — too large for one batch; do not attempt in a single session.
- Do not enable `disallow_untyped_defs` globally in one step (4108 errors / 81 files remain); migrate incrementally.
- Do not fabricate work; if no reproducible gap exists, leave a "none pending" handoff. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
