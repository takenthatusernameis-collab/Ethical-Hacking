# Next Task

## Current State
Post-commit confirmation gate passed clean at the exact recorded baseline (no code changes this session):
- `coverage run --branch --source=ethscan -m pytest -q` -> 70360 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions
- `git diff --check` clean; working tree has only `HANDOFF_NEXT.md` and `NEXT_TASK.md` (not committed; controller commits); transient `.coverage` deleted

## Completed this session
- Executed the queued post-commit confirmation gate on the committed tree (prior fix present at `ethscan/cli.py:4323`, `completion --install` catches `(ValueError, OSError)`): all counts match baseline exactly, so no regression to classify.
- Probed for one further bounded improvement in the same class and found none: remaining `except ValueError`-only handlers in `ethscan/cli.py` (849, 874, 906, 2170, 4097, 4352) wrap pure validation with no `OSError` source; `--config` as directory/unreadable is a clean exit 2; `--out` with parent-is-a-file is a clean exit 2; non-UTF-8 credential files refuse (exit 2) while non-credential wordlists are lenient by documented, test-pinned design (`ethscan/fileio.py:24-38`, `tests/test_cli.py:26988`) — left unchanged deliberately. No source or test files modified; `/tmp` probe artifacts removed.

## Next task
- No code change is queued. Pick a single bounded, high-value improvement, reproduce the gap first (failing check/test or behavioural evidence vs documented contract), apply the smallest safe fix, then re-run focused checks and the full gate (`coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py`, `python3 check_readme.py`, `git diff --check`; baseline to hold or grow: 70360 passed / 147 skipped, TOTAL 100% 16527/6274, mypy 377 files, 54 README commands). Delete transient `.coverage` afterwards. Do not repeat unchanged: packaging probes (wheel/sdist-runtime/editable/extras/full-sdist), localhost HTTP sweep, cli `ValueError`-handler audit, `--config` dir/unreadable probe, non-UTF-8 wordlist probe, `--out` parent-is-file probe. Do not modify `.github/workflows/**`, do not commit manually (controller commits), and leave `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard out of scope unless a task explicitly asks. Do not speculate or weaken safety controls.
