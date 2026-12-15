## Next Task

None pending. Repository fully green (70647 passed, 147 skipped, 0 failed; mypy/ruff/check_readme clean; 100% branch coverage).

Last change: `completion --install` no longer fails on a non-UTF-8 RC file (`ethscan/completion.py` reads it via `fileio.read_text` and only appends, preserving existing bytes); +3 regression tests in `tests/test_completion.py` / `tests/test_completion_branch_gaps.py`.

Constraints: do not modify `.github/workflows/**`; do not commit manually; `oracle`/`postgresql` empty-target and `ethscan/cli.py` unreachable guard remain intentionally out of scope. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract) — do not fabricate work or repeat verification-only sessions as progress. Ruled out this session: README option/default/help-text/threshold/example drift (all match), missing-oracle modules (covered by `*_property.py` oracles or delegate to `normalize_host`), radix scaling (linear), post-3.10 API usage (none).
