# Next task — complete the non-str target guard sweep in `ethscan/target.py`

## Baseline (this session, first-hand)

- Pre-session HEAD `d18c5cf`; working tree had 10 modified files from this
  session (4 source + 4 test changes plus these handoff notes), uncommitted
  for the controller.
- `coverage run -m pytest -q` → 75200 passed, 147 skipped, 0 failed;
  `coverage report` → TOTAL 100% (17275 stmts, 6622 branches, 0 missing).
- `mypy ethscan/ tests/` → clean (433 source files); `ruff check` clean;
  `check_readme.py` → 54 commands, 0 drift.

## What this task is

This session closed the `None`-target gap in four sibling normalizers that the
`d18c5cf` commit had not touched: `ethscan/ftp.py`, `fuzz.py`, `mac.py`, and
`urlcheck.py` now use `(target or "").strip()` and raise `TargetSpecError` for
`None`, with regression tests in `tests/test_ftp.py`,
`tests/test_fuzz_branch_gaps.py`, `tests/test_mac.py`, and
`tests/test_urlcheck_branch_gaps.py`. `web` was already safe via
`web._parse_url`'s isinstance guard.

Remaining, evidence-based gap: public helpers in `ethscan/target.py` still raise
`AttributeError` on `None` — probed `check_target_port`, `strip_userinfo`,
`check_target_path`, and `check_target_host` all -> `AttributeError:
'NoneType' object has no attribute ...`, while `normalize_host` raises
`TargetSpecError`.

## Next task

- Add non-str guards to the public `ethscan/target.py` helpers
  `check_target_host`, `check_target_path`, `check_target_port`, and
  `strip_userinfo`, raising `TargetSpecError` that quotes the bad value and
  mirrors `normalize_host` (target.py:356-358). Add tests in
  `tests/test_target.py` for `None` and a non-str (e.g. `123`) asserting
  `TargetSpecError`, not `AttributeError`; keep each function's existing
  message/contract consistent. Do not change the documented
  oracle/postgresql in-band contract (README.md:230).
- Verify: focused `tests/test_target.py`; then full `pytest`/coverage,
  `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py`, and
  `check_readme.py`. Preserve the 100% coverage gate.
- Constraints: do not modify `.github/workflows/**`; do not commit manually
  (controller commits); leave the working tree with only intended changes.

## Already tried / ruled out

- Reopening the oracle/postgresql exit-code contract: rejected; README.md:230
  documents the in-band behavior, and the tests codify it.
- Verification-only repetition on an already-green repo: avoided; this task is
  a concrete remaining inconsistency, not a re-verification.