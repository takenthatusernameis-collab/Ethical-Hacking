# Next Task

## Current State
Repository fully green (Fri Dec 11 2026):
- `pytest -q` → 70069 passed, 147 skipped, 0 failed
- Coverage (branch, `--source=ethscan`) → TOTAL 100% (16429 stmts, 6238 branches, 0 missing)
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git status` → only this session's changed test file (+ handoff docs)

## Completed this session (do not re-probe speculatively)
- **resolve reload-pollution fix (test-only)**: `test_resolve_dnspython_available` reloaded `ethscan.resolve` against a dummy `dns` with no reload-back, leaving `resolve.dns` bound to the dummy after monkeypatch restored `sys.modules` (masked in full-file runs by a later reload-back test; exposed by a narrow ordered pair). Fixed with sentinel save/restore of the original `sys.modules` objects + reload-back in `finally`, plus regression test `test_resolve_dnspython_available_does_not_pollute_module` (mutation-verified: fails without the reload-back).
- Sibling reload tests in `test_dns.py`/`test_dnsbrute.py`/`test_dnssec.py` probed with ordered runs: no demonstrated failure (fresh `dns` package legitimately lacks submodule attrs until imported); no change made without a failing repro.
- **cli.py duplicate-import cleanup**: `ethscan/fuzz` was imported twice under two names (`load_wordlist` and `load_wordlist as load_fuzz_wordlist`) in separate `from ethscan.fuzz import` blocks. Merged into one block; both names remain used (`load_wordlist` cli.py:1463, `load_fuzz_wordlist` cli.py:2496). No production behavior change. Verified: ruff on cli.py passed, mypy on cli.py clean, fuzz-related tests (88) pass.

## Next Task Options
- **None pending from demonstrated evidence.** If future work is needed: reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), then apply the smallest safe fix, add regression tests, keep mypy/ruff/coverage green.

## Constraints
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract)
- Apply the smallest safe fix
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
