# Next Task

## Current State
Repository fully green (Sat Dec 12 2026):
- `pytest -q` → 70151 passed, 147 skipped, 0 failed
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean; changed files this session: `ethscan/ldap.py`, `tests/test_ldap.py`, handoff docs
- Coverage: branch-coverage subset (8 LDAP test files) shows `ethscan/ldap.py` at 100% (419 stmts, 178 branches). Note: `pytest-cov` is not installed in this environment — use `python3 -m coverage run --branch --source=ethscan.ldap -m pytest ...` + `coverage report`.

## Completed this session (do not re-probe speculatively)
- **LDAP bare-major fix** (`ethscan/ldap.py:525-529`): `_assess_ldap_version` regex `(\d+)\.(\d+)` → `(\d+)(?:\.(\d+))?`, missing minor defaults to 0, still requires the `openldap` marker and ≥1 digit. `"OpenLDAP 2"`/`"1"`/`"0"` now flagged as `(2.0)`/`(1.0)`/`(0.0)`; `"2.5"`/`"3"`/`"OpenLDAP"`/markerless `"2.4.49"` stay unflagged. +18 tests in `tests/test_ldap.py`; mutation-verified (dotted-only regex fails exactly the 3 bare cases).
- **Banner-assessor bare-major probes** (correct shapes, evidence recorded in HANDOFF_NEXT.md): `web` already handles bare majors (`{0,2}`) — closed. `ftp`/`smtp`/`snmp` miss bare majors entirely — see next task.

## Next Task
1. **FTP single-component version miss (reproduced, small)** — `ethscan/ftp.py` `_assess_ftp_version`: `(\d+(?:\.\d+){1,2})` requires a dot, so `"220 (vsFTPd 2)"` → `[]` while `"220 (vsFTPd 2.0.0)"` is reported + flagged (`major < 3`). Fix: `{1,2}` → `{0,2}` (mirrors `web`). Must also extend the property oracle in `tests/test_ftp_target_version_property.py` (`_rand_version` never emits bare majors though its docstring at line 147 already says `major[.minor[.patch]]`), keep curated no-version/IPv4/no-boundary cases at `[]`, add regression tests (`vsFTPd 2`/`ProFTPD 1` flagged, `vsFTPd 3` reported-only), mutation-check, then focused + full gates. Judge and record the bare-number-in-30-char-gap false-positive tradeoff.
2. **Only after FTP**: same pattern in `smtp` (`ethscan/smtp.py:212`, `"Postfix 2"` missed) and `snmp` (`ethscan/snmp.py:548`, `"Linux vsftpd 2"` missed; wider 80-char gap = higher false-positive risk). One module at a time, separately justified; do not batch.
3. Otherwise: README-vs-code drift audit of non-threshold descriptive claims, verifying each against assessor code/tests before editing. Do not fabricate findings.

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
