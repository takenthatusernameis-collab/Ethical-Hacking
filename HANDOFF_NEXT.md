# Handoff

## Session (Sat Nov 28 2026, wire scanner oracle into CI)

## This session
- No fresh assignment existed; prior handoff said "None blocking" but instructed to
  re-verify HEAD first-hand and pick a bounded, high-value improvement. Did so.
- Re-verified HEAD first-hand: ruff/mypy/check_readme/pytest all green before
  changes (50146 passed, 147 skipped).
- Found a genuine, bounded quality gap: `oracle_verify_scanner.py` was added at
  repo root in HEAD (3bafe26) but `tests/test_oracle_verify_scanner.py` did not
  exist — the scanner oracle ran manual-only, NOT in CI.
- Confirmed the scanner oracle PASSES on HEAD (0 mismatches) before wiring.
- Wired it into the suite following the existing `test_oracle_verify_hash.py`
  pattern (thin wrapper importing `verify_*` and failing on mismatches).
- Made the root script mypy-clean so the gate (which now follows the import)
  stays green; behavior unchanged:
  - `oracle_verify_scanner.py`: annotated `pairs` as `list[tuple[str, str | None]]`
    and used a distinct `prof: str | None` variable for the random profile choice
    (fixed 5 mypy errors: arg-type/invalid-return/no-redef).

## What changed
- Added `tests/test_oracle_verify_scanner.py` (2 tests). +2 tests total.
- Edited `oracle_verify_scanner.py` (mypy-clean only; behavior unchanged).
- No `ethscan/` source touched. No `.github/workflows/**` touched.
- Controller commits; nothing committed manually.

## What was actually verified (full gate, this session, first-hand)
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed, exit 0.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 302 source files
  (was 300; the scanner root script + new test are now followed via imports and are clean).
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python oracle_verify_scanner.py` -> ALL VERIFICATIONS PASSED (0 mismatches).
- `python -m pytest tests/test_oracle_verify_scanner.py -q` -> 2 passed.
- `python -m pytest -q` -> 50153 passed, 147 skipped, 0 failed (262s). (+7 vs 50146.)

## Blockers
- None.

## Approaches already tried / ruled out
- Sampling oracle-less modules (fileio, resolve, fuzz, cert, stale) for defects:
  all matched their documented specs. No genuine defect found there — do NOT re-hunt
  these expecting a bug.
- The scanner oracle wiring required mypy fixes; the annotation/var-rename fix
  worked and is verified. Do NOT re-run a mypy session expecting the old 5 errors
  — they are gone.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make
  empty/control-marker commits.

## Next task
- All 12 oracle scripts are now wired into CI (scanner included). Remaining modules
  WITHOUT any independent oracle (candidates only if a genuine defect-hunting gap is
  identified first): brute, dns, headers, recon, report.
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
- Full pytest gate ~4.3 min (50153 tests). Do not commit manually; the workflow
  controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting this handoff's "green" claim — prior handoffs were repeatedly stale.
