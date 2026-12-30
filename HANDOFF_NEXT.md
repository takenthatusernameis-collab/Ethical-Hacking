# Handoff — CPython 3.13 interpreter gate closed; repo fully green on 3.10 / 3.13 / 3.14

## State
- HEAD: `c71aab2` (== origin/main); working tree clean. `c345ade` carries the handoff/doc updates only; `c71aab2` is a docs-only commit on top. `3680cfe` carries the packaging fix (`MANIFEST.in` includes `check_readme.py`); `9f7344b`/`d19999d` are doc commits. No `ethscan/` runtime changes in this lineage. `3680cfe` carries the packaging fix (`MANIFEST.in` includes `check_readme.py`); `9f7344b`/`d19999d` are doc commits. No `ethscan/` runtime changes in this lineage.
- Prior 3.10.22 floor (verified by the prior handoff, re-confirmed): in-repo full suite with branch coverage `77884 passed, 153 skipped, 0 failed` (~15m36s); coverage TOTAL 100% (17424 stmts, 0 miss, 6694 branches, 0 partial). Pristine sdist from clean HEAD, extracted with nothing copied in: same 77884/153/0. `scripts/verify_oracles.sh` under 3.10 → all 58 exit 0.
- Prior 3.14.4 baseline: `pytest -q` → 77889 passed, 148 skipped, 0 failed; coverage TOTAL 100% (17424/6694/0); mypy/ruff/check_readme clean (497 files; 54 CLI commands, 0 drift).

## CPython 3.13.18 — verified this session (the last unchecked interpreter gap)
- Clean venv (`/tmp/ethscan-313-venv`) from a copy of the tree: `pip install -e ".[dev,dns]"` (click 8.5.1, dnspython 2.9.2, pytest 9.2.0, coverage 7.18.1, mypy 2.5.0, ruff 0.17.8).
- Focused core tests under 3.13: `tests/test_version.py test_cidr.py test_radix.py test_validate.py test_target.py` → 791 passed.
- Full suite with branch coverage (`coverage run --branch --source=ethscan -m pytest -q`): **77889 passed, 148 skipped, 0 failed** (~11m26s); TOTAL 100% (17424 stmts, 0 missing, 6694 branches, 0 partial).
- `mypy ethscan/ tests/ oracle_verify_*.py` → Success, no issues in 497 files (project config incl. `check_untyped_defs`, `strict_equality`, `disallow_untyped_defs` for ethscan).
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
- `python check_readme.py` → 54 commands, no drift, exit 0.
- `scripts/verify_oracles.sh` under 3.13 → all 58 exit 0 (`SWEEP_DONE`).
- 3.14 baseline count (77889/148) matches 3.13 exactly; the 3.10 count (77884/153) differs only by skip redistribution (same 78037 total). No failures or missing coverage on any interpreter.

## Defect fixed / evidence (already committed)
- The sdist shipped `tests/test_check_readme_script.py` without root `check_readme.py`; a pristine extraction failed collection. Fixed by shipping the script and adding an end-to-end sdist test. Do not copy `check_readme.py` into an extracted sdist before running its suite; that hid the original defect.

## Remaining / intentional (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) — intentionally out of scope.
- `ethscan/cli.py` unreachable defensive guard — documented known limitation; do not game coverage or remove validation.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).
- `disallow_untyped_defs` is not enabled for `tests/` (~4108 residual errors across 81 files); optional forward migration, not a gate failure. Only `/usr/bin/python3.14` and uv-managed 3.10/3.13 exist; 3.11–3.12 not installed (3.13 now closed).

## Approaches tried / ruled out
- Verification-only repetition avoided; this session independently re-verified the full gate first-hand at true HEAD `c71aab2` rather than trusting the handoff claim: `pytest -q` → 77889 passed, 148 skipped, 0 failed (3.14.4); `mypy ethscan/ tests/ oracle_verify_*.py` → Success, no issues in 497 source files; `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed; `python3 check_readme.py` → 54 commands, no drift, exit 0. Baseline confirmed green, not stale.
- No failing approach to roll back; no retry loop, no speculative source changes; no files modified (handoff/doc edits only, uncommitted for the controller).

## Next task
- **None pending.** The repo is fully green on 3.10 (floor), 3.13 (closed), and 3.14 (dev/ceiling) with the full gate on every interpreter, including the pristine-sdist full suite on 3.10. Do not start new source/test work without a concrete, reproducible issue.
- If a concrete issue is reported instead: reproduce with a focused failing check, fix one module minimally, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate. Preserve the packaging fix and safety controls.

## Constraints
- Do not modify `.github/workflows/**`; controller commits/pushes; do not commit manually.
- Preserve architecture and safety controls; smallest reversible change; rerun the full gate after any change.
- Do not claim a version is verified without running it; do not count handoff/doc-only edits as project progress.