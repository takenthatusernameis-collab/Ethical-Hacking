# Handoff — CPython 3.10 pristine-sdist full gate closed at true HEAD c6647e8 (complete; next task: CPython 3.15.3 full gate)

## State
- True HEAD `c6647e8` (docs-only commit on top of `66ec79a`; the prior handoff's `66ec79a` reference is stale by one docs-only commit). Working tree clean before this session's doc edits; no source/test changes this session; no manual commit (controller commits).
- `c6647e8` changes only HANDOFF_NEXT.md/NEXT_TASK.md/TASK.md and is **not** project progress.
- Substantive prior fixes remain committed: `4c5a09d` (null `contains` VALID_CASES + `oracle_check_ip`), `aaea4eb` (`_check_cidr`/`_check_cidrs` oracles), `c9784e1` (deferred config `--validate` fix), plus typing-hygiene/test additions.
- 3.10.22 floor gate closed at exact HEAD via pristine sdist (below). 3.14 full gate green at `66ec79a` (78068/148/0); `c6647e8` is docs-only. Prior 3.11–3.13 full gates reference commit `87e9110`, which is absent from this truncated 10-commit clone; re-verification at exact `c6647e8` is not available, so those cells are listed as not re-verified here.
- Quick gates at `c6647e8` first-hand: mypy 499 files clean; ruff all checks passed; check_readme 54/54 no drift; `git diff --check` clean.

## CPython 3.10 pristine-sdist full gate (completed this session)
- Provisioned CPython 3.10.22 with `uv python install 3.10` (uv 0.14.0; network available; no 3.10 was installed previously).
- Built pristine sdist from `git archive HEAD` (`c6647e8`) via `uv build --sdist`; extracted to `/tmp/ethscan310/tree/ethscan-0.1.0`; clean venv `/tmp/ethscan310/venv` (Python 3.10.22) with pytest/coverage/click/PyYAML/dnspython/setuptools/pip.
- First venv lacked pip → 2 `tests/test_packaging.py` failures (`No module named 'pip'` in the install subprocess); harness/venv issue, not a repo defect. After installing pip, full re-run:
  - `78063 passed, 153 skipped, 0 failed` (1403.72s), `pytest_exit=0`.
  - coverage TOTAL **100%** (17627 stmts, 6788 branches, 0 missing).
- The 5-skip delta vs the 3.14 run (78068/148) is exactly the five intentional `sys.version_info < (3, 11)` skips for the 3.11+ int-to-str digit limit: `test_cli.py::test_config_with_huge_int_value_is_parse_error_not_crash`, `test_cli.py::test_jwt_huge_int_claim_does_not_crash`, `test_config.py::test_load_config_huge_int_value_is_parse_error`, `test_config.py::test_parse_set_value_huge_int_falls_back_to_string`, `test_jwt.py::test_parse_jwt_segment_with_huge_int_claim`. Confirmed individually under 3.10 (5 skipped, correct reason) and under 3.14 (5 passed). Same total test count; only skip redistribution.
- Sdist contents verified: full tests tree (incl. `test_config_validate_deferred_values.py`, `test_oracle_verify_cli.py`), all `oracle_verify_*.py`, `ethscan/py.typed`, README/LICENSE/requirements/check_readme, pyproject/setup.cfg; no shipped-file gaps.

## What changed
- No `ethscan/` or test changes this session. Only this handoff/NEXT_TASK doc update (and a TASK.md log entry). The substantive prior fixes are already committed. Docs-only commits are not counted as project progress.

## Verified edge cases / evidence
- 3.10 floor now execution-verified at exact HEAD from the packaged sdist, with 100% branch coverage and 0 failures; the 5 skips are intentional interpreter-version gates, not defects.
- Prior real fixes remain covered: deferred config `--validate` parity (30 new tests), `_check_cidr`/`_check_cidrs` 100% oracle matrix, null `contains`/command parity, `_check_ip` oracle.

## Unresolved / intentionally out of scope
- 3.11–3.13 at exact `c6647e8` are not re-verified in this session (prior evidence commit `87e9110` is absent from this clone); 3.15.3 has never been gated.
- `config --validate` does not flag a cidr/radix command with no base input when the config omits it (runtime exit 2 unless CLI supplies it). Ambiguous; left as-is per established convention.
- `oracle`/`postgresql` empty-target handling intentionally unchanged (in-band exit 0 contract).
- `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation (do not add coverage pragmas/exemptions).
- PBKDF2+NTLM unsupported (documented).

## Next task
**Close the last interpreter cell: full gate on CPython 3.15.3 at exact HEAD `c6647e8`.**
- Provision 3.15.3 if needed (`uv python install 3.15`; `/opt/hostedtoolcache/Python/3.15.3` exists), build the sdist from `git archive HEAD`, extract, and run the full suite with branch coverage in a clean venv (pytest/coverage/click/PyYAML/dnspython/setuptools/pip). Also run mypy/ruff/check_readme at the same commit.
- Expected parity: ~78063+ passed / ~153 skipped / 0 failed, coverage 100% (17627/6788/0); the five 3.11+-only skips should still skip. Any new 3.15-specific skip/failure must be investigated, not assumed.
- If it passes, record it and the next task becomes "none pending"; do not fabricate work. If it fails, reproduce minimally, fix one module minimally, mirror affected oracle tests, and rerun focused then the full gate.
- Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); smallest reversible change; rerun focused then full gate after any change; do not add coverage pragmas/exemptions to force 100%; do not repeat a failed approach unchanged after 5 consecutive failures — record evidence and choose a materially different approach.
- Optional secondary: re-run 3.11–3.13 full gates at exact `c6647e8` if full interpreter parity is wanted.