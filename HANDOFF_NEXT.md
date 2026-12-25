# Handoff — None-target guards closed in target.py helpers; next: format_host_header

- Branch `main`; HEAD `0e4b4ee` (controller commit of the prior session).
  This session's changes are uncommitted: `ethscan/target.py`,
  `tests/test_target.py`, plus these two handoff notes. Standing rule: do
  not commit manually; the controller commits.

## What changed (this session, first-hand)

- Closed the remaining `None`-target gap in `ethscan/target.py`'s public
  target helpers by adding non-string guards as the first statement of:
  - `strip_userinfo`
  - `check_target_path`
  - `check_target_host`
  - `check_target_port`

  Each raises `TargetSpecError(f"Could not parse host from target {value!r}")`
  before touching the value, mirroring `normalize_host`
  (target.py:378-402; non-string guard at 395-402). Docstrings gained
  `Raises:` entries. Added `check_target_path` to the test file's imports.
- Added regression tests in `tests/test_target.py`:
  - `test_target_helpers_reject_a_non_string_target` — parametrized over
    `(None, 123)` and all four helpers (8 cases), asserting
    `TargetSpecError` and the quoted bad value.
  - `test_target_helpers_still_accept_strings` — guards do not change the
    string contract.
- The prior session's four-module fix (`ftp.py`, `fuzz.py`, `mac.py`,
  `urlcheck.py`) is in commit `0e4b4ee`; it was already green before this
  session.

## What was actually verified (this session, first-hand)

- Focused: `pytest tests/test_target.py -q` → 359 passed.
- Full: `python -m coverage run -m pytest -q` → 75209 passed, 147 skipped,
  0 failed; `python -m coverage report` → TOTAL 100% (17283 stmts, 6630
  branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 433 source
  files (only pre-existing annotation-unchecked notes).
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python check_readme.py` → 54 commands, no drift, exit 0.
- Direct probe: all four helpers on `None` and `123` now raise
  `TargetSpecError` with the quoted value; valid strings unchanged.

## What remains unresolved

- `format_host_header(host)` is the last public target helper in
  `ethscan/target.py` that still raises `AttributeError` on `None`/`123`
  (probed: `'NoneType' object has no attribute 'strip'` and
  `'int' object has no attribute 'strip'`).
- `check_port(None)` raises `TypeError`, but it takes a port value (`int |
  str`), not a target, and callers use `port or check_port(...)`; out of
  scope.
- `parse_url(None)` returns a bytes `ParseResult` (urllib bytes semantics)
  and `parse_url(123)` raises `AttributeError` on `.decode`; it accepts URL
  strings/bytes and is not a target normalizer. Adding a guard could change
  bytes-URL support; out of scope without a demonstrated caller need.
- The documented `oracle`/`postgresql` in-band empty-target exit-0 contract
  (README.md:230) and the unreachable defensive guard in `cli.py:4318`
  remain intentionally out of scope.
- The working tree is dirty and uncommitted for the controller.

## Approaches already tried / ruled out

- Verification-only repetition on a green repo: avoided. The four-helper
  guards are a concrete continuation of the previous sweep.
- Broadening the guard to `parse_url`/`url_port`/`check_port`: rejected;
  their contracts differ from a target string (see above).

## Next task (for the next agent)

- Add a non-string guard to `format_host_header` in `ethscan/target.py`,
  raising `TargetSpecError` that quotes the bad value and mirrors
  `normalize_host`; document it in the `Raises:` section.
- Add regression tests in `tests/test_target.py` for `None` and `123`
  (asserting `TargetSpecError`, not `AttributeError`) and keep the existing
  formatting behavior (`::1` → `[::1]`, zone ID stripped, plain host
  unchanged).
- Then rerun focused `tests/test_target.py`, full `pytest`/coverage,
  `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py`, and
  `check_readme.py`; preserve the 100% coverage gate.
- Do not modify `.github/workflows/**`; do not commit manually (controller
  commits).

See `NEXT_TASK.md` for the same task in working-task form.