# Handoff — None-target gap closed in 4 modules; next: target.py helper guards

- Branch `main`; pre-session HEAD `d18c5cf`. Working tree has 10 modified
  files from this session: 4 source + 4 test changes plus these two handoff
  notes, uncommitted for the controller to commit (standing rule: do not
  commit manually).

## What changed (this session)

- Continued the `None`-target pattern introduced in `d18c5cf` (which fixed
  netbios/ntp/radix/redis/s3/smtp/snmp). Four sibling normalizers still raised
  `AttributeError` on `None`:
  - `ethscan/ftp.py` `_normalize_target`
  - `ethscan/fuzz.py` `_normalize_base_url`
  - `ethscan/mac.py` `_normalize_target`
  - `ethscan/urlcheck.py` `_normalize_url`

  All now use `(target or "").strip()`, so `None` yields `TargetSpecError`
  ("Could not parse host ...") instead of a raw traceback. `web` was already
  safe via `web._parse_url`'s isinstance guard; `radix` was fixed in d18c5cf.
- Added regression tests:
  - `tests/test_ftp.py::test_run_ftp_none_target_is_target_spec_error`
  - `tests/test_fuzz_branch_gaps.py::test_run_fuzz_none_target_is_target_spec_error` (also imports `run_fuzz`)
  - `tests/test_mac.py::test_run_mac_none_target_is_target_spec_error` (also imports `TargetSpecError`)
  - `tests/test_urlcheck_branch_gaps.py::test_run_urlcheck_none_target_is_target_spec_error` (also imports pytest/TargetSpecError)

## What was actually verified (this session, first-hand)

- Focused: `pytest tests/test_ftp.py tests/test_fuzz_branch_gaps.py tests/test_mac.py tests/test_urlcheck_branch_gaps.py -q` → 169 passed.
- Full: `coverage run -m pytest -q` → 75200 passed, 147 skipped, 0 failed; `coverage report` → TOTAL 100% (17275 stmts, 6622 branches, 0 missing).
- `mypy ethscan/ tests/` → Success: no issues found in 433 source files.
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `check_readme.py` → 54 commands, 0 drift, exit 0.

## What remains unresolved

- `ethscan/target.py` public helpers still raise `AttributeError` on `None`:
  `check_target_port`, `strip_userinfo`, `check_target_path`, `check_target_host`
  (probed: each -> `AttributeError: 'NoneType' object has no attribute ...`).
  `normalize_host` already raises `TargetSpecError`. `cli._validate_enum_target`
  is private/CLI-only (Click always passes str), so it is out of scope.
- The working tree is dirty and uncommitted; the controller commits per the
  standing handoff. Do not commit manually.
- The prior HANDOFF_NEXT.md referenced tree `e132e32`, which is stale; actual
  pre-session HEAD was `d18c5cf`.
- `oracle`/`postgresql` empty-target in-band behavior (exit 0) and
  `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out
  of scope and documented in README.

## Approaches already tried / ruled out

- Verification-only repetition on a green repo: avoided. The 4-module fix is a
  concrete continuation of d18c5cf, not a new spec.
- Changing oracle/postgresql exit codes: rejected after reading README.md:230,
  which documents the in-band contract for those two; mongodb/mssql/mysql
  re-raise TargetSpecError but oracle/postgresql intentionally do not.

## Next task (for the next agent)

- Complete the non-str target guard sweep in `ethscan/target.py`: add
  `isinstance(target, str)` guards (or equivalent) to the public helpers
  `check_target_host`, `check_target_path`, `check_target_port`, and
  `strip_userinfo`, raising `TargetSpecError` that quotes the bad value,
  mirroring `normalize_host` (target.py:356-358). Add tests in
  `tests/test_target.py` (None and a non-str such as 123) asserting
  `TargetSpecError`, not `AttributeError`. Keep each function's message/contract
  consistent; do not change the documented oracle/postgresql in-band contract.
  Then rerun focused tests, full `pytest`/coverage, `mypy ethscan/ tests/`,
  `ruff`, and `check_readme`. Do not modify `.github/workflows/**`; do not
  commit manually (controller commits).