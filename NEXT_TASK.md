# Next task — extend the standalone target oracle with non-string cases

## Baseline (this session, first-hand)

- HEAD `e875bc2` contains the prior session's `format_host_header` non-string
  guard and test (committed; verified, not re-opened).
- This session added a str-only non-string guard to
  `ethscan/target.py:parse_url` plus two tests, left uncommitted for the
  controller:
  - `parse_url(None)` previously returned an empty `ParseResultBytes`;
    `parse_url(123)`/`parse_url(1.5)` raised `AttributeError`;
    `parse_url(b"...")` raised `TypeError` in `_bracket_ipv6_netloc` (the prior
    "bytes support" claim was false).
  - New guard raises `TargetSpecError(f"Could not parse host from target {url!r}")`;
    new tests `test_parse_url_rejects_non_string_url` (None/123/1.5) and
    `test_parse_url_rejects_bytes`.
- Full gate after the change: `pytest` → 75215 passed, 147 skipped, 0 failed;
  coverage TOTAL 100% (17287 stmts, 6634 branches, 0 missing); `mypy` clean
  (433 files); `ruff` clean; `check_readme.py` 54/54, 0 drift;
  `oracle_verify_target.py` exit 0.

## Why this task

The shipped standalone oracle (`oracle_verify_target.py`) and
`tests/test_oracle_verify_target.py` feed only string inputs to the public
target helpers. A regression that removed any `isinstance` guard would still be
caught by `tests/test_target.py`, but would NOT be caught by the standalone
oracle/harness. The new `parse_url` guard and the four sibling guards deserve
standing coverage in the shipped regression tool.

## Next task

- Add non-string cases (`None`, `123`, `1.5`, and `b"https://example.com"` for
  `parse_url`) to `oracle_verify_target.py` and
  `tests/test_oracle_verify_target.py` for the public helpers that have oracle
  functions (`parse_url`, `strip_userinfo`, `check_target_path`,
  `check_target_host`, `check_target_port`, `normalize_host`,
  `format_host_header`).
- Add matching `isinstance(..., str)` guards to the oracle reimplementations
  (e.g. `oracle_parse_url`, `oracle_strip_userinfo`,
  `oracle_format_host_header`, and the check/normalize oracles) so they raise
  `TargetSpecError` too.
- Add a verify loop/test asserting that implementation and oracle both raise
  `TargetSpecError` for non-strings; do not record that as an `ORACLE_N/A`
  mismatch.
- Mirror any affected `oracle_verify_*.py`; add unit tests if the oracle change
  needs them.
- Verify: the oracle test modules, `python oracle_verify_target.py`, focused
  `tests/test_target.py`, full `pytest`/coverage, `mypy ethscan/ tests/`,
  `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, and
  `check_readme.py`; preserve the 100% coverage gate.
- Constraints: do not modify `.github/workflows/**`; do not commit manually
  (controller commits); leave the working tree with only intended changes.

## Already tried / ruled out

- Verification-only repetition on an already-green repo: avoided; this session
  fixed a reproduced defect (non-string `parse_url`) instead.
- Making `parse_url` accept/repair bytes: rejected — `_bracket_ipv6_netloc` is
  str-only and would need bytes-aware bracketing plus a return-type decision;
  not a small change and no caller needs it (bytes did not work before).
- Broadening the guard to `check_port`/`url_port`/`parse_url` bytes acceptance:
  rejected; `check_port` takes `int | str` by contract and all callers use
  `port or check_port(...)`.

## Blockers

- None.