# Next Task

## Current State
Repository green with one reproduced-and-fixed gap this session:
- `coverage run --branch --source=ethscan -m pytest -q` -> 70360 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions
- `git diff --check` clean; working tree has only the three intended files (not committed; controller commits)

## Completed this session
- Picked the single bounded improvement queued by the prior handoff and reproduced it first: `ethscan completion --install` leaked a raw traceback (exit 1) when an install path was unusable (RC file or completion script path is a directory), because the CLI handler converted only `ValueError` from `install_completion`. Reproduced with a fake HOME whose `.bashrc` (and separately `.ethscan_complete.bash`) was a directory: `IsADirectoryError` traceback from `ethscan/completion.py`.
- Fixed at the CLI layer, mirroring the existing unusable `--out`/`--init`/`--set` path contract: `ethscan/cli.py` completion install handler now catches `(ValueError, OSError)` and raises `click.UsageError` (exit 2, no traceback). `install_completion` library API still raises `OSError`; its docstring now documents that. Added 2 regression tests in `tests/test_completion.py` (RC-is-directory, script-path-is-directory; both assert exit 2, no traceback exception, path named in output). Real-CLI re-probe after the fix: both cases print a clean usage error and exit 2.
- Also probed real localhost HTTP paths (headers/web/urlcheck/scan/service/ping/ssl/tls/recon/vuln/osdetect/trace/resolve/ssh/ftp/smtp/fuzz against `python3 -m http.server` on 127.0.0.1, in json/csv/markdown): all JSON parsed, no tracebacks; no further gap reproduced there. Probe server and artifacts removed.

## Next task
- Post-commit confirmation gate (no code change expected): once the controller commits this session's three files (`ethscan/cli.py`, `ethscan/completion.py`, `tests/test_completion.py`), re-run the in-repo full gate on the committed tree (existing venv `/tmp/ethscan-confirm-venv` has `pip install -e ".[dev,dns]"`, or a fresh one), i.e. `coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py`, `python3 check_readme.py`, `git diff --check`, and confirm the recorded baseline still holds exactly: 70360 passed, 147 skipped, TOTAL 100% coverage (16527 stmts, 6274 branches), mypy clean in 377 files, ruff clean, 54 README commands with 0 drift. If any count differs, classify first (genuine regression vs environment artifact) before editing anything. Delete the transient `.coverage` afterwards. Do not re-run the wheel/sdist-runtime/editable/extras/full-sdist packaging probes unchanged, do not modify `.github/workflows/**`, and do not commit manually (controller commits). `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. If the confirmation passes clean, no further task is queued: pick a single bounded, high-value improvement, reproduce it first, and do not speculate or weaken safety controls.
