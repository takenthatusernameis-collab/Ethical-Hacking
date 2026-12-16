## Next Task

**None — the completion prog-name handling is correct and coverage is 100%.**

Resolution (this session): The `completion` command's `--prog-name` handling was already correctly implemented and tested:
- Same-prog idempotence: `already_installed: true`, `script_updated: false` (byte-identical script)
- Changed-prog regeneration: `script_updated: true`, message reports "was already installed; the completion script was regenerated."
- All fields correctly reported in JSON/Markdown/CSV formatters

Coverage gap fixed:
- `ethscan/completion.py` lines 457 and 479 (defensive `isinstance(result, dict)` guards in `format_uninstall_report_markdown` and `format_uninstall_report_csv`) were uncovered
- Added `test_uninstall_formatters_never_raise_on_hostile_top_level` in `tests/test_completion_hostile_sweep.py` covering non-dict inputs
- Coverage now 100% (176 stmts, 58 branches, 0 missing)

Verified:
- `pytest tests/test_completion.py tests/test_completion_branch_gaps.py tests/test_completion_hostile_sweep.py`: 151 passed
- `mypy ethscan/ tests/`: Success: no issues found in 380 source files
- `ruff check ethscan/ tests/`: All checks passed
- `python3 check_readme.py`: 54 commands, 0 drift both directions, exit 0
- Coverage: `ethscan/completion.py` 100% (176 stmts, 58 branches, 0 missing)

If a future agent wants to revisit: the current behavior correctly distinguishes between RC-file installation state (`installed`/`already_installed`) and script content state (`script_updated`). Changing the message to say "reinstalled" instead of "already installed; script regenerated" would require updating the test expectations and is not necessary as the current contract is honest and complete.

`oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error). `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation.

(End of file - total 20 lines)