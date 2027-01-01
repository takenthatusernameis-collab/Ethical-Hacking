# Next task — add a dnspython version precedence regression test (test-only)

## Why
The assigned stale-test fix is complete: `tests/test_version.py` now has a total-fallback test (`dns` with no version info -> "not installed") and a regression test (fake `dns`/`dns.version` exposing `version.version = "2.9.2"` and no `__version__` -> "2.9.2"). The regression test was proven to fail on the pre-fix source (`git show 5fcf349^:ethscan/version.py` -> `AssertionError: assert 'not installed' == '2.9.2'`) and passes on the fixed source in either order.

The remaining gap: the current fake has **no** `__version__`, so it proves the source reads `dns.version.version` when `__version__` is absent, not that it ignores a stale/incorrect `__version__` when both exist.

## Task
1. Add a test (e.g. `test_collect_version_data_dns_version_precedence`) that installs a fake `dns` module exposing both `__version__ = "9.9.9"` and `version.version = "2.9.2"` (plus a fake `dns.version` with `version = "2.9.2"`) and asserts `_collect_version_data()["dependencies"]["dnspython"] == "2.9.2"` (not "9.9.9").
2. Use `types.ModuleType` fake modules with `monkeypatch.setitem(sys.modules, "dns"/"dns.version", ...)`; cleanup is automatic and the fake must be type-clean under the configured mypy.
3. No source changes expected. Do not revert the version fix or weaken coverage.

## Verify
- `pytest tests/test_version.py -q` (expect 27 passed)
- `mypy --no-incremental ethscan/ tests/` (must stay clean)
- `mypy --no-incremental --strict ethscan/` (must stay clean)
- `ruff check .`
- `check_readme.py`
- `bash scripts/verify_oracles.sh` (expected exit 0)
- Full suite + branch coverage if the count changes: expect 78102 passed, 148 skipped, 100%, 0 failed.

## Constraints
- Smallest reversible change; test-only; no pragmas/exemptions; no `.github/workflows/**` changes; controller commits.
- If the fake-module approach is brittle or cannot be made type-clean, stop and report rather than weakening coverage.

## Baseline / evidence
- Current tree: only `tests/test_version.py` modified (+19/-3), uncommitted (controller commits).
- Full gate previously green: 78101 passed, 148 skipped, 0 failed; coverage TOTAL 100%; mypy 2.5.0 clean on 441 files and 1.15.0 strict clean on 60 source files; ruff clean; README 54/54 no drift; oracles exit 0.