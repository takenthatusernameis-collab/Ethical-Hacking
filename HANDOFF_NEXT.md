# Handoff

## This session (Sun Dec 13 2026)
Executed the queued sdist fresh-install probe. The runtime sdist is sound (`py.typed`, README, LICENSE all ship; install-from-sdist works), but the extracted sdist could not run its own shipped tests: setuptools' defaults omitted `tests/conftest.py`, `requirements.txt`, and the root `oracle_verify_*.py` scripts. Fixed with a 3-line `MANIFEST.in` and one guard test.

## What changed
- New `MANIFEST.in`: `include requirements.txt`, `include tests/conftest.py`, `include oracle_verify_*.py`.
- Tests (+1): `tests/test_packaging.py` now has 10 tests; new `test_manifest_in_ships_the_root_files_the_tests_read` parses MANIFEST.in `include` lines and asserts they cover `requirements.txt`, `tests/conftest.py`, and a pattern matching the root oracle scripts. Module docstring records the sdist probe finding.
- No `ethscan/`, `pyproject.toml`, or README change. Working tree diff is exactly `MANIFEST.in` (new) + `tests/test_packaging.py` (+42 lines). Not committed (controller commits).

## Sdist probe (evidence)
- Built with the declared backend directly (`python3 -m build` is not installed in this env; `setuptools.build_meta.build_sdist` is the same code path `python -m build --sdist` and pip's isolated build use): pre-fix `ethscan-0.1.0.tar.gz` 1.1M, 391 entries. All 61 `ethscan/` files present byte-identical, including `ethscan/py.typed`; README.md, LICENSE, pyproject.toml, PKG-INFO present. PKG-INFO: `Requires-Dist` click/pyyaml only (+ extras); entry point `ethscan = ethscan.cli:cli`. Missing: `tests/conftest.py` (315/316 tests shipped — setuptools' default test glob matches `test_*.py` only), `requirements.txt`, all 43 `oracle_verify_*.py`, `check_readme.py`.
- Reproduced in the extracted pre-fix sdist (system pytest): `fixture 'no_external_network' not found` (`test_file_option_sweep.py[audit]`); `test_packaging.py::test_requirements_txt_...` FileNotFoundError on `requirements.txt`; oracle-discovery guard `assert 0 >= 40`.
- Install-from-sdist (pre-fix sdist) into a clean venv: pip list = click 8.5.1, ethscan 0.1.0, PyYAML 6.0.4 only (`find_spec("dns")`/`find_spec("pytest")` = None); wheel built from the sdist = 347133 bytes (identical size to the direct-wheel probe); from outside the repo `ethscan --help`/`version`, `python -m ethscan version`, `cidr` all exit 0; `py.typed` installed; imports resolve to venv site-packages.
- Post-fix sdist: 1.3M; MANIFEST.in, requirements.txt, tests/conftest.py present; tests 316/316, oracle scripts 43/43, ethscan missing = []. Extracted post-fix tree: the previously failing selections (fixture node + all 10 packaging tests + discovery) -> 12 passed. Fresh clean venv install from the fixed sdist: same 3 packages, wheel again 347133 bytes, installed file sets identical between the two venvs, smoke (script version, module --help, cidr) exit 0, `py.typed` installed.

## What was actually verified (evidence)
- Focused: `pytest tests/test_packaging.py -q` -> 10 passed (was 9).
- Mutation: `tests/conftest.py` line removed from MANIFEST.in -> new guard test fails; restored -> 10 passed.
- Full gate green:
  - `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70354 passed, 147 skipped, 0 failed (baseline 70353; +1 new test)
  - `python3 -m coverage report` -> TOTAL 100% (16527 stmts, 6274 branches, 0 missing)
  - `python3 -m mypy ethscan/ tests/` -> Success: no issues found in 376 source files
  - `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
  - `python3 check_readme.py` -> 54 commands, 0 drift both directions
  - `git diff --check` clean; no trailing whitespace in new/edited files
- Probe artifacts (sdists, extracted trees, both venvs) stayed in `/tmp/ethscan-sdistprobe` and were deleted; repo `ethscan.egg-info/` from the sdist builds was removed.

## Blockers
- None.

## Approaches already tried / ruled out
- Wheel fresh-install probe (prior session): no defect — not repeated.
- Runtime sdist defect (missing `py.typed`/README/LICENSE): ruled out, they ship. The defect was test-tree completeness only; the wheel is unaffected by MANIFEST.in.
- Building an sdist inside a unit test: rejected — heavy, mutates `ethscan.egg-info/` in the repo root, and setuptools is not a declared test dependency. The MANIFEST.in content guard is the deterministic offline invariant instead.
- Adding `check_readme.py` to MANIFEST.in: deliberately not done — grep-verified no test reads it (manual gate script only, `tests/test_readme_sync.py` re-implements its pattern). Revisit only with evidence of a consumer.
- All prior closed angles stand (YAML alias-expansion fix, formatter hostile sweeps, deep nesting at every parser, cyclic YAML, CLI numeric bounds, broken pipe, Nmap XML entity expansion, README/coverage-config guards, empty-target except the intentional `oracle`/`postgresql` contract, mac bare-target task already implemented).

## Next task
- Editable-install probe (the one packaging surface not yet evidenced): in a clean venv without dev extras, run `pip install -e .` (from a copy of the tree or the repo root, then clean any `__editable__` artifacts the repo build leaves behind), and smoke-test the installed `ethscan` script and `python -m ethscan` (`version`, `--help`, `cidr`) from a directory outside the repo; verify imports resolve to the intended location, `find_spec("dns")`/`find_spec("pytest")` are None, and `py.typed` is visible to type checkers through the editable path. Fix only on reproduction (smallest packaging change), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges, and re-run the full gate. Do not re-probe the wheel or sdist unchanged (both evidenced, including install-from-sdist). `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
