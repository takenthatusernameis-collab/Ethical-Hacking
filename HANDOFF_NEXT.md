# Handoff — Python 3.14 full gate green; no pending task (formatter hostile-list regression guard added)

## State
- HEAD: `fdc4290` (single-commit snapshot of the finished project; this repo's git history contains only this commit plus the handoff-only `cb971fb`, so older `be443dd`/`e324d01`/`8c41fdf`/… references in stale handoffs are lineage artifacts that do not exist here).
- Working tree: one uncommitted test addition in `tests/test_all_formatters_hostile_contract.py` plus this handoff edit. No `ethscan/` source changes. Controller commits commits; do not commit manually.
- This session independently re-verified the FULL gate first-hand (did not trust stale handoff numbers):
  - `python -m coverage run --branch --source=ethscan -m pytest -q` → 77888 passed, 148 skipped, 0 failed (7m23s); TOTAL 100% (17424 stmts, 6694 branches, 0 missing).
  - `python -m mypy ethscan/ tests/` → Success: no issues in 439 source files.
  - `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
  - `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
  - `bash scripts/verify_oracles.sh` → all 58 `oracle_verify_*.py` exit 0.
  - Plain `pytest -q` before the test addition → 75398 passed, 148 skipped, 0 failed.

## Change this session (test-only, no behavior change)
- Added `test_formatter_survives_hostile_list_fields` to `tests/test_all_formatters_hostile_contract.py`: every single-arg report formatter × 15 list-like report fields, each set to a hostile list (`None`, `int`, `str`, nested list, nested dict, `bytes`, `nan`). Asserts a `str` result, valid JSON for `*_report_json`, and no exception. 2490 cases.
- Why: session 117 fixed CSV `findings`/`dangerous_findings` stringification, but the permanent hostile contract only injected scalar hostility per field, so the "CSV formatters stringify list elements" invariant was not encoded for any other list-like field. This generalizes that guard durably.
- Independent fuzz (temporary harness, not committed) before/after: every single-arg formatter with every AST-discovered report key set to a hostile list (3663 cases, 0 failures) and every valid-report field set to sets/frozensets/tuples/bytearrays/huge ints/bools/nested lists (~30k cases, 0 failures for realistic values). The only exceptions were contrived: objects whose `__str__` raises, and `10**10000` ints hitting Python's int-str conversion limit (`json.dumps` fails identically, so not a formatter defect).

## Remaining / intentional (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) — intentionally out of scope.
- `ethscan/cli.py:4318` unreachable defensive guard — documented known limitation; do not game coverage or remove validation.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).

## Constraints
- Do not modify `.github/workflows/**`; do not commit manually (controller commits).
- Preserve architecture and safety controls; smallest reversible change; rerun the full gate after any change.
- Do not claim a version is verified without running it; do not count control-marker-only commits as project progress.
- If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.

## Next task
- None pending. Repository is fully green with no demonstrated coding gap (77888 passed, 0 failed, 100% coverage). The added test is a regression guard, not a fix for a current failure. Resume only if a concrete issue is reported; reproduce it concretely before fixing.