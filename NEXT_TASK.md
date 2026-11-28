# Next task

None pending. Repository is fully green.

## Last completed session (Sat Nov 28 2026)

Extended independent-oracle verification to `ethscan.passwords` and fixed a
genuine defect it exposed:
- New file `oracle_verify_passwords.py`: stdlib-only (`hashlib`/`hmac`/`re`/`math`)
  oracles for `_character_pool`, `estimate_entropy`, `is_common_password`,
  `has_repeated_patterns` (regex-based, independent of the impl loop),
  `_compute_peppered_hash`, `_compute_password_hash` (value+error parity),
  `evaluate_password` (full report parity), and `_sort_audit_pairs`.
- New file `tests/test_oracle_verify_passwords.py`: 1 pytest wrapper.
- Defect fixed in `ethscan/passwords.py`: `_sort_audit_pairs` crashed with
  `TypeError` on rows whose eval_data lacked the sort key; now falls back to
  `_SORT_DEFAULTS = {"score": 0.0, "verdict": "", "length": 0}` (matching the
  formatters' `.get()` defaults). Valid-pipeline behavior unchanged.
- 2 regression tests added to `tests/test_passwords.py`.

## Full gate (all green, this session, first-hand)

- `python oracle_verify_passwords.py` → ALL VERIFICATIONS PASSED, exit 0.
- `python -m pytest -q` → 50132 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` → Success: no issues in 296 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python check_readme.py` → 54 CLI commands, 0 drift both directions, exit 0.

## Constraints / do-not-touch

- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is
  intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known
  limitation — do not change to game coverage.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or
  make empty/control-marker commits.

## Environment / critical notes

- Test deps are NOT preinstalled. Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml`
  preinstalled; `dnspython` is not. `hashlib.md4` is NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
  `coverage` not on PATH; use `python -m coverage ...`.
- Full pytest gate ~4.3 min (50132 tests).
- Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting the "green" claim — prior handoffs were repeatedly stale.

## Next task

None pending. If future work is needed, pick a single bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken
safety controls. Remaining pure-helper candidate for independent-oracle
verification: `ethscan.geo` — but only if a genuine defect-hunting gap is
identified first.