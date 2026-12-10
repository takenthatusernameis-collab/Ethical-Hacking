# Next task

## Status (Thu Dec 10 2026 — baseline re-verified; no pending task)
- Independently re-verified the baseline first-hand: mypy 373 files clean (`python -m mypy ethscan/ tests/` -> Success), ruff clean (`python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed), check_readme 0 drift (54/54 commands, exit 0), focused offline pytest subset -> 1520 passed, 1 skipped, 0 failed. Full `python -m pytest -q` stalls environmentally at ~65% on network-timeout tests (not a code defect; do not retry unchanged).
- No demonstrated gap, no reproducible defect, no failing check. Repository fully green per all gates that can run in this environment.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Precise next task
- None pending. Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.
