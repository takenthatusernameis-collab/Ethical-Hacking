# Next task — make check_port honor its documented TargetSpecError contract

## Baseline (verified this session, first-hand)

- Branch `main`; HEAD `b8b00a2`. Working tree clean.
- The prior assigned task (string-level `check_target_port` oracle verification) is complete and committed as `b8b00a2`; re-verified green:
  - `python oracle_verify_target.py` → exit 0, all OK.
  - `pytest tests/test_oracle_verify_target.py tests/test_target.py -q` → 397 passed.
  - Full `pytest`/coverage → 75239 passed, 147 skipped, 0 failed; TOTAL 100% (17287 stmts, 6634 branches, 0 missing).
  - `mypy ethscan/ tests/` → clean (433 files); `ruff check ...` → all passed; `check_readme.py` → 54/54, 0 drift.

## Gap this task closes

- `ethscan/target.py:193` (`check_port`) docstring promises `TargetSpecError` when the port is not a number or outside 0-65535, but `check_port(None)` raises `TypeError` (`None < 0`), violating its own contract. The standalone/test oracles (`oracle_check_port`) currently mirror this `TypeError` for `None`, so `verify_check_port` would drift if only one side is fixed.

## Next task

- Make `check_port` honor its documented contract: non-`str`/`non-`int inputs (e.g. `None`) raise `TargetSpecError` instead of `TypeError`.
  - `ethscan/target.py`: add a type guard in `check_port`.
  - Sync `oracle_check_port` in `oracle_verify_target.py` and `tests/test_oracle_verify_target.py` in lockstep so `verify_check_port` stays consistent.
  - Optionally add `check_port` to the non-string input matrix, mirroring `check_target_port`.
  - Preserve callers using `port or check_port(...)`; no production behavior change for valid inputs.
- Verify: `python oracle_verify_target.py`, focused `tests/test_target.py`, full `pytest`/coverage (preserve 100% gate), `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, `check_readme.py`.
- Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); leave the working tree with only intended changes.
