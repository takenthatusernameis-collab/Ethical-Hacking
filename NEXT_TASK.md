# Next Task

## Current State
Repository fully green:
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70353 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 376 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Executed the queued fresh-install packaging probe: built `ethscan-0.1.0-py3-none-any.whl` via `pip wheel .` (`python -m build` is not installed in this env), confirmed the wheel contains every `ethscan/*.py` plus `py.typed` with the correct console-script entry point and click/pyyaml-only runtime metadata, installed it into a clean venv with no dev extras (no dnspython, no pytest), and smoke-tested from outside the repo: `ethscan --help`, `ethscan version` (`"dnspython": "not installed"`), `python -m ethscan --help`/`version`, offline `cidr`/`validate`/`hash`/`config`, stdlib-fallback `resolve`/`dns` (`dnspython_available: false`), and all 54 subcommand `--help` outputs — all exit 0. No packaging defect reproduced; no source/pyproject/README change.
- Encoded the verified invariants durably as `tests/test_packaging.py` (+9 tests, real TOML parsing like `test_coverage_config_gate.py`): console-script target resolves to the real `cli` group, pyproject version == `ethscan.__version__`, runtime deps exactly `{click, pyyaml}`, dnspython only via the `dns` extra, `packages.find` includes `ethscan`, `py.typed` declared and present, setuptools build backend, and `requirements.txt` == runtime + dns extra. Mutation-verified (broken entry point / version drift / dnspython-in-core each fail the guard; restored -> green).
- Probe artifacts kept in `/tmp` and deleted; repo build artifacts removed. Not committed (controller commits).

## Next task
- sdist fresh-install probe (distinct artifact surface, not yet evidenced): there is no `MANIFEST.in`/`setup.py`/`setup.cfg`, so sdist contents rest on setuptools defaults — verify whether `ethscan/py.typed`, README, and LICENSE ship in the sdist. Build the sdist (throwaway `/tmp` venv with the `build` package if needed), compare its listing with the wheel/source, install FROM THE SDIST into a clean venv without dev extras, and smoke-test the installed `ethscan` script and `python -m ethscan` (`version`, `--help`, `cidr`) from outside the repo. Fix only on reproduction (smallest packaging change, e.g. `MANIFEST.in` if `py.typed` is missing), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges, and re-run the full gate. Do not re-probe the wheel unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
