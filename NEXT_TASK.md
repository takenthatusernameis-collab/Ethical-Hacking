# Next task — correct the stale dnspython version test and add a regression test (test-only)

## Why
The source fix in `ethscan/version.py` now reads `dns.version.version` instead of `dns.__version__`. `tests/test_version.py:261-267` still uses `MagicMock(spec=[])` and asserts `"not installed"`; it passes but exercises the total fallback, not the new path, so it does not guard the change. Verified: a fake dns exposing `version.version` but no `__version__` yields `"2.9.2"`; `spec=[]` yields `"not installed"`.

## Task
1. Update `tests/test_version.py`:
   - Keep/rename the existing test so its docstring accurately says "dns with no version information falls back to 'not installed'".
   - Add a regression test that installs a fake `dns` module with `version.version` but no `__version__` (and a fake `dns.version`) and asserts `_collect_version_data()["dependencies"]["dnspython"]` equals the fake version.
   - Use `monkeypatch.setitem` for `sys.modules["dns"]` and `sys.modules["dns.version"]`; ensure cleanup.
2. No source changes expected. Do not revert the version fix or weaken coverage.

## Verify
- `pytest tests/test_version.py -q`
- `mypy --no-incremental ethscan/ tests/` (configured; must stay clean)
- `ruff check .`
- `check_readme.py`
- Full suite + coverage if the test change affects the count/coverage: expect 100% and 0 failures; the pass count may increase by the new test(s).
- `bash scripts/verify_oracles.sh` (expected exit 0; test-only, should stay green).

## Constraints
- Smallest reversible change; no pragmas/exemptions; no source edits unless a test proves the source fix wrong (then report with evidence).
- No `.github/workflows/**` changes; controller commits.
- If the fake-module approach is brittle or cannot be made type-clean under the configured mypy, stop and report rather than weakening coverage.