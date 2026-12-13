# Handoff

## This session (Sun Dec 13 2026)
Executed the propagation task with no concrete queued fix: prior HANDOFF_NEXT/NEXT_TASK said "none pending" (stale in one respect — TASK.md's tail mac task was already implemented), so I probed new angles and reproduced/fixed a real YAML alias-expansion ("billion laughs") hang in the config loader.

## What changed
- `ethscan/config.py`:
  - Added `MAX_CONFIG_EXPANDED_NODES = 100_000` — an upper bound on the expanded node count of the retained config sections. Real configs hold scalar option values; the bound is generous for them and the enforcing walk stops the moment it is exceeded.
  - `_has_circular_reference` now also counts expanded visits (each occurrence of a shared alias counts again, which is exactly the expanded size) and returns `True` past the bound, in addition to the existing ancestor-cycle detection. Docstring updated to state both shapes.
  - `load_config` parse-error message extended to "...config contains a circular reference or aliases that expand excessively" (existing "circular reference" substring preserved, so prior tests pass unchanged).
- Tests (+3): `tests/test_config.py::test_has_circular_reference_alias_expansion` (depth-10 shared DAG accepted, depth-30 rejected), `tests/test_config.py::test_load_config_alias_expansion_bomb_is_parse_error`, `tests/test_cli.py::test_config_with_alias_expansion_bomb_is_parse_error_not_hang`.
- No oracle mirror needed: `oracle_verify_config.py` excludes `load_config` (file I/O/PyYAML) and the formatters are unchanged (verified still passing).
- Probe artifacts were kept in /tmp and deleted; no stray repo files.

## Defect reproduced (pre-fix evidence)
- YAML anchors nested as `&aN [*a(N-1), *a(N-1)]` under `defaults` (the retained section): level 16 rendered a 34 MB JSON report in 0.6 s; level 20 rendered 662 MB in 8.2 s; level 26 did not finish `load_config` alone within a 15 s timeout. Since `load_config` runs in the CLI group callback, every command invocation hung on such a file. The prior cyclic-YAML fix could not see this shape (a DAG, not a cycle).
- Post-fix: level-26 file loads in ~0.09 s and all commands proceed with the in-band parse error (CLI `config` exit 0 with `parse_error`; `version` unaffected, exit 0).

## What was actually verified (evidence)
- Focused: `pytest tests/test_config.py tests/test_cli.py -q -k "circular or alias or expansion"` -> 55 passed; `tests/test_config.py tests/test_config_hostile_sweep.py` -> 129 passed; `python3 oracle_verify_config.py` -> ALL VERIFICATIONS PASSED (7355 checks).
- Mutation: disabling the budget check (`if False and visits > ...`) -> the new helper test did not finish within a 20 s timeout (the original hang); restored -> the 3 new tests pass in 0.44 s.
- Full gate green:
  - `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70344 passed, 147 skipped, 0 failed (274 s; baseline 70341, +3 new tests)
  - `python3 -m coverage report` -> TOTAL 100% (16527 stmts, 6274 branches, 0 missing)
  - `python3 -m mypy ethscan/ tests/` -> Success: no issues found in 375 source files
  - `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
  - `python3 check_readme.py` -> 54 commands, 0 drift both directions
  - `git diff --check` clean; diff is exactly `ethscan/config.py`, `tests/test_config.py`, `tests/test_cli.py` (+ handoff docs). Not committed (controller commits).

## Blockers
- None.

## Approaches already tried / ruled out
- TASK.md tail's mac `_normalize_target` task: already implemented (single-colon suffix stripped, present in the imported tree). Verified live: `host:notaport -> host`, `MAC:port` preserved, `::1` preserved. Do not redo.
- CLI numeric-option bounds: enumerated every Click numeric parameter across all 54 commands — all are `IntRange` with `min >= 1` (or valid port ranges) and timeouts are `_FiniteFloatRange`; config-file values pass through the same converters. No unbounded traceback path found. Do not re-probe unchanged.
- Broken pipe: large output to a closed pipe exits 1 with no traceback (Click handles it). Not a defect on current evidence.
- Nmap XML entity expansion (billion laughs via DTD): probed this session — expat's amplification limit rejects it (`invalid Nmap XML: limit on input amplification factor ... breached`) as a usage error, exit 2, in 0.14 s. Ruled out; do not re-probe unchanged.
- All prior closed angles stand (formatter hostile sweeps, deep nesting at every parser, cyclic YAML, strict-JSON sources, int digit limit, bare-port handling, empty-target except the intentional `oracle`/`postgresql` contract).

## Next task
- Fresh-install packaging probe (not yet evidenced): build the project (`python3 -m build` or `pip wheel .`) and install the artifact into a clean venv WITHOUT the dev extras (no dnspython, no pytest), then smoke-test the installed console script and `python -m ethscan` (`version`, `--help`, one offline command such as `cidr`) from a directory outside the repo. The test suite always runs from the source tree (`pythonpath = ["."]`), so a packaging defect (missing module data, broken entry point, hard dnspython import) would be invisible to it. Fix only on reproduction, smallest packaging change, and re-run the full gate. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
