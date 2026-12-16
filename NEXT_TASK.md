## Next Task

**Reproduction-first audit for silently-ignored options on early-exit paths in `ethscan/cli.py`.**

Context (verified this session): the `config --init` family is closed — HEAD `354ca73` already guards `--init`+`--validate`/`--format`/`--output-format` (the prior handoff calling `--validate` "silently ignored" was stale), and this session added the last member, `--init`+`--config` (subcommand and parent-inherited), in `ethscan/cli.py` with tests in `tests/test_config.py`. `completion --install/--uninstall` was also checked: both paths honor `--out` and format options (`ethscan/cli.py:4499-4566`), and `--install`+`--uninstall` together is already a usage error.

Task: grep for handlers that `return` before report/`_write_output` handling, enumerate their options, and reproduce any candidate silent-ignore with a real invocation (check exit code and whether files/state were written) before changing anything. Fix only reproduced defects, one command at a time, following the `config --init` precedent: `click.UsageError` (exit 2), no side effects, a test asserting nothing was written. Known candidate input, **not** pre-decided: config-file-sourced `fmt` (click DEFAULT_MAP) is ignored by `config --init`, and `completion` treats DEFAULT_MAP as explicit while `config` does not — decide consistency deliberately, with a test either way. Re-run the full gate after any fix (71509 passed baseline; coverage TOTAL 100%, mypy/ruff/check_readme clean).

Constraints: do not speculate or weaken safety controls; `oracle`/`postgresql` empty-target in-band handling (exit 0) is intentionally out of scope per its documented contract.
