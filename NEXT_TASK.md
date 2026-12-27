# Next task — incremental `disallow_untyped_defs` migration for `tests/` (one file at a time)

## State
- HEAD `43a54bc` == origin/main; working tree has 14 uncommitted test annotation changes (NOT committed — controller commits): the 14 one-error files listed in HANDOFF_NEXT.md are now `disallow_untyped_defs`-clean (`tests/test_trace.py` done in prior session).
- Verified: `pytest -q` → 75321 passed, 147 skipped, 0 failed; mypy clean (435 source files: `check_untyped_defs`, `strict_equality`, `disallow_untyped_defs` override for `ethscan.*`); ruff clean; check_readme 54 commands, 0 drift.

## Task
- Continue the incremental `disallow_untyped_defs` migration for `tests/` one file at a time. The smallest remaining files carry 23 errors each: `tests/test_redis.py` and `tests/test_ntp.py` (then several at 24: `test_report.py`, `test_mysql.py`, `test_headers.py`, `test_cert.py`). Reproduce each target first: `python -m mypy --disallow-untyped-defs tests/<file>`. Fix minimally (annotations only), then re-run focused + full gate (pytest/mypy/ruff/check_readme).
- If no concrete bounded issue is wanted: none pending.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Never enable `disallow_untyped_defs` globally in one step.

## Approaches already tried / ruled out
- Verification-only repetition on a green repo avoided beyond the single confirmation run; re-probing closed paths unchanged rejected.
