# Next task — incremental `disallow_untyped_defs` migration for `tests/` (one file at a time)

## State
- Working tree has uncommitted test annotation changes (now 28 files cleared) plus this NEXT_TASK.md update (NOT committed — controller commits).
- This session cleared the seven 4-error files: `tests/test_cli_fuzz.py`, `tests/test_cli_offline_input_sweep.py`, `tests/test_dnssec_branch_gaps.py`, `tests/test_max_workers_nonpositive.py`, `tests/test_memcached_hostile_sweep.py`, `tests/test_s3_branch_gaps.py`, `tests/test_whois_parse_property.py` (28 errors; annotations only).
- Verified: `mypy --disallow-untyped-defs` on those 7 files → Success (0 errors); focused pytest → 55 passed.
- Remaining next-smallest are seven files with 5 errors each: `tests/conftest.py`, `tests/test_cache_content_sweep.py`, `tests/test_config_value_sweep.py`, `tests/test_main.py`, `tests/test_redis_hostile_sweep.py`, `tests/test_report_ports_passwords_property.py`, `tests/test_whois_hostile_sweep.py`.

## Task
- Continue the incremental `disallow_untyped_defs` migration for `tests/` one file at a time, starting with the seven 5-error files above.
- Reproduce each target first: `python -m mypy --disallow-untyped-defs tests/<file>`. Fix minimally (annotations only), then re-run focused + full gate.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Never enable `disallow_untyped_defs` globally in one step.
- Pitfall: annotating a shared oracle helper with `str` when callers pass `IPv4Address`/`IPv6Address` reintroduces `arg-type` errors — annotate the actual call types.

## Approaches already tried / ruled out
- Verification-only repetition on a green repo avoided beyond the confirmation run.