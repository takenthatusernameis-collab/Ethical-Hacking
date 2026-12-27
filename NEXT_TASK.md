# Next task — incremental `disallow_untyped_defs` migration for `tests/` (one file at a time)

## State
- HEAD `29d9e23` == origin/main; working tree has 21 uncommitted test annotation changes plus this NEXT_TASK.md update (NOT committed — controller commits), clearing every `tests/` file that had ≤3 `disallow_untyped_defs` errors (48 errors total).
- Verified: `mypy --disallow-untyped-defs tests/` → 4251 errors in 107 files (down from 4299/128); `mypy ethscan/ tests/` clean (435 files); ruff clean; `check_readme.py` 54 commands, 0 drift; focused pytest green; full `pytest -q` → 75321 passed, 147 skipped, 0 failed (~9m18s).

## Task
- Continue the incremental `disallow_untyped_defs` migration for `tests/` one file at a time. Next-smallest are seven files with 4 errors each: `tests/test_cli_fuzz.py`, `tests/test_cli_offline_input_sweep.py`, `tests/test_dnssec_branch_gaps.py`, `tests/test_max_workers_nonpositive.py`, `tests/test_memcached_hostile_sweep.py`, `tests/test_s3_branch_gaps.py`, `tests/test_whois_parse_property.py` (28 errors; mostly missing annotations on parametrized helper/test params). Then seven files with 5 errors: `tests/conftest.py`, `tests/test_cache_content_sweep.py`, `tests/test_config_value_sweep.py`, `tests/test_main.py`, `tests/test_redis_hostile_sweep.py`, `tests/test_report_ports_passwords_property.py`, `tests/test_whois_hostile_sweep.py`.
- Reproduce each target first: `python -m mypy --disallow-untyped-defs tests/<file>`. Fix minimally (annotations only), then re-run focused + full gate (pytest/mypy/ruff/check_readme).

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Never enable `disallow_untyped_defs` globally in one step.
- Pitfall seen this session: annotating a shared oracle helper with `str` when callers pass `IPv4Address`/`IPv6Address` reintroduces `arg-type` errors — annotate the actual call types.

## Approaches already tried / ruled out
- Verification-only repetition on a green repo avoided beyond the confirmation run; re-probing closed paths unchanged rejected.