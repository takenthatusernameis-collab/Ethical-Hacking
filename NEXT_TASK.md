# Next Task

## Current State
Repository fully green (Fri Dec 11 2026):
- `pytest -q` → 70081 passed, 147 skipped, 0 failed
- Coverage (branch, `--source=ethscan`) → TOTAL 100% (16448 stmts, 6256 branches, 0 missing)
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git status` → only this session's changed files (`ethscan/ldap.py`, `tests/test_ldap.py`, handoff docs)

## Completed this session (do not re-probe speculatively)
- **ldap RootDSE failure-path bug fix** (`ethscan/ldap.py`): `merged`/`parsed_search` were assigned only in the success branch but used unconditionally, so any RootDSE search failure (timeout/no-response/malformed) raised `UnboundLocalError` internally and set `error="ldap probe failed: cannot access local variable 'merged'..."` despite a successful bind. Initialised both before the branch; failures now report only via in-band `root_dse_error` with `error=None`. Regression: `error is None` assertions added to the 4 RootDSE-failure tests in `tests/test_ldap.py` (mutation-verified: fail without the initialisation).
- **`_assess_ldap_version` dead finding revived**: the old-OpenLDAP check required an "openldap"+version string, but `run_ldap` passed bare `vendorVersion` values while the vendor name sits in `vendorName` — the finding could never fire. Call site now recombines them when the vendor name matches (assessor signature unchanged). Added 5 direct assessor tests + 1 end-to-end `run_ldap` old-OpenLDAP (2.4.49 → note; 2.6.4 → none) test (mutation-verified).
- **Pragma cleanup** (`ethscan/ldap.py`): removed incorrect `# pragma: no cover` markers on test-covered lines (RootDSE merge, assessor call, done-code check, assessor body); kept only the unreachable `except ValueError` one. Full branch coverage remains 100%.
- **All-formatter novel-shape probe**: 330 one-arg `format_*` functions × 15 hostile shapes (bytes/set/dict-as-value/big-int/nan/inf etc. applied to every source-extracted key): 4950 calls, no crashes (only `format_host_header` false positives — it takes a `str`, not a dict). No change made.

## Next Task Options
- **None pending from demonstrated evidence.** If future work is needed: reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), then apply the smallest safe fix, add regression tests, keep mypy/ruff/coverage green.

## Constraints
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract)
- Apply the smallest safe fix
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md history); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
