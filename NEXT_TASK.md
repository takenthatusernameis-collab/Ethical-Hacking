# Next task

## This session (Fri Dec 04 2026 — version JSON trailing-newline consistency fix)

### What changed
- `ethscan/version.py` (`format_version_report_json`): dropped the `+ "\n"` so
  it returns bare `json.dumps(...)`, matching all 55 sibling JSON formatters
  (version was the lone 1-of-56 outlier). CLI stdout is unchanged
  (`click.echo(output.rstrip())`); only `--out` JSON now has no trailing
  newline, like every other command.
- `tests/test_version.py`: fixed the JSON `endswith` assertion and added
  `test_format_version_report_json_has_no_trailing_newline`.

### Verified first-hand
- Repro: `version.py:103` was the sole `json.dumps(...) + "\n"` of 56 JSON
  formatters; empirical sweep after fix → 0 formatters end with newline.
- `pytest tests/test_version.py -q` → 24 passed. `ruff` → clean. `mypy` →
  Success. `check_readme.py` → 0 drift.
- `coverage run --branch --source=ethscan -m pytest -q` → 62563 passed, 147
  skipped, 0 failed (baseline 62561 → +2 from prior session, +1 net this
  session). `coverage report` → TOTAL 100% (16318 stmts, 6190 branches, 0
  missing).

### Do NOT repeat: Markdown trailing-newline "fix"
- `format_version_report_markdown` is **not** an outlier. Measured: 35 of 45
  Markdown formatters end with `\n` (majority); version was in that majority.
  A `+ "\n"` removal was applied and reverted. There is no single Markdown
  trailing-newline contract — do not blanket-normalize Markdown formatters.

### Precise next task
- **None critical pending.** Repo green, 100% coverage. Do not fabricate work or
  repeat verification-only sessions. If future work is needed, reproduce a
  concrete gap first (focused failing check, fresh-install failure, or
  behavioral-vs-documented-contract evidence with an actual measurement), apply
  the smallest safe fix, rerun focused then the full gate.
  `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py`
  unreachable guard remain intentionally out of scope. Do not modify
  `.github/workflows/**`.

(End of file)