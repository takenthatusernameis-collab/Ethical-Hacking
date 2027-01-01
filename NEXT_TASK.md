# Next task — make `mypy --strict ethscan/` clean (11 errors in 8 files); optional hardening

## Status
- Repo is fully green under the configured (non-strict) mypy and in the stricter paramiko-installed full-suite env: 78100 passed, 148 skipped, 0 failed; coverage 17657/0/6804/0 = 100%; `COV_EXIT=0`. `ruff check .` and `check_readme.py` clean; oracle suite green.
- Uncommitted test-only fix in `tests/test_ssh.py` (controller commits): explicit `PARAMIKO_AVAILABLE = False` in the unavailable test plus a reload-with-paramiko-absent test, making 100% coverage independent of optional `paramiko` presence. No `ethscan/` changes.
- Mypy 1.15 reconciliation is closed: fresh `/tmp/mypy_clean_venv` (mypy 1.15.0 + types-PyYAML + types-paramiko + click + dnspython + paramiko) gives `mypy --no-incremental ethscan/` clean (60 files) and `mypy --no-incremental ethscan/ tests/` clean (441 files). The previously reported `config.py:47` and `test_config.py:2717` issues were already fixed in the tree (`yaml = cast(Any, None)`, `assert root is not None`); the stale report came from the incomplete `/tmp/mypy1venv`.

## Task
- Fix the 11 `--strict` errors in `ethscan/` so `mypy --strict ethscan/` is clean, without enabling strict globally or changing runtime behavior:
  - `ssl.py:160,163,181` — `no-any-return` (also fix the ignore at 163 that does not cover `no-any-return`).
  - `radix.py:209,215` — remove redundant `IPv4Network`/`IPv6Network` casts.
  - `geo.py:163` — `no-any-return`.
  - `completion.py:131` — `no-any-return` for `type[ShellComplete]`.
  - `config.py:857` — `no-any-return` for `bool`.
  - `version.py:68` — `dns.__version__` not exported; use `dns.version` or a narrow `getattr` fallback (the existing try/except is runtime-safe).
  - `subtake.py:448` — `no-any-return` for `str | None`.
  - `dnssec.py:441` — `no-untyped-call` for `DNSKEY(...)`; use a typed construction/helper or a narrowly justified ignore only if stable.
- If any item cannot be fixed cleanly/behavior-preservingly, stop that item and report it; do not weaken checks, add pragmas/exemptions, or widen `ignore_missing_imports`.

## Verify / constraints
- Focused: `mypy --strict ethscan/` clean; `pytest tests/test_ssh.py` and any touched module tests; `ruff check .`; `check_readme.py`.
- If source changes: full suite + coverage must stay 100% (`/tmp/mypy1venv/bin/python -m coverage run -m pytest -q` then `coverage report`; expect ~78100 passed, 148 skipped, 0 failed, 100%), and rerun the oracle suite (`bash scripts/verify_oracles.sh`, expect exit 0). Full suite takes ~12-13 min.
- No `.github/workflows/**` changes; no manual commits (controller commits); smallest reversible change; preserve 100% branch coverage/safety controls; no coverage pragmas/exemptions.
- Do not re-run the completed sdist matrix or wheel/editable/extras. Do not start the old formatter hostile-shape gap (repo-wide sweeps pass; report is stale).

## Evidence / logs
- `/tmp/full_new_pytest.log` (78100 passed), `/tmp/full_new_cov.log` (100%, COV_EXIT=0), `/tmp/mypy_clean_venv`, `/tmp/test_venv` (no paramiko), `/tmp/cov_new`, `/tmp/cov_np`.
- Working tree diff: `tests/test_ssh.py` (+27/-1), uncommitted.
