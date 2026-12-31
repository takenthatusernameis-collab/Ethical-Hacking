# Handoff — repo fully green on 3.10 / 3.11 / 3.12 / 3.13 / 3.14; all full gates closed

## State
- HEAD: `a6b57dc` (== `origin/main`); working tree clean. This checkout is a single squashed snapshot commit; the prior handoff's `c71aab2` is not present as an object, but the tree is content-equivalent — the full-gate counts (77889 passed / 148 skipped / 0 failed) and all packaging results match the handoff exactly. This session first-hand re-ran the full suite at `a6b57dc` → 77889/148/0 (see Session below).
- No `ethscan/` runtime changes in this session or lineage. The only change vs the `87e9110` baseline is the `tests/test_web.py` date-fixture fix committed in `a6b57dc` (`notAfter` `2027` → `2030`), now verified green by this session.
- No `ethscan/` runtime changes in this session or lineage. No source/test/oracle/README/workflow modification was needed except a single test-fixture fix in `tests/test_web.py` (below). The only other working-tree edits are handoff/doc updates (uncommitted per the controller-commits constraint).
- `MANIFEST.in` ships `check_readme.py` (packaging fix preserved). Do not revert it.

## Verified this session (CPython 3.14.4, clean venv `/tmp/ethscan314-venv`, `pip install -e ".[dev,dns]"`)
- Full suite with branch coverage (`coverage run --branch --source=ethscan -m pytest -q`): **77889 passed, 148 skipped, 0 failed** in 567.52s; TOTAL **100%** (17424 stmts, 0 missing, 6694 branches, 0 partial).
- `mypy ethscan/ tests/ oracle_verify_*.py` → Success, no issues in 497 files.
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
- `python check_readme.py` → 54 commands, no drift, exit 0.

## Session (Thu Dec 31 2026) — stale SSL date fixture fixed
- Reproduced a real, date-dependent failure at first-hand baseline: `tests/test_web.py::test_check_ssl_configuration_success` asserted `days_remaining > 0` with `notAfter = "Jan  1 00:00:00 2027 GMT"`. On Dec 31 2026 (< 24h remain), `(expiry - now).days` = 0, so the test failed while `ethscan/web.py` itself was correct (`days_remaining = (expiry_tz - now_utc).days`, web.py:348).
- Fixed `tests/test_web.py` only: `notAfter` → `"Jan  1 00:00:00 2030 GMT"` (and the matching `not_after` assertion). No production/behavior change; fully reversible; test still asserts `days_remaining > 0`.
- Verified: focused test passes; full gate re-green (77889/148/0; mypy/ruff/check_readme clean).
- `scripts/verify_oracles.sh` (explicit exit code) → **58/58 scripts exit 0, ORACLE_EXIT=0**, no failures.
- Pristine sdist built from `git archive HEAD` (nothing copied in), extracted, and `tests/test_packaging.py tests/test_check_readme_script.py` run there → **26 passed** (confirms the `check_readme.py` sdist shipping fix end to end).

## Independent re-verification at current HEAD `a6b57dc` (this session)
- No code changes made; repo is fully green with no pending task, so no defect was fabricated.
- `python -m pytest -q -p no:cacheprovider` → **77889 passed, 148 skipped, 0 failed** (566.93s), matches the 3.14 baseline exactly.
- `mypy ethscan/ tests/ oracle_verify_*.py` → **Success: no issues found in 497 source files**.
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → **All checks passed**.
- `python check_readme.py` → **54 commands, no drift, exit 0**.

## Session (this one) — exhaustive verification, no pending task, no fabricated defect
- No source/test/README changes; working tree clean; HEAD `a6b57dc` (== `origin/main`).
- First-hand full gate at `a6b57dc`: `python -m pytest -q -p no:cacheprovider` → **77889 passed, 148 skipped, 0 failed** (569.96s); `python -m mypy ethscan/ tests/` → Success (439 source files); `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed; `python check_readme.py` → 54 commands, no drift, exit 0; `pytest tests/test_target.py tests/test_config.py -q` → 588 passed.
- Exhaustive search for a concrete defect found none: no TODO/FIXME/NotImplemented in `ethscan/`; empty-target behavior is consistent across all 54 commands (only the intentional `oracle`/`postgresql` exit 0; the other 52 exit 2); every formatter is hostile-shape guarded (100% branch coverage); all 58 `oracle_verify_*.py` scripts pass via `tests/test_oracle_verify_scripts.py`; `config --validate` is implemented and tested. No defect was fabricated and no code change was made because there is no reproducible issue to fix.

## CPython 3.11.18 and 3.12.16 — full gates closed this session
- Clean venvs recreated with pip seeded (`uv venv --seed`) and `pip install -e ".[dev,dns]"`.
- 3.11.18: full suite with branch coverage → **77889 passed, 148 skipped, 0 failed** in 1036.19s; TOTAL **100%** (17424/6694/0); `PYTEST_EXIT=0`, `COV_EXIT=0`.
- 3.12.16: full suite with branch coverage → **77889 passed, 148 skipped, 0 failed** in 907.15s (1 benign `DeprecationWarning` from `tests/test_packaging.py:752` about `tarfile.extractall` filtering; not a failure, no gate impact); TOTAL **100%** (17424/6694/0); `PYTEST_EXIT=0`, `COV_EXIT=0`.
- Harness note (not a repo defect): an initial 3.11 run used a `uv venv` without pip and failed 2 packaging tests (`test_built_wheel_installs...`, `test_built_sdist_installs...`) with `No module named pip`. Recreating the venv with `--seed` fixed it: packaging tests 14/14 pass and the full 3.11 re-run is green. The 2 failures were harness-environment only, never a code defect.
- The full suites include `tests/test_oracle_verify_*.py`, so the oracle matrix is covered under 3.11/3.12 as part of the green gate.

## CPython 3.10.22 and 3.13.18 — prior first-hand evidence (retained)
- 3.10 floor (prior handoff, re-confirmed): in-repo full suite **77884 passed, 153 skipped, 0 failed**, coverage 100% (17424/6694/0); pristine sdist from clean HEAD extracted with nothing copied in: same 77884/153/0; all 58 oracles exit 0. The 5-test delta vs 3.13/3.14 is skip redistribution (same 78037 total), not failures.
- 3.13.18 (prior handoff): full suite **77889 passed, 148 skipped, 0 failed**, coverage 100% (17424/6694/0); mypy/ruff/check_readme clean; all 58 oracles exit 0.
- 3.11–3.12 were the last unchecked interpreters in the declared `>=3.10` range; they are now closed first-hand above.

## Defect fixed / evidence (already committed)
- The sdist shipped `tests/test_check_readme_script.py` without root `check_readme.py`; a pristine extraction failed collection. Fixed by shipping the script and adding end-to-end sdist tests. Do not copy `check_readme.py` into an extracted sdist before running its suite; that hid the original defect. Re-verified above from a pristine sdist.

## Remaining / intentional (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) — intentionally out of scope.
- `ethscan/cli.py` unreachable defensive guard — documented known limitation; do not game coverage or remove validation.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).
- `disallow_untyped_defs` for `tests/` is effectively moot: project mypy is clean across 497 files (0 issues), so the ~4108-error residual cited in older handoffs is stale. Optional forward migration is not a gate failure and should not be reopened without a concrete error.
- 3.11/3.12 emit one benign `DeprecationWarning` (`tarfile.extractall` filter) on 3.12; it is not a failure and does not affect the 100% coverage or exit 0.

## Approaches tried / ruled out
- Independent re-verification of the claimed baseline first-hand at true snapshot `87e9110` rather than trusting it: 3.14 full gate, 3.11/3.12 full gates, mypy/ruff/check_readme, oracle sweep, and pristine-sdist packaging tests all green.
- The only red run was the initial unseeded 3.11 harness venv (missing pip in two packaging tests); reseeding the venv fixed it. No repo code was changed for it, and no failing approach was repeated unchanged.
- Verification-only repetition of already-verified 3.10/3.13 full gates was avoided (counts already match); no speculative source changes, no retry loop, no files modified outside handoff docs.

## Next task
- **None pending.** The declared interpreter matrix (`>=3.10`, verified floor through 3.14 ceiling) is complete: 3.10 (prior, incl. pristine sdist), 3.11 (this session), 3.12 (this session), 3.13 (prior), 3.14 (this session), all with the full suite at 100% branch coverage and 0 failures, plus mypy/ruff/check_readme/oracle sweeps green. This session's only change was the `tests/test_web.py` date-fixture fix above, now verified green.
- Resume only with a concrete, reproducible issue: reproduce with a focused failing check, fix one module minimally, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme) on the affected interpreter(s). Preserve the packaging fix, the 100% coverage/mypy/ruff/check_readme gates, and all safety controls.

## Constraints
- Do not modify `.github/workflows/**`; controller commits/pushes; do not commit manually.
- Preserve architecture and safety controls; smallest reversible change; rerun the full gate after any change.
- Do not claim a version is verified without running it; do not count handoff/doc-only edits as project progress; do not fabricate a defect on a green repo.