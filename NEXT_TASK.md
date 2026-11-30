# Next task

## Precise next task
No certificate validity tasks remain. Both `ethscan/ssl.py:inspect_certificate` and `ethscan/web.py:check_ssl_configuration` correctly validate certificates against both `notBefore` and `notAfter` timestamps. Regression tests cover:
- Certificates expiring within one day (sub-one-day expiry)
- Certificates with `notBefore` in the future (not-yet-valid)

## Current verified state
- Working tree is clean (HEAD `a9bd2df`).
- `pytest tests/test_ssl.py tests/test_web.py -q`: 172 passed.
- `mypy ethscan/ssl.py ethscan/web.py tests/test_ssl.py tests/test_web.py`: clean (4 files).
- `ruff check ethscan/ssl.py ethscan/web.py tests/test_ssl.py tests/test_web.py check_readme.py`: clean.
- `check_readme.py`: 54 commands, zero drift.
- `git diff --check`: clean.

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate oracle/property files or repeat exhausted hostile-formatter sweeps.
- After a mutation check, clear `__pycache__` before rerunning tests.

(End of file)