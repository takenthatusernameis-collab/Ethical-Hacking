# Next task — guard `format_host_header` against non-string hosts in `ethscan/target.py`

## Baseline (this session, first-hand)

- Pre-session HEAD `0e4b4ee`; the previous agent's four-helper sweep is committed there.
- `coverage run -m pytest -q` → 75209 passed, 147 skipped, 0 failed;
  `coverage report` → TOTAL 100% (17283 stmts, 6630 branches, 0 missing).
- `mypy ethscan/ tests/` → clean (433 source files; only pre-existing
  annotation-unchecked notes).
- `ruff check ethscan/ tests/ check_readme.py` → all checks passed;
  `check_readme.py` → 54 commands, 0 drift, exit 0.

## What this task is

The previous session closed the `None`-target gap in every public target
helper of `ethscan/target.py` except one. `strip_userinfo`,
`check_target_path`, `check_target_host`, and `check_target_port` now raise
`TargetSpecError` for non-strings; `normalize_host` already did.

Remaining, evidence-based gap: `format_host_header(host)` still raises
`AttributeError` on `None` / `123` — probed both:
`AttributeError: 'NoneType' object has no attribute 'strip'` and
`AttributeError: 'int' object has no attribute 'strip'`. It is a public
helper that accepts a bare host string and is used by `scanner.py` and
`service.py` when building the `Host` header.

## Next task

- Add `if not isinstance(host, str): raise TargetSpecError(
  f"Could not parse host from target {host!r}")` as the first statement of
  `format_host_header`, mirroring `normalize_host` (target.py:378-402;
  non-string guard at 395-402), and document it in the `Raises:` section.
- Add regression tests in `tests/test_target.py` for `None` and `123`
  asserting `TargetSpecError` (not `AttributeError`), and a test that valid
  hosts still format as before (`::1` → `[::1]`, zone ID stripped, plain
  host unchanged).
- Verify: focused `tests/test_target.py`; then full `pytest`/coverage,
  `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py`, and
  `check_readme.py`. Preserve the 100% coverage gate.
- Constraints: do not modify `.github/workflows/**`; do not commit manually
  (controller commits); leave the working tree with only intended changes.

## Already tried / ruled out

- `check_port(None)` raises `TypeError` (`'<' not supported between
  instances of 'NoneType' and 'int'`), but `check_port` takes a port value
  (`int | str`), not a target; every caller uses `port or check_port(...)`,
  so `None` never reaches it. Out of scope for a target-string guard.
- `parse_url(None)` returns a bytes `ParseResult` (urllib's bytes semantics)
  and `parse_url(123)` raises `AttributeError` on `.decode`, but
  `parse_url` accepts URL strings/bytes and is not a target normalizer;
  adding a guard there could change bytes-URL support. Do not change it
  without a demonstrated caller needing it.
- The documented `oracle`/`postgresql` in-band empty-target exit-0 contract
  (README.md:230) remains intentionally unchanged.

## Approaches already tried / ruled out

- Verification-only repetition on an already-green repo: avoided. This is a
  concrete remaining inconsistency in the same sweep, not a re-verification.
- Broadening this session's guard to `parse_url`/`url_port`/`check_port`:
  rejected for the reasons above; their contracts differ from a target
  string.

(End of file - total 39 lines)