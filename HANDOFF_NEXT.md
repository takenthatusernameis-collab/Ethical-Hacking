# Handoff

## This session (Sat Dec 12 2026)
Executed a bounded, evidence-first task found by running the previously unverified root scripts: the standalone `oracle_verify_*.py` scripts had silently rotted for the two modules changed most recently.

## What changed
- `oracle_verify_ftp.py`: oracle regex `(\d+(?:\.\d+){1,2})` → `{0,2}` to match the intentional bare-major contract in `ethscan/ftp.py` (commit `3c3f646`, pinned by `test_assess_ftp_version_bare_major_*`). Added fixed bare cases (vsFTPd 2 old, ProFTPD 1 old, vsFTPd 3 modern, Microsoft FTP 7 modern) and a bare/minor/patch shape choice in the random generator.
- `oracle_verify_smtp.py`: same regex fix to match `ethscan/smtp.py` (commit `568cce2`, pinned by `test_assess_smtp_version_bare_major_*`). Added fixed bare cases (Postfix 2 / Sendmail 8 old, Postfix 3 / Exim 4 modern) and bare templates in the random generator.
- NEW `tests/test_oracle_verify_scripts.py`: parametrized guard running every `oracle_verify_*.py` script (43) as a subprocess and asserting exit 0, plus a discovery-count guard (>= 40). This closes the root cause: only 21 of 43 scripts had a `test_oracle_verify_*` wrapper, so the other 22 were executed by nothing — exactly how ftp/smtp rotted while pytest stayed green.
- No `ethscan/` source changes; behavior of the toolkit is unchanged.

## What was actually verified (evidence)
- Pre-fix repro: all 43 scripts run standalone → 41 pass, `oracle_verify_ftp.py` FAIL (4 mismatches) and `oracle_verify_smtp.py` FAIL (5 mismatches), exit 1 each. Mismatches were control-char injections splitting a dotted version (e.g. `1<ctl>.0.6`), which the new bare-major code reports as version `1` while the stale `{1,2}` oracle reported nothing.
- Post-fix: both scripts exit 0 (`ALL VERIFICATIONS PASSED`).
- Negative test: temporarily reverted the ftp oracle regex to `{1,2}` → guard failed as required (`1 failed`, 151 mismatches now exposed by the bare generator shapes); restored to `{0,2}`.
- `python -m pytest tests/test_oracle_verify_scripts.py -q` → 44 passed in 46.75s (43 scripts + discovery guard).
- `python -m pytest -q` → 70205 passed, 147 skipped, 0 failed in 265.11s (baseline 70161; +44 new tests, no failures).
- `python -m mypy ethscan/ tests/` → Success: no issues in 375 source files (was 374).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_ftp.py oracle_verify_smtp.py` → All checks passed.
- `python3 check_readme.py` → still in sync (54/54).

## Blockers
- None.

## Approaches already tried / ruled out (cumulative)
- Reverting the bare-major assessor behavior: ruled out — it is intentional and pinned by explicit unit + property tests in `3c3f646` (ftp) and `568cce2` (smtp); the root oracle scripts were the stale side.
- Importing the scripts in-process for the guard: ruled out — `oracle_verify_ssl.py` has no `main()`/`__main__` guard and executes 12112 cases at import time (prints + `SystemExit(1)` on mismatch). Subprocess-per-script is uniform for all 43.
- Adding 22 individual `test_oracle_verify_*` wrapper files: not chosen — one parametrized guard covers all current and future scripts; the 21 pre-existing wrappers remain (they test granular helpers).
- snmp bare-major relaxation: ruled out (explicit `test_assess_snmp_version_requires_dotted_version` contract + 80-char lazy gap); do not revisit without evidence-based redesign justification.
- oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard: intentionally out of scope.
- Do not modify `.github/workflows/**`; do not commit manually.

## Next task
None pending. Repository is fully green, including all 43 root oracle scripts now executed by pytest. The README descriptive-claim audit (prior session) remains complete with zero drift. Per the standing constraints, only start a new assessor-semantics change with a reproduced concrete gap (input → wrong output) first — do not re-probe closed assessors speculatively. Known cosmetic quirk, not a task: `oracle_verify_ssl.py` still verifies at import time; the guard runs it as a subprocess so this is harmless — only refactor it if a task explicitly needs in-process import of that script.
