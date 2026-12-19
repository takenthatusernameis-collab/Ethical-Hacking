# Next task

## Status: session complete; repository green

Independently re-confirmed baseline green at start: `python -m pytest -q` → **71965 passed, 147 skipped, 0 failed** (303.73s); `python -m coverage run --branch --source=ethscan -m pytest -q` → same, then `coverage report --fail-under=100` → **TOTAL 100% (16770 stmts, 6368 branches, 0 missing)**; `python -m mypy ethscan/ tests/` → clean (416 source files); `python -m mypy oracle_verify_*.py` → clean (58 files); `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed; `python3 check_readme.py` → 54 commands, 0 drift, exit 0.

## This session

Added an executable oracle-layer completeness invariant to `tests/test_oracle_verify_scripts.py`:
- `test_every_ethscan_module_has_an_oracle_script`: every `ethscan/` module (excluding `__init__`, `__main__`, and the `main` CLI entry point) has a matching root `oracle_verify_<module>.py` script.
- `test_oracle_scripts_map_to_ethscan_modules`: every `oracle_verify_*.py` script maps to an `ethscan/` module except the documented `netbios_helpers` shared parser oracle.

No `ethscan/` or `tests/` source behavior changes; fully reversible. All 61 tests in `tests/test_oracle_verify_scripts.py` pass (58 oracle scripts + 2 guards + discovery-count guard).

## Verification

- `tests/test_oracle_verify_scripts.py` → 61 passed, exit 0.
- Full gate: `python -m pytest -q` → **71965 passed, 147 skipped, 0 failed**; `coverage report --fail-under=100` → **100%**; mypy clean; ruff clean; `check_readme.py` exit 0.
- Working tree: only `tests/test_oracle_verify_scripts.py` modified. Not committed (controller commits).

## Next task (for the next agent)

None pending. Repository fully green with 100% branch coverage and every `ethscan/` module covered by an independent `oracle_verify_*.py` script (`main` is a 7-line CLI entry point re-export). Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix, rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and 100% branch coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.
