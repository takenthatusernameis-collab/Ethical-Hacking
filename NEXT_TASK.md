# Next task

## Status (Thu Dec 10 2026 — scanner Markdown nested-protocol crash fix)
- Fixed a reproduced crash: `format_scan_report_markdown` raised `AttributeError` on a port-detail entry with a non-string `protocol` (`ethscan/scanner.py:425`). One-line fix mirroring the top-level guard at scanner.py:402 (`str(...)`), plus 31 new hostile detail-entry tests in `tests/test_scanner_formatter_hostile_sweep.py`. Details and evidence: HANDOFF_NEXT.md / TASK.md (latest session).

### Verified first-hand this session
- Mutation: fix stashed → new tests 7 failed with the original `AttributeError`; restored → 31 passed.
- Scanner test files → 327 passed, 1 skipped; all-formatters sweeps + CLI scan/formatter subset → 42613 passed.
- `mypy ethscan/ tests/` clean (373 files); `ruff` clean; `check_readme.py` 0 drift; `git diff --check` clean; scanner branch coverage 100% on focused run.

### Unresolved / out of scope
- Full `python -m pytest -q` not retried unchanged (documented ~65% environmental stall on network-timeout tests in prior sessions).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

### Precise next task
- None pending. If future work is needed, reproduce a concrete gap first. Evidence-based lead: probe nested list-entry subfields (the scanner detail `protocol`/`banner` class) in other modules' formatters one at a time; only fix on a reproduced crash, minimally. Do not fabricate work or repeat verification-only sessions as progress.
