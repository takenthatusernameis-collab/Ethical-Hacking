# Next task

## This session (Sat Dec 05 2026 — oracle-verify urlcheck pure helper + full gate re-verification)

### What changed
- No source or test changes. Re-verified the full gate independently.
- Added `oracle_verify_urlcheck.py` (standalone regression script for `ethscan.urlcheck._normalize_url`); 0 mismatches vs stdlib oracle.

### Verified first-hand (this session)
- `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed
- `python -m mypy ethscan/ tests/` → Success: no issues in 364 source files
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0
- `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing)
- `git status` → clean working tree (only handoff docs and new `oracle_verify_urlcheck.py` untracked)

### Do NOT repeat (exhausted with evidence)
- Mixed-type-key formatter crash hunt — memcached fix now guarded; re-audit only NEW angle.
- Hostile nested-shape formatter crash hunt — exhausted, all defended.
- Direct high-volume binary-parser fuzz — only intentional ValueError, no unexpected exception types (4000+ inputs/parser across all `_parse_*`).
- Version-threshold comparison audit — int/tuple parsing, no float bug.
- Documented offline CLI behavior (version/cidr/validate/mac) — matches README.
- Direct never-raise property tests already exist for every parser — do not duplicate.
- Clean-install/packaging, urlcheck/wifi/mac oracle checks — clean; NEW angle only.
- Property-test track exhausted (21+ `*_property.py` files); all prior leads already implemented.

### Precise next task
- None critical pending. Repo fully green: `ruff check .` clean repo-wide, `mypy` clean, `check_readme` exit 0, `pytest` 62572 passed, `ethscan/` 100% coverage preserved. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented-contract mismatch with an actual measurement), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

(End of file - total 40 lines)