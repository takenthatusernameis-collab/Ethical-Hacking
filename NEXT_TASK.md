# Next task

## This session (Sun Dec 06 2026 — no code change; all five gates re-verified first-hand; 3 fresh bug candidates investigated and CLEARED)

### What changed
- No source/test changes (a change would be speculative/fabrication; all gates green first-hand and every candidate is intentional). Only these handoff notes were updated to record first-hand evidence and 3 newly-cleared leads.

### Verified first-hand (evidence, this session)
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files
- `python3 check_readme.py` → 54 CLI commands, 0 drift both directions, exit 0
- `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed, EXIT:0
- `python -m pytest -q --cov=ethscan --cov-report=term-missing` → TOTAL 100% (16318 stmts, 0 missing), 62572 passed / 147 skipped, EXIT:0

### Fresh-angle probes cleared (do NOT repeat without NEW evidence)
- 3 plausible "bugs" found by a read-only hunt, each re-run first-hand and confirmed INTENTIONAL + documented + tested:
  1. `passwords.py:227-240` salted/peppered eval hashes the password (length 64, common False) — codified by `test_passwords.py:348-355` ("Salted 'password' should not be in common list").
  2. `hash.py:464-474` `_infer_algorithm` prefers md5 on 32-char md5/ntlm/md4 tie — documented in code comment + docstring ("disambiguate via --algorithm").
  3. `cidr.py:106-112` IPv6 /127 usable_host_count 1 — cites RFC 4291; `test_cidr.py:166-174` codifies it; README makes no RFC 6164 claim.
- Independent first-hand re-verification of all five gates (ruff/mypy/check_readme/pytest/coverage) — all green, counts match handoff. No gap reproduced.

### Precise next task
- **None pending.** Repo green, no demonstrated gap. Do NOT re-run verification as progress; do NOT re-explore cleared leads (including the 3 above).
- Only act on a CONCRETE, reproduced gap (focused failing check, fresh-install failure, or behavioral evidence vs README/docstring) with a minimal deterministic repro; then smallest safe fix, rerun focused check then fast gates (ruff/mypy/check_readme) and full gate (pytest/coverage). Preserve safety. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate work or make control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.