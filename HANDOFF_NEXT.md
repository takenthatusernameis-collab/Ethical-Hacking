# Handoff

## This session (Sat Dec 05 2026 — oracle-verify wifi pure parser)

### What changed
- Added `oracle_verify_wifi.py` (new standalone regression script): an independent
  stdlib-only oracle for the pure, offline parser
  `ethscan.wifi._parse_proc_net_wireless`, over a hostile matrix of
  `/proc/net/wireless` file contents (~4,000 randomized + ~90 hand-built cases:
  empty/header-only/short files, <9-field lines, non-numeric fields, float/int edge
  forms `45.`/`.5`/`1e3`/`nan`/`inf`, interface-name shapes, control chars, NUL and
  non-UTF8 bytes, unicode, very long lines, CRLF, missing file). Mirrors
  `oracle_verify_urlcheck.py` / `oracle_verify_report.py` structure. **No source or
  test changes.**

### What was actually verified (evidence, this session)
- `python oracle_verify_wifi.py` → exit 0, **0 mismatches** ("ALL VERIFICATIONS PASSED").
- Non-vacuous proof (mutation, reverted via backup restore; `git diff` clean):
  `iface = parts[0].rstrip(":")` → `iface = parts[0]` ⇒ **79 mismatches, oracle exit 1**;
  source restored, oracle green again.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_wifi.py` → All checks passed.
- `python -m mypy ethscan/ tests/` → Success (364 files); `mypy oracle_verify_wifi.py` → Success.
- `python -m pytest tests/test_wifi.py -q` → 51 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` → **62,568 passed, 151 skipped, 0 failed**;
  **TOTAL 100% (16,318 stmts, 6,190 branches, 0 missing)** — baseline unchanged.
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → only new `oracle_verify_wifi.py` (untracked); no source/test diff.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules requiring network I/O (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`) are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- Formatter crash hunt: a differential fuzzer over ALL `format_*_report_{csv,json,markdown}`
  helpers (hostile dicts, ~500 random + hand-built) found **0 CSV-only crashes** repo-wide.
- Mixed-type-key `sorted(...)` crash class (the config bug): audited every `sorted()` on
  dict items — `jwt`/`memcached`/`postgresql` use `key=str`; `ldap` normalizes keys via
  `_normalize_root_dse`; `config` already fixed. No remaining gap.
- `mac._is_mac_address`/`_normalize_mac_for_api`: `_HEX_DIGITS` includes uppercase A-F, so
  case-preserving `_strip_mac_port` input is handled; no bug.
- Prior sessions exhausted: binary-parser fuzz, version-threshold audit, CLI doc drift,
  property-test track, CSV formula-injection sweep, fresh-install reproducibility.

## Precise next task
- **None pending.** Repository fully green with no demonstrated gap (62,568 passed, 100%
  coverage, mypy/ruff/README clean). If future work is needed, reproduce a concrete gap
  first (focused failing check, fresh-install failure, or behavioral evidence vs documented
  contract), apply the smallest safe fix, rerun focused then the full gate
  (pytest/coverage/mypy/ruff/check_readme), preserve safety. Natural oracle follow-ups (only
  if a concrete gap is reproduced): pure-formatter modules still lacking an
  `oracle_verify_*.py` script — `ethscan.brute`, `ethscan.fuzz`, `ethscan.smb`,
  `ethscan.subtake`, `ethscan.s3`, `ethscan.ldap` formatters. `oracle`/`postgresql`
  empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of
  scope. Do not modify `.github/workflows/**`. Do not fabricate work or repeat
  verification-only sessions as progress.

(End of file - total 44 lines)