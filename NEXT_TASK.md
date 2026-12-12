# Next Task

## Current State
Repository fully green (Fri Dec 11 2026, late):
- `pytest -q` → 70133 passed, 147 skipped, 0 failed
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean; changed files this session: `tests/test_memcached.py`, handoff docs
- Coverage: branch-coverage subset shows `ethscan/memcached.py` at 100% (273 stmts, 134 branches); full-repo coverage run NOT repeated (tests-only change this session)

## Completed this session (do not re-probe speculatively)
- **Memcached bare-major regression tests** (`tests/test_memcached.py`, +16 tests): the source fix was already at HEAD (`fcce8e6`: `_assess_version` defaults missing minor to 0, flags `major < 1 or (major == 1 and minor < 5)`); this session pinned it — flagged `"1"`/`"1.4"`/`"1.4.0"`/`"0.9"`/`"0"`, not flagged `"1.5"`/`"1.6.0"`/`"2"`/`"2.0"`, hostile shapes never raise. Mutation-verified: unguarding the minor line fails exactly the bare `"1"`/`"0"` cases.
- Sibling assessors re-probed with correct shapes (redis/postgresql/mongodb/mssql/ntp/ssh/mysql bare majors all correct) — closed, do not re-probe.

## Next Task
1. **LDAP single-component OpenLDAP miss (reproduced, small)** — `ethscan/ldap.py:511 _assess_ldap_version`: regex `(\d+)\.(\d+)` requires a minor, so `_assess_ldap_version(["OpenLDAP 2"])` → `[]` even though bare `2` (minor 0) is `< (2,5)` and `["OpenLDAP 2.4.1"]` is flagged. Fix: optional minor group defaulting to 0, keep the `openldap` marker + at-least-one-digit requirements (`"OpenLDAP"` alone / other vendors / markerless `"2.4.49"` stay unflagged). Tests: `"OpenLDAP 2"`/`"OpenLDAP 1"`/`"OpenLDAP 2.4"` flagged; `"OpenLDAP 2.5"`/`"OpenLDAP 2.6.3"` not; mutation-check, then focused + full gates. Real banners are dotted — keep it small, or record a not-worth-it decision.
2. Otherwise: README-vs-code drift audit of non-threshold descriptive claims (per-command "detects/flags" clauses), verifying each against assessor code/tests before editing. Do not fabricate findings.

## Constraints
- Reproduce a concrete gap first (done for item 1 — evidence in HANDOFF_NEXT.md)
- Apply the smallest safe fix; one module at a time
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md history); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
