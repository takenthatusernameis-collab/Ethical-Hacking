# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `8a05d4d` on `main`; controller handles commits. `tests/test_service.py`, `tests/test_subtake.py`, `tests/test_web.py`, `tests/test_resolve.py` modified (uncommitted) and left for the controller along with these handoff docs.
- test_resolve.py: 108 `no-untyped-def` errors -> 0 via annotate_tests.py; ruff clean; pytest 87 passed.

## One precise next task
- Continue to test_config.py (110 errors): reproduce with `python -m mypy --disallow-untyped-defs tests/test_config.py`, fix annotations only, then ruff + pytest.
- Then test_smtp.py (136). Do not enable globally.
