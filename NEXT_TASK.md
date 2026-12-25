# Next task — assert the check_port oracle raises TargetSpecError (not just returns None)

## Baseline (verified this session, first-hand)

- Branch `main`; HEAD `b8b00a2`. Working tree has 4 uncommitted modified files: `ethscan/target.py`, `oracle_verify_target.py`, `tests/test_oracle_verify_target.py`, `tests/test_target.py` (the assigned `check_port` contract fix, complete and green).
- `python oracle_verify_target.py` → exit 0, all OK.
- `pytest tests/test_target.py tests/test_oracle_verify_target.py -q` → 401 passed.
- Full `pytest`/coverage → 75243 passed, 147 skipped, 0 failed; TOTAL 100% (17289 stmts, 6636 branches, 0 missing).
- `mypy ethscan/ tests/` → clean (433 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed; `check_readme.py` → 54/54, 0 drift.

## Gap this task closes

- `tests/test_target.py` now asserts the implementation raises `TargetSpecError` for non-(str, int) inputs, but `oracle_check_port` in `tests/test_oracle_verify_target.py` is only compared by value: `verify_check_port` maps both sides' `TargetSpecError` to `None`. If the oracle guard were ever dropped while the implementation kept its own, both sides would yield `None` and `test_check_port_matches_oracle` would still pass. The mirrored oracle contract is therefore not directly asserted.

## Next task

- Add a parametrized test in `tests/test_oracle_verify_target.py`:
  `@pytest.mark.parametrize("port", [None, 1.5, b"80", object()])`
  asserting `oracle_check_port(port)  # type: ignore[arg-type]` raises `TargetSpecError` with message `f"Invalid port {port!r}"`, mirroring the implementation-side regression in `tests/test_target.py`.
- Optionally add one line to the module docstring or the `oracle_check_port` docstring noting the exception contract (already present: "Raises TargetSpecError for inputs that are neither text nor an int").
- Do not add `check_port` to `_NON_STRING_VERIFY_CASES`: that matrix is for string-only helpers and `check_port` legitimately accepts ints.

## Verify

- `python -m pytest tests/test_oracle_verify_target.py tests/test_target.py -q` → green.
- `python oracle_verify_target.py` → exit 0, all OK.
- Full `pytest`/coverage (preserve 100% gate), `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, `check_readme.py`.
- Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); leave the working tree with only intended changes.

(End of file)