# Handoff

## This session: reproduction-first audit for silently-ignored options on early-exit paths — COMPLETE, no defects

Prior work (already closed, verified earlier):
- `config --init` family: `--init` is mutually exclusive with `--config` (subcommand + parent-inherited), `--out`, `--set`, `--validate`, `--format`/`--output-format` at `ethscan/cli.py:4170-4204`; tests in `tests/test_config.py:1104-1137`. Full gate green: **71509 passed, 147 skipped, 0 failed**; coverage **TOTAL 100%**; mypy/ruff/check_readme clean.
- `completion --install/--uninstall`: both honor `--out`/format; `--install`+`--uninstall` is a usage error (`ethscan/cli.py:4499-4566`).

This session's audit (ethscan/cli.py handlers that `return` before report/`_write_output`):
- Handlers with a body `return`: `audit` (1298), `osdetect` (2850), `hash_cmd` (3775), `config` (4232, --init closed), `jwt` (4395), `completion` (4548/4581).
- `osdetect` (2850): return is AFTER writing output — options consumed, not a silent-ignore.
- `config` (4232): `--init`, already closed.
- `completion`: already verified.
- `audit`/`hash_cmd`/`jwt` no-input early exits (`click.echo("No X provided."); return`): `--out` is rejected as `click.UsageError` (exit 2, **no file written**) — already guarded and tested. All other options (`--format`/`--output-format` and audit/hash-specific options) are ignored because there is no report to format and no file is written — an intentional no-op, covered by existing tests.

### Reproduction (first-hand this session)
- `audit`/`hash`/`jwt` with empty input + `--format json` (no `--out`) → exit 0, plain "No X provided." message, no file.
- `audit`/`hash`/`jwt` with empty input + `--format json --out <file>` → exit 2 usage error, no file written.
- `--help` enumeration confirms option sets for each command.

### Conclusion
No silently-ignored option with a side effect remains. Every early-exit path either consumes its options or is an intentional no-op with `--out` already rejected. **No code changes required; working tree clean.**

### Known candidate (NOT a pre-decided fix, likely by design)
- Config-file-sourced `fmt` (click DEFAULT_MAP): `config`'s `fmt_explicit` excludes DEFAULT_MAP (only used for the `--init` mutual-exclusion guard; `--init` writes a sample, no report), while `completion`'s includes DEFAULT_MAP (used to select the install-report format). These serve different purposes, so the difference appears deliberate. Resolve only if the next agent decides DEFAULT_MAP-sourced `fmt` should count as explicit for `--init`; do so with `click.UsageError` (exit 2, no side effects) + a test, then re-run the full gate.

### Approaches already tried / ruled out
- Guarding only subcommand `--config` (truthiness): rejected — parent-inherited `--config` reproduced the same silent-ignore; inheritance moved above guards.
- Treating `--config`+`--init` as "write sample to `--config` path": rejected — `--init` already names its target.

### Next task (one precise, bounded task)
**Resolve the DEFAULT_MAP-`fmt` consistency question deliberately:** decide whether a config-file-sourced `fmt` should count as explicit for the `config --init` mutual-exclusion guard, make `config` and `completion` consistent (or document the difference as intended), add a test asserting the chosen behavior (no file written on `--init`+`fmt`), and re-run the full gate (`pytest` + coverage TOTAL 100%, `mypy`, `ruff`, `check_readme`). If investigation confirms the two commands' `fmt_explicit` serve different purposes and no behavior change is warranted, record that as a non-issue instead of changing code. `oracle`/`postgresql` empty-target handling remains intentionally out of scope (exit 0, in-band error).
