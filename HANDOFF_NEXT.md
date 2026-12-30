# Handoff — CPython 3.10 floor gate closed; pristine-sdist full suite green

## State
- HEAD: `3680cfe` (== origin/main); working tree clean before this handoff. Commit `3680cfe` carries the packaging fix (`MANIFEST.in` includes `check_readme.py`; new `test_sdist_runs_its_own_readme_drift_test`) plus doc updates; `9f7344b`/`d19999d` are doc commits. No `ethscan/` runtime changes.
- Prior 3.14 baseline: `pytest -q` → 77889 passed, 148 skipped, 0 failed (~7m34s); coverage TOTAL 100% (17424 stmts, 6694 branches, 0 missing); mypy/ruff/check_readme clean (439 source files; 54 CLI commands, 0 drift).
- This session executed the prior handoff's primary task: the real CPython 3.10 floor gate. No source/test changes were needed or made.

## CPython 3.10 floor — verified this session (3.10.22)
- In-repo full suite with branch coverage: `77884 passed, 153 skipped, 0 failed` (~15m36s); coverage TOTAL **100%** (17424 stmts, 0 miss, 6694 branches, 0 partial).
- Pristine sdist built from clean HEAD (`git archive HEAD`, setuptools.build_meta, extracted with nothing copied in): `77884 passed, 153 skipped, 0 failed` (~15m37s); coverage 100% (17424/6694/0). Contains `check_readme.py`, 378 test modules, 58 oracle scripts, 60 ethscan modules; no `.git`, no patched-in files.
- `mypy ethscan/ tests/` → clean (439 files); `ruff check ethscan/ tests/ check_readme.py` → all passed; `check_readme.py` → 54/54 commands, 0 drift.
- `scripts/verify_oracles.sh` under 3.10 → all 58 scripts exit 0 (`SWEEP_DONE`, exit 0).
- The 5-test delta vs 3.14 (77884/153 vs 77889/148) is skip redistribution: the total is 78037 either way; no failures and no missing coverage.

## Defect fixed / evidence (already committed)
- The sdist shipped `tests/test_check_readme_script.py` without root `check_readme.py`; a pristine extraction failed collection with `ModuleNotFoundError: No module named 'check_readme'`. Fixed by shipping the script and adding an end-to-end sdist test. The prior session reproduced the failure and the fix; this session re-verified the sdist contents and the full suite from the extracted tree on 3.10.
- Do not copy `check_readme.py` (or any shipped file) into an extracted sdist before running its suite; that hid the original defect.

## Remaining / intentional (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) — intentionally out of scope.
- `ethscan/cli.py` unreachable defensive guard — documented known limitation; do not game coverage or remove validation.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).

## Approaches tried / ruled out
- Verification-only repetition was avoided; this session ran the specific floor+packaging combination requested by the handoff, not a generic re-run.
- No failing approach to roll back; no retry loop, no speculative source changes.

## Next task
- **None pending.** The repo is fully green on 3.10 and 3.14, including the pristine-sdist full suite. Do not start new source/test work without a concrete, reproducible issue.
- Optional, only if explicitly requested or the next agent wants to close the last interpreter gap: run the full gate on CPython 3.13 (3.10 is the verified floor; 3.11–3.13 are not execution-checked; 3.14 is the dev/ceiling) in one clean venv/container: install dev extras, run focused then full suite with branch coverage, then mypy/ruff/check_readme. Record pass/skip/coverage; do not add pragmas or exemptions to force 100%.
- If a concrete issue is reported instead: reproduce with a focused failing check, fix one module minimally, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate. Preserve the packaging fix and safety controls.

## Constraints
- Do not modify `.github/workflows/**`; controller commits/pushes; do not commit manually.
- Preserve architecture and safety controls; smallest reversible change; rerun the full gate after any change.
- Do not claim a version is verified without running it; do not count handoff/doc-only edits as project progress.