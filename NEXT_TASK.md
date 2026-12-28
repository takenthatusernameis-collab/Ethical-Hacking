# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `8a05d4d` on `main`; controller handles commits. `tests/test_service.py` + `tests/test_subtake.py` are modified (uncommitted) and left for the controller along with these handoff docs.
- Assigned 5-file batch verified complete: test_dns_run_property.py, test_mongodb_branch_gaps.py, test_osdetect_branch_gaps.py, test_cli_cov_gaps.py, test_urlcheck.py all reproduce as 0 errors under `python -m mypy --disallow-untyped-defs <file>`; no changes needed.
- Extra progress this session: test_service.py (85 -> 0), test_subtake.py (88 -> 0), test_web.py (90 -> 0) fixed, annotations only. Full gate green: pytest 75321 passed / 147 skipped / 0 failed; mypy clean (435 files); ruff clean; check_readme 54/54 no drift.
- Global `mypy --disallow-untyped-defs tests/`: 2128 errors in 24 files remaining (-90 from test_web.py).

## One precise next task
- test_web.py is now complete (90 `no-untyped-def` errors → 0; annotations only; `pytest tests/test_web.py -q` → 106 passed).
- Then continue to the next smallest: fix `tests/test_resolve.py` (108 `no-untyped-def` errors):
  1. Reproduce: `python -m mypy --disallow-untyped-defs tests/test_resolve.py`
  2. Fix only missing annotations (annotations only, no behavior changes; use `Any` for fixtures/mocks; run `/home/runner/work/_temp/kilo-tmp/annotate_tests.py tests/test_resolve.py` then hand-add any var annotations mypy reports).
  3. `python -m ruff check tests/test_resolve.py`
  4. `python -m pytest tests/test_resolve.py -q`
- Continue to test_config.py (110), test_smtp.py (136) after. Do not enable `disallow_untyped_defs` globally in one step.

## Constraints / known limitations
- No source/behavior change; annotations only. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope.
