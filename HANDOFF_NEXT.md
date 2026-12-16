# Handoff

## This session: `config --init` + `--config` mutual exclusion — `--init` family closed

Prior handoff's candidate ("`config --init PATH --validate` silently ignores `--validate`") was **already fixed at HEAD** (`354ca73`: `--init`+`--validate` and `--init`+`--format`/`--output-format` guards at `ethscan/cli.py:4161-4180`, tests in `tests/test_config.py:1104-1137`) — the prior HANDOFF_NEXT/NEXT_TASK were stale and did not record it. Verified first-hand this session: `--init --validate` and `--init --format json` both exit 2 and write no file. Enumerating the `config` options exposed the one remaining member of the family: `--config` was still silently ignored on the `--init` path.

### What changed
- `ethscan/cli.py` (`config` command):
  - Moved the parent-`--config` inheritance block (previously after the `--init` early-return, so unreachable for `--init`) to before the `--init` guards, so an inherited parent `--config` and an explicit subcommand `--config` resolve into the same `config_path` value. The now-duplicate later block was removed; non-`--init` behavior unchanged.
  - Added guard following the existing `--init`+`--out`/`--set`/`--validate` precedent: `if init_path and config_path: raise click.UsageError("--init and --config cannot be used together: --init writes a sample config file to the --init path and does not use a loaded config.")` (exit 2, no file written).
- `tests/test_config.py`: added `test_config_cli_init_and_config_mutually_exclusive` (subcommand `--config`) and `test_config_cli_init_and_parent_config_mutually_exclusive` (`ethscan --config X config --init Y`), each asserting exit 2, the message, and that the init file was not created.
- The `config --init` family is now closed: every other `config` option (`--config` incl. parent, `--set`, `--validate`, `--format`/`--output-format`, `--out`) is mutually exclusive with `--init`.

### Verified (first-hand this session)
- Pre-fix repro: `config --config /tmp/existing.yaml --init PATH` and `--config /tmp/existing.yaml config --init PATH` both exited 0 and wrote the sample, silently ignoring `--config`. Post-fix: both exit 2 with the usage error, no file written; `--init` alone still exits 0; plain `config` with parent `--config` still loads it.
- Focused: `tests/test_config.py` → 127 passed (was 125); `tests/test_config.py tests/test_cli.py -k config` → 212 passed.
- Full suite under coverage: `coverage erase && coverage run --branch --source=ethscan -m pytest -q` → **71509 passed, 147 skipped, 0 failed** (71504 prior baseline + 3 from HEAD `354ca73` + 2 this session); coverage **TOTAL 100%** (16752 stmts, 6354 branches, 0 missing/partial).
- `ruff check ethscan/ tests/` → all checks passed. `mypy ethscan/ tests/` → Success, 380 source files.
- `check_readme.py` → 54 commands, 0 drift. `oracle_verify_config.py` → ALL VERIFICATIONS PASSED (7355 checks).
- Diff scope: only `ethscan/cli.py` and `tests/test_config.py` (+ these two handoff files). Nothing committed (controller commits).

### Unresolved — PRE-EXISTING, deliberately not this task
- `oracle`/`postgresql` empty-target handling remains intentionally out of scope (exit 0, in-band error) per their documented contract.
- Config-file-sourced `fmt` (`commands.config.fmt` via click DEFAULT_MAP) is still silently ignored by `--init` (probe: cwd `ethscan.yaml` with `fmt: csv` → `--init` exits 0). This appears deliberate: the HEAD guard scopes `--format` explicitness to COMMANDLINE/ENVIRONMENT, treating config-file values as defaults (like `defaults.timeout`, also ignored by `--init`). Do not "fix" without first deciding that DEFAULT_MAP-sourced options should count as explicit here — note `completion`'s `fmt_explicit` *does* include DEFAULT_MAP, so the two commands are inconsistent; that inconsistency is the thing to resolve, with a test either way.

### Approaches already tried / ruled out
- Guarding only the subcommand `--config` (truthiness): rejected — the parent-inherited `--config` reproduced the identical silent-ignore, so inheritance was moved above the guards and one guard covers both spellings.
- Treating `--config` + `--init` as "write sample to the `--config` path": rejected — `--init` already names its target path; overloading `--config` would contradict every other `--init` mutual-exclusion precedent.

### Next task (one precise, bounded task)
**Reproduction-first audit for other silently-ignored options on early-exit paths.** `config --init` and `completion --install/--uninstall` are now closed (completion honors `--out`/format on both install and uninstall paths — verified by reading `ethscan/cli.py:4499-4566`). Grep `ethscan/cli.py` for command handlers that `return` before the report/`_write_output` section, enumerate their options via `--help`, and for each option that the early-exit path does not consume, reproduce with a real CLI invocation (exit code + file/state side effects) before claiming a defect. Fix only reproduced silent-ignores, one command at a time, following the `config --init` mutual-exclusion precedent (UsageError, exit 2, no side effects, test asserting no file/state written), then re-run the full gate (pytest + coverage TOTAL 100%, mypy, ruff, check_readme). The DEFAULT_MAP-`fmt` question above is a known candidate input to this audit, not a pre-decided fix.
