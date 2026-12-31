# Handoff — hash defaults parity fixed; global-defaults deferred validation remains

## State
- HEAD `8f96bac` == `origin/main`; the new fix is uncommitted in `ethscan/cli.py` and `tests/test_config_validate_deferred_values.py` (controller commits; do not commit manually).
- Working tree otherwise clean.

## What changed
- Reproduced a regression in the prior `config --validate` hash salt/iterations check: it only inspected `commands.hash` opts.
  - `defaults.salt: abc` + `commands.hash.iterations: 10` -> validate exited 1, `hash` exited 0 (false positive).
  - `defaults.iterations: 10` with no salt -> validate exited 0, `hash` exited 2 (false negative).
  - Command-level `salt: ""` / `iterations: null` correctly override defaults.
- Added `_hash_iterations_warning` (`ethscan/cli.py:893`) and its call site (`ethscan/cli.py:999-1005`). It merges command opts over global defaults (command keys override, including explicit nulls; absent keys fall back) and flags effective `iterations` with missing/empty `salt`. Removed the old command-opts-only inline check.
- Added 7 regression tests (`tests/test_config_validate_deferred_values.py:711-784`): 5 validate-vs-command parity cases (salt/iterations in command vs defaults, empty command salt override, null iteration override) and 2 direct non-mapping-defaults cases.

## Verified (this session, first-hand)
- Focused: 148 passed in `tests/test_config_validate_deferred_values.py`.
- Full: `python -m coverage run -m pytest tests/ -q` -> 78031 passed, 160 skipped, 0 failed (529.50s); `coverage report` -> 100% (17597 stmts, 6778 branches, 0 missing), exit 0.
- `python -m mypy ethscan/ tests/ oracle_verify_*.py` -> Success, 499 files, 0 issues.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- `bash scripts/verify_oracles.sh` -> ORACLE_EXIT=0, SWEEP_DONE (58/58 exit 0).
- Manual parity: defaults.salt + command iterations -> validate 0 / hash 0; defaults.iterations only -> validate 1 / hash 2; command salt "" override -> validate 1 / hash 2; null iterations override -> validate 0 / hash 0.

## Remaining / intentional
- Global defaults with deferred values still escape validation (next task): e.g. `defaults: {ports: notaport}` + `commands: {scan: {target: 127.0.0.1}}` -> `--validate` exits 0 but `scan` exits 2. The `defaults` loop (`ethscan/cli.py:941-967`) runs only `_config_value_detail`, not `_deferred_config_value_detail`.
- `--set` stays permissive by design; `--validate` is the gate.
- Deliberate residuals: empty `radix.cidrs_option` with no `cidr_file` not flagged (missing input, not invalid value); `validate` command's `--ports`/`--contains` intentionally not flagged; `oracle`/`postgresql` empty-target handling intentionally out of scope (exit 0, in-band error per documented contract); unreachable defensive guards at `cli.py:4525`/`:4706` carry `# pragma: no cover` (the prior handoff's `cli.py:4318` is stale).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Do not add coverage pragmas/exemptions to force 100%. Do not fabricate defects on a green repo.

## Next task
- Fix global-defaults deferred validation parity, starting with `defaults.ports`. In `_config_value_warnings`, extend the `defaults` loop (`ethscan/cli.py:941-967`) to apply `_deferred_config_value_detail` per command/parameter with the same union semantics already used for global defaults: warn only if every command that has the parameter rejects the value; do not warn when at least one accepts (preserve the documented no-false-positive union rule). Add regression tests: `defaults.ports: notaport` + scan target -> validate 1 / scan exit 2; valid defaults (`common`, `all`) -> validate 0 and the command is not a usage error. Consider other deferred keys (cidr/diff, enumerators, endpoints) only after ports is green and fully covered. Preserve 100% branch coverage by covering new branches; rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme/oracles) on the affected interpreter(s). Do not flag empty `radix.cidrs_option` unconditionally, do not change the permissive `--set` contract, and do not reopen intentional residuals.