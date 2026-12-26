# Next task — automate the standalone oracle check_port mutation proof

## Why

The standalone `oracle_verify_target.py` now has `verify_oracle_check_port_type_guard()`
(`:974`) wired into `main()` (`:1234-1240`), and a pytest test runs it (`tests/...:1239`).
The manual mutation proof (temp copy with the guard replaced by `return None` → exit 1,
4 mismatches) is established, but the suite does not automatically fail if someone later
removes or weakens that guard. Add the regression.

## Task

Add `test_standalone_guard_catches_dropped_oracle_guard(monkeypatch)` to
`tests/test_oracle_verify_target.py`:

- Assert the clean `oracle_verify_target.verify_oracle_check_port_type_guard()` returns `[]`.
- Monkeypatch the module global `oracle_check_port` with a function that returns `None` for
  non-`str`/`int` inputs and delegates otherwise (mimics a dropped guard).
- Assert `verify_oracle_check_port_type_guard()` now returns exactly 4 mismatches, all with
  expected `"TargetSpecError"`.

The control call prevents a vacuous test; the monkeypatch targets the module global the
verifier actually invokes.

## Verify

1. `pytest tests/test_oracle_verify_target.py -q` → all pass, including the new test.
2. Mutation proof still holds: temp copy of `oracle_verify_target.py` with the oracle guard
   replaced by `return None` → standalone exits 1 with 4 `oracle_check_port_type_guard`
   mismatches; restore/clean copy exits 0.
3. `pytest -q` → 0 failed (full suite is ~8 min).
4. `python -m mypy ethscan/ tests/` clean; `python -m ruff check ethscan/ tests/
   check_readme.py oracle_verify_*.py` passed; `python check_readme.py` 0 drift.
5. Do not reformat whole files (pre-existing ruff-format deviations); keep new lines formatted.

## Known pre-existing issue (do not attribute to this task)

Full-suite coverage is 99%, not 100%: `ethscan/dnssec.py:536`/`:577` (TCP fallback when a UDP
reply has the TC flag 0x0200) are unhit, plus 7 partial branches. This predates the check_port
change (no `ethscan` files were modified). If the coverage gate must be green, the separate
next task is to add dnssec TC-fallback tests for those two functions and the partial branches.

Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits);
leave the tree with only intended changes; keep ruff-clean and the standalone exit contract
(0 OK / 1 mismatch).