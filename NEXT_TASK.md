# Next task

## This session (Sat Dec 05 2026 — repo-wide ruff gate: clean the oracle_verify_* helper scripts)

### What changed
- Fixed the 12 repo-wide `ruff check .` errors, all in three root-level oracle
  verification helper scripts. No `ethscan/` or `tests/` source changed.
  - `oracle_verify_oracle.py`: 4× B904 (`from None`), 1× F541 (drop f-prefix),
    2× BLE001 (`# noqa: BLE001` + justification).
  - `oracle_verify_smtp.py`: 1× F401 (drop unused `Any`), 1× B007 (`i`→`_`).
  - `oracle_verify_web.py`: 1× F401 (drop unused `Any`), 2× F541 (drop f-prefix).

### Verified first-hand (this session)
- `python -m ruff check .` → All checks passed (was 12 errors).
- All three scripts run → `ALL VERIFICATIONS PASSED`, exit 0.
- `python -m mypy ethscan` → Success: no issues in 60 files.
- `python check_readme.py` → exit 0.
- `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed.
- `ethscan/` byte-identical → prior 100% coverage preserved.
- `git status` → only the 3 `oracle_verify_*.py` files modified (not committed).

### Do NOT repeat (exhausted with evidence)
- Mixed-type-key formatter crash hunt — memcached fix now guarded; re-audit only NEW angle.
- Hostile nested-shape formatter crash hunt — exhausted, all defended.
- Direct high-volume binary-parser fuzz — only intentional ValueError, no unexpected
  exception types (4000+ inputs/parser across all `_parse_*`).
- Version-threshold comparison audit — int/tuple parsing, no float bug.
- Documented offline CLI behavior (version/cidr/validate/mac) — matches README.
- Direct never-raise property tests already exist for every parser — do not duplicate.
- Clean-install/packaging, urlcheck/wifi/mac oracle checks — clean; NEW angle only.

### Precise next task
- None critical pending. Repo fully green: `ruff check .` clean repo-wide, `mypy` clean,
  `check_readme` exit 0, `pytest` 62572 passed, `ethscan/` 100% coverage preserved.
  If future work is needed, reproduce a concrete gap first (focused failing check,
  fresh-install failure, or behavioral-vs-documented-contract mismatch with an actual
  measurement), apply the smallest safe fix, rerun focused then the full gate
  (pytest/coverage/mypy/ruff/check_readme), preserve safety. Keep `ruff check .` green
  repo-wide. Do not modify `.github/workflows/**`. `oracle`/`postgresql` empty-target
  handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.