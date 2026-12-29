# Handoff — strict typing gate now enforced project-wide (2026-12-29)

## State
- Actual HEAD `3b471ca` on `main`; working tree clean. The `pyproject.toml` strict
  typing gate (global `disallow_untyped_defs = true`, replacing the `ethscan.*`-only
  override) was committed in `3b471ca` together with these handoff docs.
  - NOTE: handoff docs are themselves committed, so HEAD advances by each handoff
    commit. Always resolve the real baseline with `git rev-parse HEAD`; the hashes in
    this file refer to the tree at write time, not a promise about the next commit.
- The previous handoff claimed HEAD `dcea0d3` with `pyproject.toml` uncommitted; that
  was already stale (it predates the commit `3b471ca`). Baseline was re-verified
  first-hand, not trusted.

## What changed this session
- `pyproject.toml`: added `disallow_untyped_defs = true` under `[tool.mypy]` and removed
  the now-redundant `[[tool.mypy.overrides]]` block that opted in only `ethscan.*`.
  This makes the already-completed strict-typing migration (tests, ethscan, oracle
  scripts) an enforced project gate instead of a manual command. Type/config only:
  no `ethscan/`, test, oracle, README, or workflow change; no runtime behavior change.

## What was actually verified (evidence, first-hand, final tree)
- `python -m mypy ethscan/ tests/ oracle_verify_*.py` → Success: no issues in 493 files
  (with the new global setting).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0.
- `python -m pytest tests/test_version.py tests/test_cidr.py tests/test_radix.py
  tests/test_validate.py tests/test_target.py -q` → 787 passed, 0 failed.
- `git status --porcelain` empty; `git diff --check` clean.

## Blockers
- None.

## Next task
- **None pending.** Repository is fully green with the strict typing gate enforced
  project-wide. Resume only if a concrete issue is reported; reproduce it concretely
  before fixing, apply the smallest safe fix for one module at a time, mirror any
  affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, then rerun the full
  gate (pytest/coverage/mypy/ruff/check_readme). Do not fabricate work or repeat
  verification-only sessions as progress.
- Known intentional limitations, unchanged and out of scope: `oracle`/`postgresql`
  empty-target handling (exit 0, in-band error per documented contract) and the
  defensive `ethscan/cli.py:4318` OSError guard (`# pragma: no cover - unreachable`).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).