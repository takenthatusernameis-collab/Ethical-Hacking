# Next task

## This session (Sun Dec 06 2026 — no code change; no demonstrable gap)

### What changed
- No source/test changes (a change would be fabrication; all gates green first-hand). Only these handoff notes were updated.

### Verified first-hand (evidence, this session)
- `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `python3 check_readme.py` → 54 CLI commands, 0 drift both directions, exit 0
- `python -m coverage run -m pytest` + report → TOTAL 100% (16318 stmts, 0 missing)
- `git status` → clean (only gitignored `.coverage` touched)

### New finding (do not repeat)
- `ethscan.netbios` explored as an oracle-campaign gap: pure RFC 1001/1002 helpers are correct (0 mismatches over 20k independent-oracle round-trips) and already covered by `tests/test_netbios_encoding_property.py`. Do not add a redundant netbios oracle.

### Precise next task
- **None pending.** Repo fully green, no demonstrated gap. Do NOT re-run verification as progress; do NOT re-explore netbios.
- Only act on a CONCRETE, reproduced gap (focused failing check, fresh-install failure, or behavioral evidence vs README/docstring) with a minimal deterministic repro; then smallest safe fix, rerun focused check then full gate (pytest/coverage/mypy/ruff/check_readme). Preserve safety. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate work or make control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.