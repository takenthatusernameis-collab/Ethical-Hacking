## Next Task

**None pending — repository fully green at HEAD `897faf6`.**

This session (Wed Dec 16 2026) verified the final lead in TASK.md's last session — a second `completion bash --install` with a different `--prog-name` allegedly overwriting the script while reporting `already_installed: true` — and found it **already implemented and committed** (the only commit touching `ethscan/completion.py`). Empirical repro (temp HOME): install `ethscan` → `installed: True, already_installed: False`; reinstall `--prog-name myprog` → `installed: False, already_installed: True, script_updated: True`, message "…already installed; the completion script was regenerated.", script sha `645c3248d7a2`. Behavior matches the desired contract; no fix warranted.

### Verification
- `pytest tests/test_completion*.py tests/test_readme_sync.py -q` → 159 passed.
- `mypy ethscan/completion.py` → clean; `ruff check ethscan/completion.py tests/test_completion.py` → clean; `check_readme.py` → 54 commands, 0 drift.
- Prior full gate at this HEAD: `pytest -q` → 70674 passed, 147 skipped, 0 failed; TOTAL 100% branch coverage.

### Constraints honored
- No source/test changes made (nothing to change); working tree clean; nothing committed.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` unreachable guard remain out of scope. Do not modify `.github/workflows/**`.

### Next task
None pending. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not re-probe the completion `--prog-name` behavior unchanged — it is verified green.
