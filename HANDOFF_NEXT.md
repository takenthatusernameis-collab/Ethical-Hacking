# Handoff

## Session (Sat Nov 28 2026, wire 3 orphaned oracle scripts into CI)

## This session
- No fresh assignment existed; prior handoff said "None pending" but instructed to
  re-verify HEAD first-hand and pick a bounded, high-value improvement. Did so.
- Re-verified HEAD first-hand: ruff/mypy/check_readme/pytest all green
  (50135 passed, 147 skipped). The prior "green" claim held this time.
- Found a genuine, bounded quality gap: 12 standalone `oracle_verify_*.py` scripts
  exist at repo root, but only 9 are wired into pytest as
  `tests/test_oracle_verify_*.py`. The 3 orphans (dnssec, mac, whois) ran their
  independent-oracle verification only when invoked manually — NOT in CI.
- Confirmed all 3 orphan scripts PASS on HEAD (0 mismatches) before wiring.
- Wired all 3 into the suite following the existing `test_oracle_verify_hash.py`
  pattern (thin wrapper importing `verify_*` and failing on mismatches).

## What changed
- Added `tests/test_oracle_verify_dnssec.py` (4 tests), `tests/test_oracle_verify_mac.py`
  (5 tests), `tests/test_oracle_verify_whois.py` (2 tests). +11 tests total.
- Made the two non-mypy-clean root scripts type-clean so the gate (which now
  follows the imports) stays green; behavior unchanged:
  - `oracle_verify_dnssec.py`: added `from typing import cast`; annotated the
    `mismatches` accumulators as `list[tuple]`; relaxed the four `verify_*`
    return annotations to `list[tuple]`; `cast(list, ...)` around the
    `.get("keys"/"records") or []` results (were `object`, broke `len`/`zip`).
  - `oracle_verify_whois.py`: annotated `mismatches` as `list[tuple]`; relaxed the
    two `verify_*` return annotations to `list[tuple]`.
- No `ethscan/` source touched. No `.github/workflows/**` touched.
- Controller commits; nothing committed manually.

## What was actually verified (full gate, this session, first-hand)
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed, exit 0.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 300 source files
  (was 297; the 3 root scripts are now followed via the new imports and are clean).
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python oracle_verify_{dnssec,mac,whois}.py` -> ALL VERIFICATIONS PASSED (0 mismatches)
  each, after the type edits (behavior unchanged).
- `python -m pytest tests/test_oracle_verify_{dnssec,mac,whois}.py -q` -> 11 passed.
- `python -m pytest -q` -> 50146 passed, 147 skipped, 0 failed (258s). (+11 vs 50135.)

## Blockers
- None.

## Approaches already tried / ruled out
- Sampling oracle-less modules (fileio, resolve, fuzz, cert, stale) for defects:
  all matched their documented specs (fileio `sanitize_csv_cell` is pinned to a
  `float()` oracle by an existing property test; fuzz `_is_finding_status`,
  cert `_is_cache_valid`, stale `_normalize_records` match their docstrings). No
  genuine defect found there — do NOT re-hunt these expecting a bug.
- Wiring the 3 orphans required making dnssec/whois root scripts mypy-clean; the
  `cast`/annotation fix worked and is verified. Do NOT re-run a mypy session
  expecting the old 24 errors — they are gone.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make
  empty/control-marker commits.

## Next task
- All 12 oracle scripts are now wired into CI. Remaining modules WITHOUT any
  independent oracle (candidates only if a genuine defect-hunting gap is identified
  first): brute, dns, dnsbrute, headers, recon, report, scanner, etc.
- Precise next step: pick ONE of those, write a stdlib-only oracle for its pure
  helpers, run it over a hostile matrix, and only if it reveals a real mismatch,
  fix + add a regression test. Do not add an oracle that just re-confirms green
  without a demonstrated gap.

## Environment / critical notes
- Test deps are NOT preinstalled. Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml`
  preinstalled; `dnspython` is not. `hashlib.md4` NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
- Root `oracle_verify_*.py` scripts are NOT in the ruff gate target
  (`ethscan/ tests/ check_readme.py`) and carry pre-existing BLE001 blind-except
  warnings; that is expected and out of scope.
- Full pytest gate ~4.3 min (50146 tests). Do not commit manually; the workflow
  controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting this handoff's "green" claim — prior handoffs were repeatedly stale.