# Next task — direct `_path_of` oracle in the shipped verifier

## State

- Branch `main`; HEAD `aa40435` (committed). Uncommitted this session: corrected `oracle_verify_target.py` and its test-local oracle, plus the 10-case agreement test in `tests/test_oracle_verify_target.py`.
- Full gate green after the edits: `pytest -q` -> 75267 passed, 159 skipped, 0 failed (493.81s); mypy 433 files clean; ruff clean; check_readme 54 commands, 0 drift. Standalone `oracle_verify_target.py` and `oracle_verify_web.py` pass.

## Task

Add a direct `_path_of` differential oracle to `oracle_verify_target.py`:

- Import `_path_of` from `ethscan.target`.
- Add an independent stdlib-based `oracle_path_of(target)` that strips the fragment first, then starts at the first `/` or `?` (whichever comes first), returning `""` when neither exists.
- Add `verify_path_of()` over a hostile matrix (reuse/extend `generate_hostile_paths` plus explicit query-with-slash/control and fragment-with-slash cases) comparing exact strings, not just accept/reject.
- Wire `_path_of` / `verify_path_of` into `main()` and add a test asserting `verify_path_of() == []` (and that the standalone script still exits 0 with the new line OK).
- Optionally add the same cases to `tests/test_target_parsing_property.py` if not already covered (it already has an oracle, so mirror rather than duplicate unnecessarily).

Rationale: the shipped verifier covers `check_target_path` accept/reject but not the private function fixed in aa40435; the test-only property test does cover `_path_of`, so this closes the shipped-verifier gap, not a known failure.

## Constraints

- Independent oracle only; do not make the oracle a copy of the implementation without an independent derivation.
- No behavior change without a concrete failing reproduction; if a mismatch appears, fix the smallest layer (implementation vs oracle) with evidence.
- Keep oracle and implementation semantics identical; do not weaken either.
- Rerun focused tests, then the full gate (`pytest`, `mypy ethscan/ tests/`, `ruff`, `check_readme`).
- Do not commit manually (controller commits). Do not modify `.github/workflows/**`.