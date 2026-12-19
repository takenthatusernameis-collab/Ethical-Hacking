# Next task

## Status: session complete; 100% branch coverage restored

Independently re-verified baseline green: `pytest -q` -> 71977 passed, 147 skipped, 0 failed. The coverage gate had regressed to 99% (`ethscan/hash.py:535,537`, `_candidate_algorithms` empty/non-hex early returns), breaking the documented 100% invariant. Fixed with a test-only change (`tests/test_hash.py`, +36 lines): added unit tests for `_candidate_algorithms` covering the empty-digest branch, the non-hex branch, the known-length candidate path, and the unknown-length empty path. No `ethscan/` source change; fully reversible.

### Verification (first-hand, this session)

- `tests/test_hash.py` -> 181 passed (+4 new).
- Coverage-gated full suite -> all passed; `coverage report --fail-under=100` -> **TOTAL 100% (16795 stmts, 6380 branches, 0 missing)**.
- Full plain suite -> 71977 passed, 147 skipped, 0 failed.
- `mypy ethscan/ tests/` -> clean (416 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> all passed; `check_readme.py` -> 54 commands, 0 drift both directions; exit 0; `git diff --check` clean.
- Working tree: only `tests/test_hash.py` modified (+36). Not committed (controller commits).

## Next task (for the next agent)

None pending. Repository fully green (100% branch coverage) with every `ethscan/` module covered by an independent `oracle_verify_*.py` script (`main` is a CLI entry point re-export). Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix, rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and 100% branch coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.
