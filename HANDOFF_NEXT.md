# Handoff

## This session (Sat Dec 05 2026 — oracle-verify brute pure formatters)

### What changed
- Added `oracle_verify_brute.py` (new standalone regression script): an independent stdlib-only oracle for the 3 pure, offline formatters in `ethscan.brute` (`format_brute_report_json`, `format_brute_report_markdown`, `format_brute_report_csv`), over a hostile input matrix (~4,200 cases: hostile top-level values, per-entry hostile scalar fields, hostile list fields for `results`/`successful`, formula-injection values in `username`/`password`/`error`, minimal/partial dicts, 2000 randomized reports). Mirrors `oracle_verify_report.py` / `oracle_verify_wifi.py` structure. **No source or test changes.**

### What was actually verified (evidence, this session)
- `python oracle_verify_brute.py` → exit 0, **0 mismatches** ("ALL VERIFICATIONS PASSED", 7314 checks).
- Non-vacuous proof (mutation, reverted via backup restore; `git diff` clean):
  `format_brute_report_markdown` header `"# ethscan Brute Force Report"` → `"# ethscan Brute Report"` ⇒ **exit 1** (oracle detects the change); source restored, oracle green again.
- `python -m ruff check oracle_verify_brute.py` → All checks passed.
- `python -m mypy oracle_verify_brute.py` → Success.
- `python -m pytest tests/test_brute.py -q` → 31 passed.
- Baseline unchanged (additive-only new file): full suite previously 62,568 passed, 151 skipped, 0 failed; `mypy ethscan/ tests/` clean; `ruff check ethscan/ tests/` clean; `python3 check_readme.py` → 54/54, exit 0.
- `git status` → only new `oracle_verify_brute.py` (untracked); no source/test diff.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules requiring network I/O are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- Carried over from prior sessions: formatter crash hunt (0 CSV-only crashes repo-wide), mixed-type-key `sorted(...)` audit (no remaining gap), `mac` case handling (no bug), binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track, CSV formula-injection sweep, fresh-install reproducibility, per-key hostile sweep batches (0 crashes).

## Precise next task
- **None pending.** Repository fully green with no demonstrated gap (62,568 passed, 100% coverage, mypy/ruff/README clean). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Natural oracle follow-ups (only if a concrete gap is reproduced): pure-formatter modules still lacking an `oracle_verify_*.py` script — `ethscan.fuzz`, `ethscan.smb`, `ethscan.subtake`, `ethscan.s3`, `ethscan.ldap` formatters. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate work or repeat verification-only sessions as progress.

(End of file - total 44 lines)
