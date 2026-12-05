# Next task

## This session (Sat Dec 05 2026 — oracle-verify wifi pure parser)

### What changed
- Added `oracle_verify_wifi.py` (new standalone regression script): independent
  stdlib-only oracle for the pure, offline parser
  `ethscan.wifi._parse_proc_net_wireless` over a hostile `/proc/net/wireless`
  file-content matrix (~4,000 randomized + ~90 hand-built cases). **No source or
  test changes.**

### Verified first-hand (evidence)
- `python oracle_verify_wifi.py` → exit 0, 0 mismatches ("ALL VERIFICATIONS PASSED").
- Non-vacuous (mutation `rstrip(":")` removed ⇒ 79 mismatches, exit 1; source restored,
  `git diff` clean; oracle green again).
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_wifi.py` → All checks passed.
- `mypy ethscan/ tests/` → Success (364 files); `mypy oracle_verify_wifi.py` → Success.
- `pytest tests/test_wifi.py -q` → 51 passed.
- `coverage run --branch --source=ethscan -m pytest -q` → 62,568 passed, 151 skipped,
  0 failed; TOTAL 100% (16,318 stmts, 6,190 branches, 0 missing).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → only new `oracle_verify_wifi.py` (untracked); no source/test diff.

### Precise next task
- **None pending.** Repository fully green with no demonstrated gap. If future work is
  needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or
  behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused
  then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Natural
  oracle follow-ups (only if a concrete gap is reproduced): pure-formatter modules still
  lacking an `oracle_verify_*.py` script — `ethscan.brute`, `ethscan.fuzz`, `ethscan.smb`,
  `ethscan.subtake`, `ethscan.s3`, `ethscan.ldap` formatters. `oracle`/`postgresql`
  empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of
  scope. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate
  work or repeat verification-only sessions as progress.

(End of file - total 31 lines)