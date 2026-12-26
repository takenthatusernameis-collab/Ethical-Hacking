# Handoff — Oracle check_port regression COMPLETE; new gap: standalone checker silent-pass (clean tree @ 9ec1a64)

- Branch `main`; HEAD `9ec1a64`; working tree CLEAN (no uncommitted changes).
- The prior `check_port` contract fix AND the oracle regression are present and green.

## Assigned task (complete, verified first-hand)

The handoff's "next task" — assert `oracle_check_port` raises `TargetSpecError` (not returns None) for `None`, `1.5`, `b"80"`, `object()` — is ALREADY implemented and passing:
- `tests/test_oracle_verify_target.py:1228-1233` `test_oracle_check_port_raises_target_spec_error_for_non_numeric_inputs` (parametrized; exact `f"Invalid port {port!r}"`).
- Oracle guard in `oracle_verify_target.py:162-163` and the duplicate in the test file `:136-163` raise `TargetSpecError`.
- `pytest tests/test_oracle_verify_target.py tests/test_target.py -q` → 405 passed.

## Full verification (this session, first-hand)

- `pytest -q` → 75231 passed, 163 skipped, 0 failed.
- `mypy ethscan/ tests/` → clean (433 files).
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed.
- `python check_readme.py` → 54 commands, 0 drift.
- `python oracle_verify_target.py` → exit 0 (all OK).
- Coverage scope is `source=["ethscan"]` (pyproject.toml:55); the standalone oracle scripts are NOT coverage-measured and are NOT referenced by tests/CI (grep: no hits). They are ruff-checked and (for ethscan/tests) mypy-checked. (Handoff's "75243/147" differs from this "75231/163"; 0 failures either way — collection/environment difference.)

## PROOF of the remaining gap (the next task)

The SHIPPED checker `oracle_verify_target.py` still has the silent-pass hole the pytest regression closed:
- `verify_check_port()` (`:944-971`) maps BOTH `check_port` and `oracle_check_port` `TargetSpecError` → `None` (`:957-958`, `:965-966`), then compares values.
- `generate_hostile_ports()` includes `None, 1.5, b"80"` (`:503-504`), but there is NO direct assertion that `oracle_check_port` raises for non-numeric inputs.
- Dropping the oracle guard still gives `None == None` → silent pass. Proven in-memory (no file edits): monkeypatching `oracle_check_port` to return `None` for non-numeric inputs makes `verify_check_port()` return 0 mismatches.
- The pytest file has the equivalent direct test (`:1229`); the standalone does not.

## Next task (for the next agent)

Add a direct oracle-guard regression to the standalone checker so `python oracle_verify_target.py` exits non-zero when the oracle guard is dropped:
- Add `verify_oracle_check_port_type_guard()` to `oracle_verify_target.py` asserting, for each of `None`, `1.5`, `b"80"`, `object()`, that `oracle_check_port(port)` RAISES `TargetSpecError` with `f"Invalid port {port!r}"` (mirror the pytest test at `tests/test_oracle_verify_target.py:1229`). Return mismatch tuples (e.g. `("NO_ERROR", ...)`, `("EXCEPTION: ...", ...)`).
- Hook it into `main()` after the `verify_check_port()` block (`:1196-1202`), extending `all_mismatches` and printing FAIL/OK like the other blocks (`:1252-1258` pattern).
- Verify:
  1. `python oracle_verify_target.py` → exit 0, all OK (current behavior preserved).
  2. MUTATION PROOF: temporarily drop/replace the oracle guard (or monkeypatch `oracle_check_port` to return `None` for non-numeric) and re-run → must exit NON-zero with mismatches; then restore. This proves the regression actually catches the hole.
  3. `pytest -q` → 0 failed; `mypy ethscan/ tests/` clean; `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` all passed; `check_readme.py` 0 drift; coverage stays 100% (new lines are outside `source=["ethscan"]`, so confirm the gate is unchanged).
- Optional: add a pytest subprocess test that runs the standalone and asserts exit 0, so the checker is part of the automated gate (measure runtime first; it does 5000 URL + ~65k port cases).
- Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); leave the tree with only intended changes; keep ruff-clean and the standalone exit contract (0 OK / 1 mismatch).

## Approaches tried / ruled out (this session)

- Implementing the standalone fix myself: deferred — the instruction is to PREPARE the next task, preserving the handoff cycle.
- Relying on `verify_check_port` value comparison to catch the oracle guard: rejected — proven to silently pass (0 mismatches with a dropped guard).
- Adding `check_port` to `_NON_STRING_VERIFY_CASES` / `verify_non_string_inputs`: rejected — `check_port` accepts `int`, so those string-only matrices would fail.

(End of file)