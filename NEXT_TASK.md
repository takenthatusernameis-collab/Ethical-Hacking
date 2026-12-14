# Next Task

## Current State
No code change this session; working tree clean at HEAD 165cad1 (the shell-completion `--prog-name` injection fix commit). Full gate re-verified as current-session evidence:
- `coverage run --branch --source=ethscan -m pytest -q` -> 70401 passed, 147 skipped, 0 failed (matches 165cad1 baseline)
- TOTAL 100% coverage (16533 stmts, 6276 branches, 0 missing); `.coverage` deleted
- `python -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions
- `git diff --check` clean; no code/test files changed; only HANDOFF_NEXT.md and NEXT_TASK.md updated (not committed; controller commits)

## Completed this session
- Inspected the repo for a bounded, high-value gap; none reproduced.
- Ruled out (no gap found, no fix made): `config --set`/`--init`/`--validate` hostile file cases (unreadable file, missing path, malformed YAML, `--init` over a directory — all clean exit 2 / exit 1 usage behavior, no traceback); README default-parity probe (`/tmp/default_parity_check.py`, deleted) — 31 documented default claims, all differences are normalization artifacts only (`None` = protocol-derived default, quoted strings, text suffixes; intentional, not mismatches); re-read `ethscan/completion.py` post-fix — `_validate_prog_name` covers both entry points (`generate_completion_script`, `install_completion`), no residual injection surface. Probe artifacts under `/tmp` deleted.

## Next task
- No code change is queued. Pick a single bounded, high-value improvement, reproduce the gap first (failing check/test or behavioural evidence vs documented contract), apply the smallest safe fix, then re-run focused checks and the full gate (`coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py`, `python3 check_readme.py`, `git diff --check`; baseline to hold or grow: 70401 passed / 147 skipped, TOTAL 100% 16533/6276, mypy 377 files, 54 README commands). Delete transient `.coverage` afterwards. Do not repeat unchanged: packaging probes (wheel/sdist-runtime/editable/extras/full-sdist), localhost HTTP sweep, cli `ValueError`-handler audit, `--config` dir/unreadable probe, non-UTF-8 wordlist probe (lenient by documented design), `--out` parent-is-file probe, `--prog-name` validation (fixed this session — resolve by evidence, not speculation, e.g. do not ban `/`/unicode names without a reproduced failure), surrogate-argv sweep, all-oracles run, README option-presence audit, hostile-config-value sweep, `COLUMNS`/ascii-stdout/`$SHELL`/`XDG_CONFIG_HOME` probes, `config` hostile file writes, README default-parity naive comparison. Do not modify `.github/workflows/**`, do not commit manually (controller commits), and leave `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard out of scope unless a task explicitly asks. Do not speculate or weaken safety controls.
