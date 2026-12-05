# Next task

## This session (Sat Dec 05 2026 — oracle-verify urlcheck pure helper)

### What changed
- Added `oracle_verify_urlcheck.py` (new standalone regression script) verifying
  `ethscan.urlcheck._normalize_url` against a stdlib-only oracle over a hostile
  input matrix. No source/test changes. **0 mismatches, exit 0.**

### Verified first-hand (this session)
- `python oracle_verify_urlcheck.py` → exit 0, 0 mismatches
  ("ALL VERIFICATIONS PASSED").
- `ruff check` + `mypy` on the script → clean.
- `tests/test_urlcheck.py` + `tests/test_urlcheck_property.py` → 40 passed.
- Repo baseline unchanged: 62570 passed, 147 skipped, 0 failed; coverage 100%;
  mypy/ruff clean; check_readme 54/54, 0 drift.

### Do NOT repeat (exhausted with evidence)
- Mixed-type-key formatter crash hunt — exhausted, no gap.
- Hostile nested-shape formatter crash hunt — exhausted, all defended.
- Clean-install/packaging — verified sound.
- urlcheck `_normalize_url` oracle verification — complete, 0 mismatches.

### Precise next task
- None pending. Repository fully green with no demonstrated gap. If future work
  is needed, reproduce a concrete gap first (focused failing check,
  fresh-install failure, or behavioral-vs-documented-contract mismatch with an
  actual measurement), apply the smallest safe fix, rerun focused then the full
  gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable
  guard remain out of scope. Do not modify `.github/workflows/**`. Do not
  fabricate work or repeat verification-only sessions as progress.

(End of file)
