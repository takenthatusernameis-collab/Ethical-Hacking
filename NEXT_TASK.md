# Next task — resolve the latent click 8.5.1 mypy incompatibility (or explicitly defer)

## State / prerequisite
- HEAD `c324c81`; the working tree also has the fuzz flake guard (`tests/test_fuzz.py`, +2 lines) uncommitted for the controller to commit. Start from a clean tree after that commit, or include it if the controller has not committed.
- The full matrix is already green: 3.10–3.14 pytest+coverage with 0 failures and 100% branch coverage; mypy/ruff/check_readme/oracles/packaging clean (see `HANDOFF_NEXT.md`). The click issue is the only concrete remaining item.

## Task
Reproduce and resolve the latent incompatibility between the unbounded `click>=8.1` dependency and click 8.5.1:
- Evidence: with click 8.5.1, `mypy ethscan/ tests/ oracle_verify_*.py` reports 2 errors — `tests/test_cli.py:27` and `tests/test_bom_cli_ingestion.py:29`, both `Unexpected keyword argument "mix_stderr" for "CliRunner"` (497 files checked). Runtime still passes. All gate venvs use `click==8.1.8`, which hides it. Reproduce first in `/tmp/venvclick` (3.14.4, click 8.5.1).
- Choose the smallest reversible fix:
  1. Preferred if click 8.5.1 removed/renamed the kwarg: inspect click 8.5.1's `CliRunner` and migrate the two call sites off `mix_stderr` while preserving the existing assertions, keeping the dependency open at `click>=8.1`.
  2. If migration is not clean or not behavior-preserving: pin `click<8.2` in `pyproject.toml` with a brief justification, accepting the narrower range.
- Do not weaken the CLI assertions, delete coverage, or change runtime behavior. The fix is test/dependency metadata only unless inspection shows a source issue.

## Verification (required)
- Reproduce the click 8.5.1 mypy failure before fixing.
- After the fix, rerun the full gate on 3.10–3.14 with the chosen click version: pytest+coverage (100% branch), mypy clean under both 8.1.8 and 8.5.1 if migrating (or under the pinned version if pinning), ruff, `check_readme` 54/54, oracles 58/58, packaging 13 passed.
- Mirror any affected `oracle_verify_*.py` only if runtime/source behavior changes (expected not to).
- Leave changes uncommitted for the controller; do not modify `.github/workflows/**`; do not commit manually.

## If deferred
If the team decides the unbounded dependency is acceptable, record the decision and the exact mypy output, and stop. Do not claim the mypy gate is clean under click 8.5.1.