## Next Task

**No pending defect — repository is fully green.** The completion `--uninstall` feature is now tested, the 7 F401s are cleared, and the 100% coverage / `fail_under=100` gate is restored (this session).

Evidence (verified this session):
- `tests/test_completion.py` → 137 passed; full suite `pytest -q` → 71504 passed, 147 skipped, 0 failed.
- Coverage `coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16744 stmts, 6348 branches, 0 missing/partial).
- `ruff check ethscan/ tests/` → all checks passed. `mypy ethscan/ tests/` → Success, 380 source files.
- `check_readme.py` → 54/54, 0 drift, exit 0. `oracle_verify_completion.py` → ALL VERIFICATIONS PASSED (36948 checks).
- Diff: only `tests/test_completion.py` modified; nothing committed.

If future work is needed, reproduce a concrete gap first — do not speculate or weaken safety controls. A concrete candidate to reproduce: `ethscan config --init PATH --validate` appears to silently ignore `--validate` (see HANDOFF_NEXT.md "Unresolved"). Only if a genuine defect is reproduced, fix it minimally following the existing `--init`+`--out`/`--set` mutual-exclusion precedent and re-run the full gate.
