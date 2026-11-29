# Next task

## Precise next task
Close the certificate not-before validity gap in both `ethscan/ssl.py:inspect_certificate` and `ethscan/web.py:check_ssl_configuration`.

Evidence: both paths calculate validity only from `notAfter`; neither reads `notBefore`. Reproduce first with a mocked certificate whose `notBefore` is in the future and whose `notAfter` is farther in the future. The current result is expected to be incorrectly `valid: true`. Then include the not-before instant in the validity comparison, preserving the existing malformed-date behavior and full-day `days_remaining` semantics. Add one focused regression test for each path and rerun focused tests before the full gate.

## Current verified state
- Working tree has the completed sub-one-day expiry fix in `ethscan/ssl.py`, `ethscan/web.py`, `tests/test_ssl.py`, and `tests/test_web.py`; no commit was created.
- `pytest -q`: 50242 passed, 147 skipped, 0 failed.
- `mypy ethscan/ tests/`: clean (313 files).
- `ruff check ethscan/ tests/ check_readme.py`: clean.
- `check_readme.py`: 54 commands, zero drift.
- `git diff --check`: clean.

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Keep the change bounded to certificate validity and its two regression tests.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate oracle/property files or repeat exhausted hostile-formatter sweeps.
- After a mutation check, clear `__pycache__` before rerunning tests.

(End of file)