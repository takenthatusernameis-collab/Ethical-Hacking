# Next Task

## Current State
Repository fully green:
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70354 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 376 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Executed the queued sdist fresh-install probe: built `ethscan-0.1.0.tar.gz` via the declared `setuptools.build_meta` backend (`python -m build` is not installed in this env). All 61 `ethscan/` files ship byte-identical including `py.typed`, plus README, LICENSE, pyproject.toml; PKG-INFO runtime deps are click/pyyaml only. Installed from the sdist into a clean venv (click/ethscan/PyYAML only, no dnspython/pytest): wheel built from the sdist is 347133 bytes (identical size to the direct-wheel probe), and `ethscan --help`/`version`, `python -m ethscan version`, and `cidr` all exit 0 from outside the repo with imports resolving to site-packages.
- Reproduced a real sdist-completeness defect in the extracted pre-fix sdist: setuptools' defaults omitted `tests/conftest.py` (default test glob matches `test_*.py` only), `requirements.txt`, and all 43 root `oracle_verify_*.py` scripts — so the shipped tests could not run from the sdist (`fixture 'no_external_network' not found`, packaging requirements FileNotFoundError, oracle discovery `0 >= 40`).
- Fix: new `MANIFEST.in` (3 `include` lines for exactly those files) + 1 guard test in `tests/test_packaging.py` (10 total) asserting MANIFEST.in ships them; mutation-verified (removing the conftest line fails the guard; restored -> green). Post-fix sdist ships tests 316/316 and oracle scripts 43/43; extracted-tree selections that failed pre-fix now pass (12 passed); a second clean-venv install from the fixed sdist reproduces the same smoke results and identical installed file set. `check_readme.py` deliberately not shipped (no test reads it; manual gate script only).
- Probe artifacts kept in `/tmp` and deleted; repo `ethscan.egg-info/` removed. Not committed (controller commits).

## Next task
- Editable-install probe (the one packaging surface not yet evidenced): in a clean venv without dev extras, run `pip install -e .`, smoke-test the installed `ethscan` script and `python -m ethscan` (`version`, `--help`, `cidr`) from outside the repo, and verify imports resolve to the intended location, `dns`/`pytest` are absent, and `py.typed` is visible through the editable path. Fix only on reproduction (smallest packaging change), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges, and re-run the full gate. Do not re-probe the wheel or sdist unchanged (both evidenced, including install-from-sdist). `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
