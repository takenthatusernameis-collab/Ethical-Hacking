# Handoff

## Session (Sat Nov 28 2026, `ethscan.passwords` oracle verification + fix)

## This session
- No fresh assignment existed; prior handoff (HANDOFF_NEXT/NEXT_TASK) was stale
  (it only mentioned `ethscan.hash`, but `radix` and `jwt` oracles were already
  committed by later sessions: 5669389, 721ff8b). Verified HEAD first-hand.
- Continued the established independent-oracle convention to `ethscan.passwords`
  (pure helpers not yet covered; genuine defect-hunting value: HMAC crypto,
  entropy heuristic, repeated-pattern scan, scoring, sort).
- Wrote `oracle_verify_passwords.py`: stdlib-only oracles using `hashlib`/`hmac`/
  `re`/`math`. Notably the repeated-pattern oracle uses a regex (`(.{2,})\1` with
  DOTALL) — genuinely independent of the impl's nested-loop scan. Crypto oracles
  use `hashlib.new`/`hmac.new` directly and compare value+error-type parity.
- Wrote `tests/test_oracle_verify_passwords.py`: 1 pytest wrapper.

## Defect found and fixed (genuine, demonstrated)
- `_sort_audit_pairs` raised `TypeError: '<' not supported between instances of
  'float' and 'NoneType'` when a row's eval_data lacked the sort key (e.g.
  `("missing", {})` with `sort_by="score"`). The module defensively coerces
  hostile eval_data with `.get()` defaults in `_as_audit_rows`/`_as_dict` and in
  every formatter, but the sort helper was the lone outlier that crashed.
- Fix (minimal, reversible, source-only in `ethscan/passwords.py`): added
  `_SORT_DEFAULTS = {"score": 0.0, "verdict": "", "length": 0}` and, in
  `sort_key`, fall back to that default when the key is missing/None — matching
  the formatters' `.get()` fallbacks. Real pipeline data always has these keys,
  so behavior is unchanged for valid input; only degenerate rows now sort
  deterministically instead of crashing.
- Added 2 focused regression tests to `tests/test_passwords.py`
  (`test_sort_audit_pairs_missing_keys_sorts_without_error`,
  `test_sort_audit_pairs_missing_score_sorts_last_desc`).

## What changed
- Modified: `ethscan/passwords.py` (+8), `tests/test_passwords.py` (+28).
- New: `oracle_verify_passwords.py` (~327 lines), `tests/test_oracle_verify_passwords.py` (1 test).
- No other source touched. Controller commits; nothing committed manually.

## What was actually verified (full gate, this session, first-hand)
- `python oracle_verify_passwords.py` → ALL VERIFICATIONS PASSED, exit 0
  (scoring helpers 4026 cases; crypto 84000; evaluate_password 75000; sort 10).
- `python -m pytest tests/test_oracle_verify_passwords.py tests/test_passwords.py -q`
  → 65 passed.
- `python -m pytest -q` → 50132 passed, 147 skipped, 0 failed (257s).
- `python -m mypy ethscan/ tests/` → Success: no issues in 296 source files.
- `python -m mypy ethscan/passwords.py oracle_verify_passwords.py tests/test_oracle_verify_passwords.py tests/test_passwords.py` → clean.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python check_readme.py` → 54 CLI commands, 0 drift both directions, exit 0.

## Blockers
- None.

## Approaches already tried / ruled out
- First approach worked: independent oracles matched the impl on all scoring/
  crypto/evaluate cases (0 mismatches); the only mismatch was the `_sort_audit_pairs`
  TypeError, which was a real defect and was fixed.
- mypy flagged variable-reuse type inference in the oracle/test harness (not
  source defects); fixed by using distinct names / `object` annotations and
  explicit `list[tuple[str, dict[str, object]]]` row annotations.

## Next task
- None pending. Repository is fully green. If future work is needed, pick a single
  bounded, high-value, verifiable improvement and reproduce it first. Remaining
  pure-helper candidates for independent-oracle verification: `ethscan.geo`
  (only if a genuine defect-hunting gap is identified first). Do NOT fabricate
  work, repeat verification-only sessions as progress, or make control-marker commits.

## Environment / critical notes
- Test deps are NOT preinstalled. Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml`
  preinstalled; `dnspython` is not. `hashlib.md4` NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
  `coverage` not on PATH; use `python -m coverage ...`.
- Full pytest gate ~4.3 min (50132 tests). Do not commit manually; the workflow
  controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting this handoff's "green" claim — prior handoffs were repeatedly stale.