# Next task

## This session (Sat Dec 05 2026 — oracle-verify brute pure formatters)

### What changed
- Added `oracle_verify_brute.py` (new standalone regression script): independent
  stdlib-only oracle for the 3 pure, offline formatters in `ethscan.brute`
  (`format_brute_report_json/markdown/csv`) over a hostile input matrix
  (~4,200 randomized + hand-built cases). **No source or test changes.**

### Verified first-hand (evidence)
- `python oracle_verify_brute.py` → exit 0, 0 mismatches ("ALL VERIFICATIONS PASSED", 7314 checks).
- Non-vacuous (mutation of the markdown header ⇒ exit 1; source restored,
  `git diff` clean; oracle green again).
- `ruff check oracle_verify_brute.py` → All checks passed.
- `mypy oracle_verify_brute.py` → Success.
- `pytest tests/test_brute.py -q` → 31 passed.
- Baseline unchanged (additive-only new file): full suite previously
  62,568 passed, 151 skipped, 0 failed; mypy/ruff/README clean.
- `git status` → only new `oracle_verify_brute.py` (untracked); no source/test diff.

### Precise next task
- **None pending.** Repository fully green with no demonstrated gap. If future work is
  needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or
  behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused
  then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Natural
  oracle follow-ups (only if a concrete gap is reproduced): pure-formatter modules still
  lacking an `oracle_verify_*.py` script — `ethscan.fuzz`, `ethscan.smb`,
  `ethscan.subtake`, `ethscan.s3`, `ethscan.ldap` formatters. `oracle`/`postgresql`
  empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of
  scope. Do not commit manually. Do not fabricate work or repeat
  verification-only sessions as progress.

(End of file - total 31 lines)
