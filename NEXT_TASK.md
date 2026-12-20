# Next task

## Status: Python 3.10 floor fixed and verified; repo green on 3.10 and 3.14 (this session — Sun Dec 20 2026)

The prior handoff said "none pending" because every earlier session ran the suite only on the default Python 3.14. The declared floor (`requires-python = ">=3.10"`) had never been runtime-verified. I created a clean CPython 3.10.22 venv via uv and reproduced **seven real failures**, then fixed them with the smallest reversible changes.

Working tree changes (uncommitted; the controller commits/pushes):
- `ethscan/fileio.py` — `_sanitize_nonfinite` is now iterative (explicit stack, post-order) with cycle detection (`ValueError`); output semantics preserved. New helpers `_nonfinite_token`/`_sanitized_child`.
- `oracle_verify_headers.py` — added `_compare()`; both implementations rejecting with the same exception type counts as agreement (fixes 58 false CSV mismatches on 3.10 where both raise `csv.Error` for NUL). One-sided failures, differing exception types, and output differences still mismatch.
- `pyproject.toml` — added `setuptools>=61` to the `dev` extra (the packaging test builds via `setuptools.build_meta` directly and installs with pip; clean dev venvs on 3.10 lacked both).
- `tests/test_fileio.py` — depth-2000 nesting, cycle rejection, tuple→list, non-mutation tests for the sanitizer.
- `tests/test_tls.py` — compares `_build_context()` versions to a fresh `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)` instead of the `MINIMUM_SUPPORTED` sentinel (invalid on 3.10, where the default is TLSv1_2).
- `tests/test_fetch_depth_guard.py` (new) — three boundary tests (cert/geo depth 501 bare list; cve depth 500 nested in a dict = total 501) that parse on 3.10 but exceed `MAX_FETCH_DEPTH=500`, covering the guard lines that depth-2000 probes only reached via the JSON parser RecursionError path on 3.10.

### 3.10 failures found and fixed
1. JWT depth-499 report raised `RecursionError` in the recursive sanitizer (3.10: function + comprehension frame per level; 3.12+ inlines comprehensions).
2. Headers CSV oracle: 58 false mismatches — both implementations raised `csv.Error` for NUL on 3.10, but the harness flagged any exception instead of requiring agreement.
3. TLS default test asserted the `MINIMUM_SUPPORTED` sentinel; 3.10's default is TLSv1_2.
4-6. Packaging wheel/sdist install tests failed in a clean uv 3.10 venv lacking pip/setuptools (environment detail, durable fix = setuptools in dev extras; the venv used for verification also got pip seeded).
7. 3.10 coverage was 99% with `cert.py:143`, `cve.py:144`, `geo.py:155` (depth-guard `return None`) uncovered because the depth-2000 probes hit the JSON parser RecursionError path on 3.10 instead of the guard; the new boundary tests close this.

### Verified (final, exact committed state)
- CPython 3.10.22: full suite with coverage -> **71983 passed, 152 skipped, 0 failed**; **100% (16825 stmts, 6396 branches, 0 missing)**. (Before boundary tests: 71980 passed, 99%.)
- CPython 3.14.4: full suite with coverage -> **71988 passed, 147 skipped, 0 failed**; **100% (16825/6396)**.
- `mypy ethscan/ tests/` -> clean, 417 source files (both interpreters).
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> all passed (both).
- `check_readme.py` -> 54 commands, 0 drift both directions, exit 0.
- `git diff --check` clean; packaging tests on 3.10 -> 13 passed; new depth tests pass on both; focused 3.10 run (fileio/jwt/tls/headers/oracle-scripts) -> 109 passed.
- Differential check: new iterative sanitizer vs the old recursive implementation on 20,000 random nested structures -> 0 mismatches.
- Comparator negative tests: same-type both-raise -> pass; different-type -> mismatch; one-sided -> mismatch; output difference -> mismatch; equal -> pass.

## Next task (for the next agent)

None pending. The assigned cross-version verification is complete.

## Status: cross-version verification complete (Sun Dec 20 2026)

Verified the full suite plus 100% branch coverage on Python 3.11, 3.12, and 3.13 using uv clean venvs, reproducing the 3.10 method (`uv venv --python 3.X` -> `uv pip install -e ".[dev]"` with pip/setuptools seeded into each clean venv so the packaging probes' `python -m pip` works -> coverage-gated pytest -> mypy -> ruff -> check_readme).

| Version | pytest | coverage (branch) | mypy | ruff | check_readme |
|---------|--------|-------------------|------|------|--------------|
| 3.11.18 | 71988 passed, 147 skipped, 0 failed | TOTAL 100% (16825 stmts, 6396 branches, 0 missing) | clean, 417 files | all passed | 54/54, exit 0 |
| 3.12.16 | 71988 passed, 147 skipped, 0 failed | TOTAL 100% (16825 stmts, 6396 branches, 0 missing) | clean, 417 files | all passed | exit 0 |
| 3.13.18 | 71988 passed, 147 skipped, 0 failed | TOTAL 100% (16825 stmts, 6396 branches, 0 missing) | clean, 417 files | all passed | exit 0 |

Matches Python 3.14.4 exactly (71988 passed, 147 skipped, 0 failed; 100% 16825/6396). No source, test, oracle, or packaging changes were needed; nothing committed (controller commits). No version-verification entry point was added: the repo has no root `scripts/` dir, no tox/nox, and `.github/scripts/` holds only controller infrastructure, so per the task's "otherwise report no source changes needed" clause, no file was created.

Constraints honored: `.github/workflows/**` untouched; fixed 3.10 issues not re-probed; `oracle`/`postgresql` empty-target contract and `ethscan/cli.py:4318` unreachable guard preserved; safety and 100% branch coverage preserved on all four interpreters (3.10, 3.11, 3.12, 3.13, 3.14).

## Session (Sun Dec 20 2026): independent re-verification of fully green baseline (this session — confirmed first-hand)

- `git status --short` -> clean; working tree clean, no uncommitted changes.
- `python -m mypy ethscan/ tests/` -> **Success: no issues found in 417 source files**.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> **All checks passed**.
- `python3 check_readme.py` -> **54 commands, 0 drift both directions; exit 0**.
- `python3 -m pytest tests/test_version.py tests/test_cidr.py tests/test_radix.py tests/test_validate.py tests/test_config.py tests/test_cli_cov_gaps.py -q` -> **549 passed, 0 failed**.
- No source or test changes made; no reproducible defect found after independent re-verification. Fabricating work on a fully green repo rejected per reliability rules 5/6. Nothing committed (controller commits).