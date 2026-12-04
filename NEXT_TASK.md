# Next task

## This session (Fri Dec 04 2026 — version CSV trailing-newline consistency fix)

### What changed
- `ethscan/version.py` (`format_version_report_csv`): returns
  `...getvalue().rstrip("\r\n")` so it matches the other 71 CSV formatters
  (was the only one of 72 not stripping the trailing newline). CLI output is
  unchanged (the `version` command already does `click.echo(output.rstrip())`).
- `tests/test_version.py`: +1 test pinning the no-trailing-newline contract.

### Verified first-hand
- Repro: `version.py:129` was the sole non-`rstrip` `getvalue()` among 72 CSV
  formatters; formatter ended with `\r\n`.
- `pytest tests/test_version.py tests/test_csv_rectangularity_property.py -q`
  → 26 passed.
- `ruff` → All checks passed. `mypy` → Success.
- `coverage run --branch --source=ethscan -m pytest -q` → 62562 passed, 147
  skipped, 0 failed (baseline 62561; +1).
- `coverage report` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).

### Precise next task
- **None pending.** Repository fully green with 100% coverage; CSV trailing-newline
  audit complete (version was the only outlier). Do not fabricate work or repeat
  verification-only sessions. If future work is needed, reproduce a concrete gap
  first (focused failing check, fresh-install failure, or behavioral-vs-documented
  contract evidence), apply the smallest safe fix, rerun focused then the full gate.
  `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable
  guard remain intentionally out of scope. Do not modify `.github/workflows/**`.

(End of file)