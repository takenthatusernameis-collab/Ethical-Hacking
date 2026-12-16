## Next Task

**No evidenced defect — repository fully green. Working tree clean (HEAD `2b9c9ee`, up to date with `origin/main`; source identical to `1a74a8e`, the only later commit `2b9c9ee` being control-marker-only handoff docs).**

This session (Wed Dec 16 2026):
- Confirmed the prior session's completion install prog-name honest contract is already implemented and verified in the tree (no source/test changes needed):
  - `ethscan/completion.py:install_completion` — stripped line-equality RC check, `script_updated` field, "regenerated" message.
  - Tests pin same-prog idempotence, changed-prog regeneration, commented-line and longer-prefix cases.
  - CLI reproduction end-to-end confirms the contract; focused completion tests (154) pass; mypy/ruff/check_readme green.

### Constraints honored
- No speculative source changes, no test or oracle additions merely to stay active.
- `oracle`/`postgresql` empty-target handling remains intentionally out of scope (exit 0, in-band error).
- `ethscan/cli.py` unreachable defensive guard remains a documented known limitation.
- Do not modify `.github/workflows/**`.

### Next task
- **Only act on a concrete gap:** a failing test/check, or behavioral evidence vs. the documented contract (e.g., a README example mismatch). Reproduce it first, then apply the smallest reversible fix.
- If no concrete gap exists, no work is needed — do not add speculative source changes, tests, or oracle scripts merely to stay active.
- Optional bounded candidate (only after a concrete gap is reproduced): standalone oracle verification for a pure-helper module that lacks an `oracle_verify_*.py` script.
