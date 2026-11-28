# Handoff

## Session (Sat Nov 28 2026, `ethscan.hash` oracle verification)

## This session
- No prior agent assignment existed (NEXT_TASK/HANDOFF_NEXT both said "None
  pending"); inspected the repository and selected a bounded, high-value task:
  extend independent-oracle verification to the `ethscan.hash` pure helpers,
  following the established `oracle_verify_*.py` + `tests/test_oracle_verify_*.py`
  convention (already used for target/service/mac/cidr/validate/dnssec/whois).
- Chose `ethscan.hash` specifically because it ships a hand-rolled RFC 1320
  MD4 implementation (the most likely spot for a subtle defect) plus
  `_infer_algorithm` with tricky edge cases — genuine defect-hunting value.
- Wrote `oracle_verify_hash.py`: stdlib-only (`hashlib`/`hmac`/`string`)
  independent oracles for `_md4_digest` (RFC 1320 known-answer vectors +
  `hashlib.md4` cross-check when available), `_compute_ntlm` (well-known NTLM
  vectors), `_infer_algorithm` (from-scratch reimpl over hostile matrix),
  `_compute_hash` (direct hashlib, incl. alias spellings), and
  `_compute_password_hash` (direct hashlib/hmac salt/pepper/PBKDF2 matrix).
- Wrote `tests/test_oracle_verify_hash.py`: 5 pytest regression tests wrapping
  the oracle verification.
- No `ethscan/` source changed; test-only + root-script addition.

## What changed
- New file: `oracle_verify_hash.py` (~290 lines).
- New file: `tests/test_oracle_verify_hash.py` (5 tests).
- No production code touched; working tree has only the two new untracked files.

## What was actually verified (full gate, this session, first-hand)
- `python oracle_verify_hash.py` → ALL VERIFICATIONS PASSED, exit 0. The
  hand-rolled MD4 matches all 7 RFC 1320 vectors; NTLM matches known vectors;
  `_infer_algorithm`/`_compute_hash`/`_compute_password_hash` match the
  independent hashlib/hmac oracles across the hostile matrix (0 mismatches).
- `python -m pytest tests/test_oracle_verify_hash.py -q` → 5 passed.
- `python -m pytest -q` → 50118 passed, 147 skipped, 0 failed (baseline this
  session was 50113; +5 new tests).
- `python -m mypy ethscan/ tests/` → Success: no issues in 293 source files.
- `python -m mypy oracle_verify_hash.py tests/test_oracle_verify_hash.py` → clean.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python -m ruff check oracle_verify_hash.py tests/test_oracle_verify_hash.py`
  → All checks passed.
- `python check_readme.py` → 0 drift both directions.
- `git status` → only the two new files untracked; nothing committed
  (controller commits).

## Blockers
- None.

## Approaches already tried / ruled out
- First approach worked: independent oracles matched the implementation on all
  hostile cases (0 mismatches). No source defect found, so no source change.
- Two minor harness typing/lint issues (tuple-vs-str mismatch element; unused
  `typing.Any` import) were caught by mypy/ruff and fixed in the oracle script
  — not source defects.

## Next task
- None pending. Repository is fully green. If future work is needed, pick a
  single bounded, high-value, verifiable improvement and reproduce it first —
  do not speculate or weaken safety controls. Natural remaining candidates for
  independent-oracle verification (pure-helper modules not yet covered):
  `ethscan.jwt` (base64url/claim parsing), `ethscan.radix`, `ethscan.passwords`,
  `ethscan.geo` — but only if a genuine defect-hunting gap is identified first.

## Environment / critical notes
- **Test deps are NOT preinstalled in this environment.** Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml` are
  preinstalled; `dnspython` is not. `hashlib.md4` is NOT available here, so the
  pure-Python MD4 path is the only one exercised (RFC vectors are the oracle).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
  `coverage` is not on PATH; use `python -m coverage ...`. `python` works here.
- Full pytest gate takes ~4.2 min (50118 tests). Do not commit manually; the
  workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting this handoff's "green" claim — prior handoffs were repeatedly stale.