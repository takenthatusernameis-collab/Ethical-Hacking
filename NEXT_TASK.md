# Next Task

## Current State
Repository fully green:
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70344 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 375 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Reproduced and fixed a YAML alias-expansion ("billion laughs") hang in config loading: anchors nested as `&aN [*a(N-1), *a(N-1)]` under `defaults` expanded exponentially (level 20 -> 662 MB rendered output in 8.2 s; level 26 -> `load_config` alone exceeded a 15 s timeout), and `load_config` runs for every command. The prior cyclic-YAML check could not see this DAG shape.
- Fix in `ethscan/config.py`: `MAX_CONFIG_EXPANDED_NODES = 100_000`; `_has_circular_reference` now counts expanded visits and rejects past the bound (stopping after one bounded pass, ~0.04 s on the level-26 bomb), keeping the ancestor-cycle detection and the existing parse-error message substring ("circular reference"), now extended with "or aliases that expand excessively". No formatter/oracle change needed (`oracle_verify_config.py` excludes `load_config`; re-verified passing, 7355 checks).
- Tests (+3): shared-DAG helper cases (depth 10 accepted / depth 30 rejected), `load_config` bomb parse error, CLI `config` bomb parse-error-not-hang. Mutation (budget check disabled) -> helper test exceeded a 20 s timeout; restored -> 3 passed in 0.44 s.
- Ruled out with evidence this session (do not re-probe unchanged): TASK.md's mac bare-target task (already implemented and verified live); CLI numeric-option bounds (all 54 commands enumerated — every numeric option is `IntRange`/`_FiniteFloatRange`, config values go through the same converters); broken pipe (exit 1, no traceback); Nmap XML entity expansion (expat amplification limit -> usage error exit 2 in 0.14 s).

## Next task
- Fresh-install packaging probe (not yet evidenced): build the project (`python3 -m build` or `pip wheel .`) and install the artifact into a clean venv WITHOUT the dev extras (no dnspython, no pytest), then smoke-test the installed console script and `python -m ethscan` (`version`, `--help`, one offline command such as `cidr`) from a directory outside the repo. The test suite always runs from the source tree (`pythonpath = ["."]`), so a packaging defect (missing module data, broken entry point, hard dnspython import) would be invisible to it. Fix only on reproduction, smallest packaging change, and re-run the full gate. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
