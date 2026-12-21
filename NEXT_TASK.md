# Next task

## Status: None pending (Mon Dec 21 2026) - cross-version matrix complete; baseline green

### This session

- Executed the pending next task from HANDOFF_NEXT.md: re-ran the cross-version suite on Python 3.14 with the FTP/SMTP fixes (matrix3-3.14 leg, the only missing leg).
  - `/tmp/ethscan-venv-3.14/bin/python -m pytest -q -p no:cacheprovider` -> **71991 passed, 151 skipped, EXIT=0** (313.23s), logged to /tmp/matrix3-3.14.log.
- Cross-version matrix (matrix3) is now complete and green on Python 3.10–3.14, all EXIT=0:
  - 3.10: 71986 passed, 156 skipped; 3.11–3.14: 71991 passed, 151 skipped each.
- Supported contract `requires-python >=3.10` verified on 3.10–3.14 with the FTP/SMTP fixes.
- Baseline re-verified first-hand (system Python 3.14.4):
  - `git status` -> clean working tree; branch `main` up to date with origin/main.
  - `python -m mypy ethscan/ tests/` -> Success: no issues found in 417 source files.
  - `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
  - `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions; exit 0.
  - Every `oracle_verify_*.py` script (58 total) -> exit 0, "ALL VERIFICATIONS PASSED".

### Next task (for the next agent)

None pending. Repository fully green on Python 3.10–3.14 (71991 passed / 151 skipped / 0 failed on 3.14; 100% branch coverage per prior full gate; mypy/ruff/check_readme/oracle_verify all clean). Resume only if a concrete issue is reported; reproduce it concretely before fixing (per reliability rules 6/8). Do not re-run verification-only sessions as progress, and do not re-probe the closed angles listed below.

### Approaches already tried / ruled out (do not re-probe unchanged)

All prior closed angles stand: formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep nesting, cyclic YAML, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL audit, oracle campaign (offline-verifiable pure helpers), empty-target except intentional oracle/postgresql, cross-version matrix 3.10–3.14 (now complete).

### Constraints honored

- Did not touch `.github/workflows/**`.
- Did not touch the intentional `oracle`/`postgresql` empty-target in-band contract (exit 0, in-band error).
- Did not touch the documented `ethscan/cli.py` unreachable-guard limitation.
- Did not weaken coverage/skips or safety controls; made no source or test changes this session.
- Did not commit manually (controller commits).
