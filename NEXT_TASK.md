# Next Task

## Current State
Repository fully green:
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70357 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Executed the queued extras-present install-path probe from a fresh tree copy in `/tmp` (repo untouched), all runs from outside the repo. venv1 (README dev flow: `pip install -r requirements.txt` + `pip install -e .`) and venv2 (`pip install .[dns]`, non-editable): pip list = click 8.5.1 / dnspython 2.9.2 / ethscan 0.1.0 / PyYAML 6.0.4 (+ pip), `find_spec("dns")` resolves, `find_spec("pytest")` is None, imports resolve to the editable copy / site-packages respectively with `py.typed` present, `ethscan version` (script and `python -m ethscan`) reports `"dnspython": "2.9.2"`. DNS paths graceful with no traceback in both: `resolve --target localhost` (A/AAAA, `dnspython_available: true`), `resolve --target 127.0.0.1` (PTR via dnspython -> `localhost.`), `dns --target localhost --types MX,NS` and `--server 192.0.2.1` (in-band empty results, exit 0). No defect; no packaging/README/pyproject change.
- Only repo change: +17-line docstring paragraph in `tests/test_packaging.py` recording the probe (mirroring the editable paragraph). No new test: the `requirements.txt == runtime + dns extra` and runtime-deps invariants are already guarded. Ancillary: `ruff check` on all 43 `oracle_verify_*.py` scripts is clean. Probe artifacts in `/tmp` deleted. Not committed (controller commits).

## Next task
- Full test suite from the extracted sdist (distinct from the runtime install-from-sdist smoke already evidenced, and from the prior 12-test spot check — the sdist's shipped test tree has never run standalone at scale, and the one defect class already found there was test-tree completeness): build the sdist from a `/tmp` copy via the declared `setuptools.build_meta` backend (`python -m build` is absent here; use a throwaway venv with `build`, building outside the repo tree), extract to a fresh `/tmp` dir, and in a clean venv (pytest/coverage + click/PyYAML/dnspython installed; ethscan resolving to the extracted tree via its `pythonpath=["."]` or an editable install of the extracted copy) run the FULL suite from the extracted tree. Classify any failure that is a shipped-file gap (missing fixture/file, oracle discovery, FileNotFoundError) vs. an environment artifact (no `.git` — version git-info is graceful by design; `check_readme.py` deliberately not shipped and not read by tests). Fix only on reproduction (smallest `MANIFEST.in` change), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges (pattern: `test_manifest_in_ships_the_root_files_the_tests_read`), and re-run the in-repo full gate. Do not re-run the runtime install-from-sdist smoke or re-probe wheel/editable/extras unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
