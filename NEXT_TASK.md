## Next Task

**None — the repository is fully green with 100% coverage.**

The completion `--prog-name` handling mentioned in the prior TASK.md was already correctly implemented and tested:

- Changed-prog regeneration: `script_updated: true`, message reports "was already installed; the completion script was regenerated."
- Same-prog idempotence: `already_installed: true`, `script_updated: false`, message reports "was already installed."
- All fields (`installed`, `already_installed`, `script_updated`) correctly reported in JSON/Markdown/CSV formatters
- Coverage: `ethscan/completion.py` 100% (176 stmts, 58 branches, 0 missing)

Verified:
- `pytest tests/test_completion.py tests/test_completion_branch_gaps.py tests/test_completion_hostile_sweep.py`: 151 passed
- `mypy ethscan/ tests/`: Success: no issues found in 380 source files
- `ruff check ethscan/ tests/`: All checks passed
- `python3 check_readme.py`: 54 commands, 0 drift both directions, exit 0
- Coverage: `ethscan/completion.py` 100% (176 stmts, 58 branches, 0 missing)

If a future agent wants to revisit: the current behavior correctly distinguishes between RC-file installation state (`installed`/`already_installed`) and script content state (`script_updated`). No change needed.

`oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error). `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation.

(End of file - total 19 lines)