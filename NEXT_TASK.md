# Next task — none pending; repo fully green on 3.10 / 3.11 / 3.12 / 3.13 / 3.14

## State
- HEAD `03453fc` (== `origin/main`); working tree clean. This is a single squashed snapshot commit; the tree is content-equivalent with the prior baseline (full-gate counts match exactly: 77889/148/0). The only change vs the earlier baseline is the `tests/test_web.py` date-fixture fix (`notAfter` `2027` → `2030`), committed in `03453fc` and now independently re-verified green.
- `MANIFEST.in` ships `check_readme.py` (packaging fix). Do not revert it.

## Verified this session (CPython 3.14.4, clean venv)
- Full suite with branch coverage → **77889 passed, 148 skipped, 0 failed** (567.52s); coverage TOTAL **100%** (17424 stmts, 0 missing, 6694 branches, 0 partial).
- `mypy ethscan/ tests/ oracle_verify_*.py` → Success, no issues in 497 files.
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
- `check_readme.py` → 54 commands, no drift, exit 0.

## Session (Thu Dec 31 2026) — stale SSL date fixture fixed
- Reproduced a real, date-dependent failure at first-hand baseline: `tests/test_web.py::test_check_ssl_configuration_success` asserted `days_remaining > 0` with `notAfter = "Jan  1 00:00:00 2027 GMT"`. On Dec 31 2026 (< 24h remain), `(expiry - now).days` = 0, so the test failed while `ethscan/web.py` itself was correct (`days_remaining = (expiry_tz - now_utc).days`, web.py:348).
- Fixed `tests/test_web.py` only: `notAfter` → `"Jan  1 00:00:00 2030 GMT"` (and the matching `not_after` assertion). No production/behavior change; fully reversible; test still asserts `days_remaining > 0`.
- Verified: focused test passes; full gate re-green (77889/148/0; mypy/ruff/check_readme clean).
- `scripts/verify_oracles.sh` with explicit exit code → **58/58 exit 0, ORACLE_EXIT=0**.
- Pristine sdist from `git archive HEAD`, extracted with nothing copied in: `tests/test_packaging.py tests/test_check_readme_script.py` → **26 passed** (confirms the `check_readme.py` shipping fix).

## Independent re-verification at current HEAD `03453fc` (this session)
- No code changes made; repo is fully green with no pending task, so no defect was fabricated.
- `python -m pytest -q -p no:cacheprovider` → **77889 passed, 148 skipped, 0 failed** (566.93s), matches the 3.14 baseline exactly.
- `mypy ethscan/ tests/ oracle_verify_*.py` → **Success: no issues found in 497 source files**.
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → **All checks passed**.
- `python check_readme.py` → **54 commands, no drift, exit 0**.

## CPython 3.11.18 / 3.12.16 — full gates closed this session
- Clean venvs with pip seeded (`uv venv --seed`) + `pip install -e ".[dev,dns]"`.
- 3.11.18: **77889 passed, 148 skipped, 0 failed** (1036.19s); coverage 100% (17424/6694/0); exits 0.
- 3.12.16: **77889 passed, 148 skipped, 0 failed** (907.15s; one benign `DeprecationWarning` at `tests/test_packaging.py:752` about `tarfile.extractall` filtering — not a failure); coverage 100% (17424/6694/0); exits 0.
- Harness note (not a repo defect): an unseeded 3.11 `uv venv` lacked pip and failed 2 packaging tests with `No module named pip`. Recreating with `--seed` gave 14/14 packaging passes and a green full 3.11 re-run. No code change was made for it.
- The full suites include `tests/test_oracle_verify_*.py`, so the oracle matrix is covered under 3.11/3.12.

## CPython 3.10.22 / 3.13.18 — prior first-hand evidence (retained)
- 3.10 floor: in-repo full suite **77884 passed, 153 skipped, 0 failed**, coverage 100% (17424/6694/0); pristine sdist extracted with nothing copied in: same 77884/153/0; all 58 oracles exit 0. The 5-test delta vs 3.13/3.14 is skip redistribution (same 78037 total).
- 3.13.18: full suite **77889 passed, 148 skipped, 0 failed**, coverage 100%; mypy/ruff/check_readme clean; all 58 oracles exit 0.
- 3.11/3.12 were the last unchecked interpreters in the declared `>=3.10` range; now closed first-hand.

## Do not do
- Do not revert the `MANIFEST.in` change or restore the old "omit check_readme.py" decision.
- Do not run a pristine-sdist probe with `check_readme.py` (or any shipped file) copied in and call it green; that hid the original defect.
- Do not commit manually (controller commits/pushes); do not modify `.github/workflows/**`; do not weaken validation or safety controls.
- Do not count handoff/doc-only edits as project progress; do not fabricate a defect on a green repo. The older "~4108 mypy residual errors in tests/" claim is stale — project mypy is clean (497 files, 0 issues); do not reopen that migration without a concrete error.

## Next task
- **None pending.** The full interpreter matrix is verified: 3.10 (prior, incl. pristine sdist), 3.11 (this session), 3.12 (this session), 3.13 (prior), 3.14 (this session) — full suite 0 failures, 100% branch coverage on every interpreter, plus mypy/ruff/check_readme/oracle sweeps green. This session's only change was the `tests/test_web.py` date-fixture fix above, now verified green.
- Resume only with a concrete, reproducible issue: reproduce with a focused failing check, apply the smallest safe fix to one module at a time, mirror the affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, and rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme) on the affected interpreter(s). Preserve the packaging fix and the 100% coverage/mypy/ruff/check_readme gates and all safety controls.
- Optional only if a concrete gap is reported: full-gate 3.10/3.13 at the exact snapshot `87e9110` for first-hand parity (prior evidence is content-equivalent and counts match). Otherwise no new work.