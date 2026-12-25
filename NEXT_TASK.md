# Next task — none pending (repo green; optional config gate hardening)

## What was actually verified (first-hand, this session)
- Added `tests/test_formatters_hostile_sweep.py` (test-only, 613 cases) guarding every Markdown/CSV/JSON formatter in the 12 protocol modules that historically crashed against hostile per-field report shapes.
- Temporary broad probe: all 57 modules / 166 formatters / 3154 hostile payloads -> 0 exceptions; the suspected remaining non-`findings` gap did not exist (those fields already have guards). No source fix was warranted.
- `python -m pytest tests/test_formatters_hostile_sweep.py -q` -> 613 passed; combined hostile-sweep run -> 775 passed.
- Full suite: `python -m pytest -q` -> 75182 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 432 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed; `ruff format --check` on the new file clean.
- `python check_readme.py` -> 54 commands, 0 drift, exit 0.
- Negative check: an injected formatter TypeError makes the new test fail.
- Branch coverage (pre-change tree; test-only addition cannot alter `ethscan/`): 100% (17270 stmts / 6620 branches, 0 missing).

## What changed
- Added `tests/test_formatters_hostile_sweep.py` only. No production source changes.

## What remains unresolved
- No defect. Repository fully green.

## Next task (for the next agent)
- **None pending — no demonstrated defect.** Optional precise task: add `branch = true` to `[tool.coverage.run]` in `pyproject.toml` so the configured `fail_under = 100` gate enforces branch coverage too, then verify `coverage run -m pytest && coverage report` -> 100% / 0 missing branches and rerun the full gate. Constraints: do not modify `.github/workflows/**`; do not touch the intentional `oracle`/`postgresql` empty-target in-band contract or `ethscan/cli.py:4318`; do not commit manually (controller commits).