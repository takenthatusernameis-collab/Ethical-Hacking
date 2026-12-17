# Next task

## Status: sdist/clean-venv end-to-end verification green (no code change)

This session: no prior agent assignment existed. Baseline re-verified green: `pytest -q` 71632 passed, 147 skipped, 0 failed; `mypy ethscan/ tests/` clean (383 files); `ruff check` clean; `check_readme.py` 54/54. Executed the bounded verification from the prior handoff: built `ethscan-0.1.0.tar.gz` sdist from a clean `/tmp` copy, installed into a clean venv, and ran the shipped `ethscan` CLI.

Verified first-hand on the shipped artifact:
- `ethscan completion bash --install --prog-name=-foo` -> exit 2, leading-hyphen error, no `.ethscan_complete.bash`/`.bashrc` written (fake HOME).
- `ethscan completion bash --install --prog-name=--bar` -> exit 2, no files.
- `ethscan completion bash --install --prog-name=my-tool` -> exit 0; generated script sources cleanly in bash (rc=0).

The completion `--prog-name` leading-hyphen fix survives packaging/installation; no code change needed. Files changed: none. Working tree clean.

## Next task
- None pending. Repository fully green (71632 passed / 147 skipped / 0 failed; 100% statement + branch coverage; mypy clean; ruff clean; README in sync). Do not fabricate work. If future work is needed, pick a single bounded, verifiable improvement, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not modify `.github/workflows/**`; do not commit manually (controller commits). Preserve the out-of-scope `oracle`/`postgresql` empty-target contract and the `ethscan/cli.py:4318` unreachable guard.
