# Next task

## Status: session complete; 100% branch coverage verified (independent re-verification, this session)

Independently re-verified baseline green first-hand (not trusting the handoff): `pytest -q` -> **71981 passed, 147 skipped, 0 failed** (336.31s); coverage-gated suite -> **TOTAL 100% (16795 stmts, 6380 branches, 0 missing)**; `mypy ethscan/ tests/` -> clean (416 source files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> all passed; `check_readme.py` -> 54 commands, 0 drift both directions, exit 0; `git status --short` clean; no `TODO`/`FIXME`/`XXX`/`HACK` in `ethscan/`. Verification-only session, no source/test changes (working tree now dirty only by this handoff/NEXT_TASK update, uncommitted for controller).

## Next task (for the next agent)

None pending. Repository fully green (100% branch coverage) with every `ethscan/` module covered by an independent `oracle_verify_*.py` script (`main` is a CLI entry point re-export). Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix, rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and 100% branch coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.
