# Handoff — formatter hostile-shape regression guard added and verified

- Branch `main`; the only working-tree change at handoff is the new untracked test file (controller commits).
- New: `tests/test_formatters_hostile_sweep.py` — permanent AST-driven sweep of every Markdown/CSV/JSON formatter in the 12 protocol modules that historically crashed (ftp, ntp, oracle, smtp, snmp, memcached, mongodb, mssql, mysql, postgresql, redis, smb). It extracts each formatter's literal report keys and feeds the same hostile value (None/0/1/bools/floats/inf/nan/str/list/nested list/dict) to every key at once, asserting a string return. 613 cases (612 hostile + 1 discovery sanity).
- Temporary broad probe (not committed, /tmp/probe_formatters.py): all 57 modules, 166 formatters, 3154 hostile payloads -> **0 exceptions** (not even KeyError/AttributeError). This disproved the assumption that non-`findings` list fields in ftp/ntp/oracle/smtp/snmp/etc. were still unguarded; those fields already have `_normalize_findings` / `_as_dict` / peer/communities guards. No source fix was needed.

## What changed
- Added `tests/test_formatters_hostile_sweep.py` (test-only; 613 cases). No `ethscan/` source changes.

## What was actually verified (first-hand, this session)
- `python -m pytest tests/test_formatters_hostile_sweep.py -q` -> **613 passed**.
- `python -m pytest tests/test_findings_csv_hostile_sweep.py tests/test_smb_hostile_sweep.py tests/test_formatters_hostile_sweep.py -q` -> **775 passed**.
- Full suite: `python -m pytest -q` -> **75182 passed, 147 skipped, 0 failed** (includes the +613; pre-change count was 74569).
- `python -m mypy ethscan/ tests/` -> **Success: no issues found in 432 source files** (includes the new test).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> **All checks passed**; `ruff format --check` on the new file clean.
- `python check_readme.py` -> **54 commands, no drift, exit 0**.
- Negative check: injecting a `TypeError` into one formatter makes the new test fail (verified).
- Branch coverage (measured on the pre-change tree; the test-only addition cannot alter `ethscan/`): `pytest --cov=ethscan --cov-branch` -> **74569 passed, 147 skipped, 0 failed**; TOTAL 17270 stmts / 6620 branches, 0 missing, **100%**.
- `git diff --check` clean; only the new test file is untracked.

## What remains unresolved
- No defect. Repository is fully green.

## Approaches that have already failed / ruled out
- The session-117/118 hypothesis that non-`findings` list fields in ftp/ntp/oracle/smtp/snmp and the six DB/Redis modules were still unguarded was wrong: a broad probe produced 0 crashes. Do not re-open that class without a fresh reproducer.
- Probe harness false starts (wrong repo root; JSON formatters with no literal keys) were fixed by using the module-wide key union; these were harness bugs, not product defects.

## Next task (for the next agent)
- **None pending — no demonstrated defect.** If further work is desired, one precise optional task: add `branch = true` to `[tool.coverage.run]` in `pyproject.toml` so the configured `fail_under = 100` gate also enforces branch coverage, then verify `coverage run -m pytest && coverage report` -> 100% with 0 missing branches, and rerun the full gate. Constraints: do not modify `.github/workflows/**`; do not touch the intentional `oracle`/`postgresql` empty-target in-band contract or `ethscan/cli.py:4318`; do not commit manually (controller commits).