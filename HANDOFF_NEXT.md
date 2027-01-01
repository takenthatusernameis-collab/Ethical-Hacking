# Handoff — true HEAD `5d07c72` (docs-only on `0272da7`); 3.15 pristine-sdist full gate closed; full matrix current

## State
- True HEAD `5d07c72` (docs-only: HANDOFF_NEXT.md/NEXT_TASK.md/TASK.md). Code identical to `0272da7`; the prior handoff's `0272da7` reference was stale by this docs-only commit.
- Working tree clean before this session's doc edits; no `ethscan/` or test changes this session.
- Prior substantive fixes remain committed: `4c5a09d` (null `contains` VALID_CASES + `oracle_check_ip`), `aaea4eb` (`_check_cidr`/`_check_cidrs` oracles), `c9784e1` (deferred config `--validate`), the 3.15 jwt strict-base64url fix (`ethscan/jwt.py::_b64url_decode` + `oracle_verify_jwt.py`), typing hygiene, `0272da7` (`_set_nested` scalar-intermediate refusal + 5 tests), and the docs-only `5d07c72`.
- Full interpreter matrix at code HEAD `0272da7`, in-repo with branch coverage: 3.10.22 78068/153/0 (1382.96s); 3.11.18 78073/148/0 (1463.20s); 3.12.16 78073/148/0 + benign tarfile warning (1403.59s); 3.13.18 78073/148/0 + same warning (1436.08s); 3.14.4 78073/148/0 (502.29s); 3.15.3 78073/148/0 (659.85s). Coverage 100% (17642/6796/0) on every interpreter.
- Pristine sdist cells: 3.10.22 from `git archive 0272da7` -> 78068/153/0 (1152.38s), 100% (17642/6796/0). 3.15.3 from `git archive 5d07c72` (code == 0272da7) -> 78073/148/0 (605.65s), 100% (17642/6796/0). The 3.15 sdist cell is now closed; the sdist matrix is current at the final HEAD.
- Quick gates at `5d07c72`: `mypy ethscan/ tests/ oracle_verify_*.py` -> Success, 499 files; `ruff check` all passed; `check_readme.py` 54/54 no drift; `git diff --check` clean.
- Oracle sweep at HEAD: `scripts/verify_oracles.sh` -> 58/58 exit 0 under 3.14 and 3.15.
- The 5-skip delta vs 3.11+ (153 vs 148) is exactly the five intentional `sys.version_info < (3, 11)` skips for the int-to-str digit limit; same total test count (78221), only skip redistribution.

## What changed
- No `ethscan/` or test changes this session. This session closed the last open evidence cell (3.15 pristine sdist at `5d07c72`) and updated HANDOFF_NEXT.md/NEXT_TASK.md/TASK.md (uncommitted; controller commits).
- Sdist-gate harness note: the clean 3.15 venv must include `setuptools` (declared build requirement; dev extra includes it). Without it, 4 `tests/test_packaging.py` build tests fail with `ModuleNotFoundError: No module named 'setuptools'` - a harness prerequisite, not a repo defect. With setuptools 84.2.1, they pass. This was not present in the prior 3.10 sdist run only because that venv explicitly installed setuptools.
- The 3.15 sdist run: built from `git archive 5d07c72` via setuptools `build_meta.build_sdist`, extracted, installed the sdist into a clean 3.15.3 venv (import verified from site-packages, `ethscan --version` works), then ran the full suite with branch coverage from the extracted tree.

## Verified edge cases / evidence
- `git diff --stat 0272da7 5d07c72` -> only HANDOFF_NEXT.md/NEXT_TASK.md/TASK.md (docs-only); code unchanged.
- Pristine 3.15 sdist: `78073 passed, 148 skipped in 605.65s`; `PYTEST_EXIT=0`; `coverage report --fail-under=100` -> `COV_EXIT=0`; TOTAL 17642/0/6796/0/100%.
- Quick gates at `5d07c72`: mypy Success 499 files; ruff All checks passed; check_readme 54/54 no drift; `git diff --check` clean.
- sdist contents include the full tests tree, all `oracle_verify_*.py`, `ethscan/py.typed`, README/LICENSE/requirements/check_readme, pyproject/setup.cfg; no shipped-file gaps.
- Installed-from-sdist smoke: `import ethscan` resolves to `.../site-packages/ethscan/__init__.py`; `ethscan --version` -> `ethscan, version 0.1.0`.

## Unresolved / intentionally out of scope
- No functional gaps. The prior documented items remain intentional: `config --validate` missing-base ambiguity, `oracle`/`postgresql` empty-target in-band exit 0, `ethscan/cli.py:4318` unreachable defensive guard, PBKDF2+NTLM unsupported.
- Optional: none. The sdist matrix is fully current (3.10 in-repo+sdist, 3.11-3.15 in-repo, 3.15 sdist).

## Next task
- **None pending.** The repo is fully green at `5d07c72` (code `0272da7`) with 100% branch coverage and all sdist/interpreter cells current. Do not fabricate work or repeat verification-only sessions. If future work is required, pick one bounded, high-value, reproducible improvement, reproduce it first, apply the smallest reversible change, add/mirror tests, and rerun focused then the full gate on affected interpreters. Preserve 100% coverage, safety controls, and the 3.15 jwt strict-decode fix.
