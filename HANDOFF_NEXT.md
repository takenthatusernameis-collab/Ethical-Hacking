# Handoff

## This session (Sun Dec 13 2026)
Executed the fresh-install packaging probe queued by the prior session. No packaging defect reproduced in the wheel; encoded the verified invariants as a permanent deterministic guard test instead of a one-off probe.

## What changed
- Tests (+9): new `tests/test_packaging.py` — parses `pyproject.toml` with a real TOML parser (`tomllib`/`tomli`, following the `test_coverage_config_gate.py` precedent) and asserts: parser is not vacuous (`[project] name == "ethscan"`); console script `ethscan = "ethscan.cli:cli"` resolves to the same `cli` group that `python -m ethscan` exposes; pyproject version matches `ethscan.__version__`; runtime dependencies are exactly `{click, pyyaml}`; dnspython is in the optional `dns` extra; `[tool.setuptools.packages.find]` (`where = ["."]`, include matches `ethscan`); `py.typed` is declared package-data and exists; build-system is `setuptools.build_meta` with setuptools required; `requirements.txt` equals runtime deps plus the `dns` extra (the documented full-install path).
- No source (`ethscan/`), `pyproject.toml`, or README change — no defect reproduced, so no packaging fix was made.
- Probe artifacts (wheel, clean venv) stayed in `/tmp/ethscan-packprobe` and were deleted; repo `build/` + `ethscan.egg-info/` from the wheel build were removed. Working tree diff is exactly `tests/test_packaging.py` (+ handoff docs). Not committed (controller commits).

## Fresh-install probe (evidence)
- `python3 -m build` unavailable in this env (`No module named build`), so built with the queued fallback: `python3 -m pip wheel . --no-deps` -> `ethscan-0.1.0-py3-none-any.whl` (347133 bytes). Wheel contents == source tree: every `ethscan/*.py` plus `py.typed`, `entry_points.txt` = `ethscan = ethscan.cli:cli`, METADATA `Requires-Dist` = click/pyyaml only (dnspython/mypy/pytest/ruff/coverage under extras).
- Clean venv (`python3 -m venv`, NO dev extras, NO system site): `pip list` = click 8.5.1, ethscan 0.1.0, PyYAML 6.0.4 only; `find_spec("dns")` and `find_spec("pytest")` both `None`.
- From `/tmp/ethscan-packprobe/outside` (outside the repo): installed `ethscan --help` exit 0 (54 commands listed); `ethscan version` exit 0 with `"dnspython": "not installed"`; `python -m ethscan --help`/`version` exit 0; imported module file resolves under the venv's site-packages (not the source tree).
- Offline commands exit 0 without dnspython: `cidr --cidr 192.168.1.0/24`, `cidr --contains`, `validate`, `hash`, `config`. DNS-dependent commands degrade to stdlib fallback (`dnspython_available: false`): `resolve --target localhost` (A 127.0.0.1, AAAA ::1), `dns --target example.com`. All 54 subcommand `--help` outputs exit 0 without dnspython.

## What was actually verified (evidence)
- Focused: `pytest tests/test_packaging.py -q` -> 9 passed; `tests/test_packaging.py tests/test_main.py tests/test_version.py tests/test_readme_sync.py tests/test_coverage_config_gate.py` -> 56 passed.
- Mutation: pyproject entry point changed to `ethscan.cli:nope` and version to `9.9.9` -> the 2 corresponding guard tests fail (7 pass); `dnspython` added to core dependencies -> `test_runtime_dependencies_are_click_and_pyyaml_only` fails. Restored from backup each time -> 9 passed; `git diff pyproject.toml` empty.
- Full gate green:
  - `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70353 passed, 147 skipped, 0 failed (baseline 70344; +9 new tests)
  - `python3 -m coverage report` -> TOTAL 100% (16527 stmts, 6274 branches, 0 missing)
  - `python3 -m mypy ethscan/ tests/` -> Success: no issues found in 376 source files
  - `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
  - `python3 check_readme.py` -> 54 commands, 0 drift both directions
  - `git diff --check` clean (new test file also checked for trailing whitespace: none)

## Blockers
- None.

## Approaches already tried / ruled out
- Wheel fresh-install probe (this session): no defect — do not re-probe unchanged. `python -m build` equivalence is already covered by the same setuptools backend via `pip wheel`.
- All prior closed angles stand (YAML alias-expansion fix, formatter hostile sweeps, deep nesting at every parser, cyclic YAML, CLI numeric bounds, broken pipe, Nmap XML entity expansion, README/coverage-config guards, empty-target except the intentional `oracle`/`postgresql` contract, mac bare-target task already implemented).

## Next task
- sdist fresh-install probe (distinct artifact surface, not yet evidenced): the wheel is verified, but sdist contents depend on setuptools' default file inclusion (there is no `MANIFEST.in`, `setup.py`, or `setup.cfg` in the repo root) — in particular whether `ethscan/py.typed` (declared via `[tool.setuptools.package-data]`), README, and LICENSE ship in the sdist. Build the sdist (install the `build` package into a throwaway `/tmp` venv if needed, or an equivalent setuptools invocation), verify its file listing against the wheel/source, then install FROM THE SDIST into a clean venv without dev extras and smoke-test the installed `ethscan` script and `python -m ethscan` (`version`, `--help`, `cidr`) from a directory outside the repo. Fix only on reproduction (smallest packaging change, e.g. `MANIFEST.in` if `py.typed` is missing), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges, and re-run the full gate. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
