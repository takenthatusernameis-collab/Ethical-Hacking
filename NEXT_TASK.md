# Next task

None pending. Repository is fully green.

## Last completed session (Sat Nov 28 2026)

Extended independent-oracle verification to the `ethscan.hash` pure helpers:
- New file `oracle_verify_hash.py`: stdlib-only (`hashlib`/`hmac`/`string`)
  oracles for `_md4_digest` (RFC 1320 known-answer vectors + `hashlib.md4`
  cross-check when available), `_compute_ntlm` (well-known NTLM vectors),
  `_infer_algorithm` (from-scratch reimpl over a hostile digest matrix),
  `_compute_hash` (direct hashlib, incl. alias spellings), and
  `_compute_password_hash` (direct hashlib/hmac salt/pepper/PBKDF2 matrix).
- New file `tests/test_oracle_verify_hash.py`: 5 pytest regression tests
  wrapping the oracle verification.
- No `ethscan/` source changed; test-only addition.

## Full gate (all green, this session, first-hand)

- `python oracle_verify_hash.py` → ALL VERIFICATIONS PASSED, exit 0.
- `python -m pytest -q` → 50118 passed, 147 skipped, 0 failed (baseline 50113;
  +5 new oracle tests).
- `python -m mypy ethscan/ tests/` → Success: no issues in 293 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python check_readme.py` → 0 drift both directions.

## Constraints / do-not-touch

- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is
  intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known
  limitation — do not change to game coverage.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or
  make empty/control-marker commits.

## Environment / critical notes

- **Test deps are NOT preinstalled in this environment.** Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml` are
  preinstalled; `dnspython` is not. `hashlib.md4` is NOT available here, so the
  pure-Python MD4 path is the only one exercised (RFC 1320 vectors are the
  oracle).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
  `coverage` is not on PATH; use `python -m coverage ...`. `python` works here.
- Full pytest gate takes ~4.2 min (50118 tests).
- Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting the "green" claim — prior handoffs were repeatedly stale.

## Next task

None pending. If future work is needed, pick a single bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken
safety controls. Natural remaining candidates for independent-oracle
verification (pure-helper modules not yet covered): `ethscan.jwt`
(base64url/claim parsing), `ethscan.radix`, `ethscan.passwords`, `ethscan.geo`
— but only if a genuine defect-hunting gap is identified first.