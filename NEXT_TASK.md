# Next Task

## Current State
Repository fully green (Fri Dec 11 2026):
- `pytest -q` → 70068 passed, 147 skipped, 0 failed
- Coverage (branch, `--source=ethscan`) → TOTAL 100% (16429 stmts, 6238 branches, 0 missing)
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git status` → only this session's 5 changed files (+ handoff docs)

## Completed this session (do not re-probe speculatively)
- **osdetect banners-file robustness**: CLI `--banners-file` entries with non-int `port` (list/dict/str/bool/float) are skipped instead of crashing with `TypeError: cannot use 'list' as a dict key` (exit 1 traceback); `run_osdetect` ignores non-mapping `banners` and skips non-string banner values instead of `TypeError`/`AttributeError`. Tests: `test_osdetect_banners_file_non_int_port_entries_skipped`, `test_run_osdetect_hostile_banners_do_not_crash` (both mutation-verified).
- **dns test-isolation fix**: `tests/test_dnsbrute.py` fake-dns injection now saves/restores the original `sys.modules` dns entries (incl. `dns.enum`) instead of popping keys, which had left a fake `dns.enum` cached and a fresh attribute-less `dns` package — 8 full-suite failures (`module 'dns' has no attribute 'enum'/'transaction'`) in dnsbrute-nameservers/dnssec property tests. Ordered repro pair now passes.
- Probed with no defect found: cve/vuln hostile file-input shapes (exit 0), ntp/jwt timestamp overflow (guarded), formatter nested `.upper()/.lower()` sites (guarded or constant-keyed).

## Next Task Options
- **None pending from demonstrated evidence.** If future work is needed: reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), then apply the smallest safe fix, add regression tests, keep mypy/ruff/coverage green. Candidate lead only with a NEW repro: other raw `sys.modules` stubbing helpers in tests (e.g. `tests/test_resolve.py` dns stub) — confirm pollution with an ordered multi-file run before changing.

## Constraints
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract)
- Apply the smallest safe fix
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md); restore original module objects
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
