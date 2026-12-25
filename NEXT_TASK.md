# Next task — add string-level check_target_port oracle verification

## Baseline (this session, first-hand)

- HEAD `53904ca` contains the prior session's `parse_url` non-string guard
  (commit `10b6aac`) and standalone oracle guards (commit `53904ca`).
- This session added non-string coverage for all 7 public target helpers with
  oracles in `oracle_verify_target.py` and `tests/test_oracle_verify_target.py`:
  isinstance guards in the remaining oracles, a new `oracle_check_target_port`
  in the test module, `verify_non_string_inputs()` in both tools, and a 22-case
  parametrized test plus a verify-function test.
- Full gate after the change: `pytest` → 75238 passed, 147 skipped, 0 failed;
  coverage TOTAL 100% (17287 stmts, 6634 branches, 0 missing); `mypy` clean
  (433 files); `ruff` clean; `check_readme.py` 54/54, 0 drift;
  `oracle_verify_target.py` exit 0.
- Working tree changes are uncommitted for the controller.

## Gap this task closes

- `oracle_check_target_port` exists in both tools and is used only for
  non-string inputs. No generated string matrix compares `check_target_port`
  against `oracle_check_target_port`, so a regression in its string behavior
  (port parsing, IPv6 bracketing, userinfo handling) would not be caught by
  the shipped standalone oracle. `tests/test_target.py` covers it, but not the
  independent oracle.

## Next task

- `oracle_verify_target.py`: add `verify_check_target_port()` following the
  existing `verify_*` pattern. Compare `check_target_port(target)` (accepts or
  raises `TargetSpecError`) against `oracle_check_target_port(target)` over a
  generated string matrix: valid host:port and URLs; ports 0, 65535, 65536,
  notaport, 1.5, -1; bracketed IPv6 with and without port; userinfo; zone
  IDs; unmatched brackets; empty/whitespace. Call it from `main()` and print
  OK/FAIL.
- `tests/test_oracle_verify_target.py`: add the same
  `verify_check_target_port()` and `test_check_target_port_matches_oracle()`,
  mirroring the other verify/test pairs.
- Constraints: do not modify `.github/workflows/**`; do not commit manually
  (controller commits); leave the working tree with only intended changes.

## Verify

- The two oracle test modules, `python oracle_verify_target.py`, focused
  `tests/test_target.py`, full `pytest`/coverage, `mypy ethscan/ tests/`,
  `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, and
  `check_readme.py`; preserve the 100% coverage gate.

## Already tried / ruled out

- Verification-only repetition on the green repo: avoided; this session added
  the non-string coverage and fixed the ruff B018 surfaced by the new oracle.
- Making `parse_url` accept/repair bytes: rejected (str-only bracketing, no
  caller needs it, bytes never worked).
- Broadening guards to `check_port`/`url_port` bytes acceptance: rejected
  (`check_port` takes `int | str` by contract).

## Blockers

- None.