# Next task

## This session (Sun Dec 06 2026 — added per-formatter top-level field hostile sweep; all gates re-verified)

### What changed
- Added `tests/test_all_formatters_toplevel_field_sweep.py` (new test only; no `ethscan/` source changes). Derives each single-arg report formatter's top-level field names via AST and injects hostile values (7,200 cases / 163 formatters), guarding the class of bug that once crashed `format_install_report_markdown` on a hostile `message`.

### Verified first-hand (evidence, this session)
- `python -m pytest tests/test_all_formatters_toplevel_field_sweep.py -q` → 7201 passed.
- Non-vacuity mutation (reverted): session-8 raw-`message` bug → 8 failures; source restored clean.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python -m mypy ethscan/ tests/` → Success: 365 source files.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0.
- `python -m coverage run --branch --source=ethscan -m pytest -q` → 69773 passed, 147 skipped, 0 failed; TOTAL 100% (16318 stmts, 6190 branches, 0 missing).

### Precise next task
- **None pending.** Repo green, 100% coverage. Do NOT re-run verification as progress; do NOT re-explore cleared leads (broad formatter crash fuzz, mixed-key dicts, config hostile-YAML, smb CSV SMB2 omission).
- Only act on a CONCRETE, reproduced gap (focused failing check, fresh-install failure, or behavioral evidence vs README/docstring) with a minimal deterministic repro; then smallest safe fix, rerun focused check then fast gates (ruff/mypy/check_readme) and full gate (pytest/coverage). Preserve safety. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate work or make control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

(End of file - total 22 lines)