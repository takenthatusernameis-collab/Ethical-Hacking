## Next Task

**Resolve the DEFAULT_MAP-`fmt` consistency question deliberately.**

Background (audit complete this session, no defects): the reproduction-first audit of `ethscan/cli.py` early-exit paths found no silently-ignored option with a side effect. `config --init` and `completion --install/--uninstall` are closed; `audit`/`hash`/`jwt` no-input exits are intentional no-ops with `--out` already rejected (exit 2, no file); 23 no-input tests pass. Working tree clean, repo fully green.

The one remaining documented candidate: config-file-sourced `fmt` (click DEFAULT_MAP). `config`'s `fmt_explicit` (`ethscan/cli.py:4192-4194`) excludes `DEFAULT_MAP` and is used only for the `--init` mutual-exclusion guard (`--init` writes a sample config, no report to format). `completion`'s `fmt_explicit` (`ethscan/cli.py:4504-4509`) includes `DEFAULT_MAP` and is used to select the install-report format (`chosen_format` at `ethscan/cli.py:4533`). These serve different purposes, so the difference appears deliberate — but it must be decided, not assumed.

Task:
1. Reproduce: with a cwd `ethscan.yaml` containing `fmt: csv`, confirm `config --init PATH` exits 0 and writes the sample (fmt ignored — expected since no report), and confirm `completion --install` behavior with a config-file `fmt`.
2. Decide: either (a) make `config` and `completion` treat DEFAULT_MAP-sourced `fmt` consistently, following the `config --init` precedent (`click.UsageError`, exit 2, no side effects, test asserting no file written), or (b) document the difference as intended (no code change).
3. Add a test for the chosen behavior.
4. Re-run the full gate: `pytest` (+coverage TOTAL 100%), `mypy ethscan/ tests/`, `ruff check ethscan/ tests/`, `python3 check_readme.py`.

Constraints: do not speculate or weaken safety controls; `oracle`/`postgresql` empty-target handling (exit 0, in-band error) remains intentionally out of scope.
