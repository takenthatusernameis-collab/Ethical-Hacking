## Next Task

**None — the repository is fully green.**

Investigated this session: the completion `--prog-name` task listed at the tail of TASK.md was independently re-verified and found already correctly implemented and tested:

- Same-prog rerun: `installed: False, already_installed: True, script_updated: False`, byte-identical script (`test_completion_install_same_prog_rerun_updates_nothing`).
- Changed-prog: `installed: False, already_installed: True, script_updated: True`, script regenerated, message "was already installed; the completion script was regenerated" (`test_completion_install_changed_prog_name_reports_script_regenerated`).

All 151 completion tests pass; mypy/ruff clean on completion files; empirical repro confirms exact behavior (sha `423440c0` → `645c3248` on prog change). No source or test changes needed — the TASK.md tail "next task" is stale.

Verified:
- `pytest tests/test_completion.py tests/test_completion_branch_gaps.py tests/test_completion_hostile_sweep.py`: 151 passed
- `mypy ethscan/completion.py tests/test_completion*.py`: Success (4 files)
- `ruff check ethscan/completion.py tests/test_completion*.py`: All checks passed
- Full gate: 71515 passed, 147 skipped, 0 failed; mypy clean (380 files); ruff clean; check_readme 54/54; coverage TOTAL 100%

If a future agent wants to revisit: the current behavior correctly distinguishes RC-file installation state (`installed`/`already_installed`) from script content state (`script_updated`). No change needed.

`oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error). `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation.

---

(End of file)