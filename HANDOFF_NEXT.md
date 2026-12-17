# Handoff

## Session (Thu Dec 17 2026): completion `--prog-name` leading-hyphen fix + regression tests

### Completed work
- **Defect (reproduced pre-fix):** `_validate_prog_name` accepted a program name beginning with `-`. `ethscan completion bash --install --prog-name=-foo` exited 0, appended the RC source line, and wrote a script containing `complete -o nosort -F __foo_completion -foo`; sourcing that "installed" script failed in bash with `complete: o: invalid option name` (rc 2). `--prog-name=--bar` failed similarly (`complete: --: invalid option`). Valid names (`my-tool`, `my.tool`, `/opt/my-tool`) still generated sourceable scripts, so the bug was specific to the leading hyphen.
- **Fix (validation-only, smallest change):** `ethscan/completion.py:_validate_prog_name` now rejects any name beginning with `-` (shared by generate/run/install/uninstall), with an updated docstring and error message. No output-format, RC-write, or file-permission behavior changed.
- **Tests:** added `-foo`/`--bar` to the shared `_INVALID_PROG_NAMES` matrix (covers generate/run API rejection) and a CLI regression test `test_completion_install_rejects_leading_hyphen_prog_name` asserting exit 2, the error text, and that no `.ethscan_complete.bash`/`.bashrc` is written.

### What was actually verified (first-hand)
- Pre-fix repro: install rc=0, RC appended, generated script sourced rc=2 (`complete: o: invalid option name`); `--bar` rc=2 on source.
- Post-fix: install rc=2, fake HOME empty (no script/RC), error names the leading-hyphen rule; valid names still generate and source cleanly; `-`, `---`, `--bar`, `-foo` all rc=2.
- Focused: `tests/test_completion.py` -> 146 passed; new/related prog-name selection -> 54 passed; ruff and mypy clean on both changed files.
- Full gate: `coverage run --branch --source=ethscan -m pytest -q` -> 71632 passed, 147 skipped, 0 failed (baseline 71627; +5); TOTAL 100% (16763 stmts, 6368 branches, 0 missing), `ethscan/completion.py` 100% (175/175); `mypy ethscan/ tests/` clean (383 files); `ruff check ethscan/ tests/ check_readme.py` clean; `check_readme.py` 54 commands, 0 drift; `oracle_verify_completion.py` 36948 checks pass; `git diff --check` clean.
- Diff (uncommitted; controller commits): `ethscan/completion.py` (validation only), `tests/test_completion.py` (invalid-name matrix + 1 CLI regression test).

### What remains unresolved
- None for this fix. zsh/fish are not installed in this env, so only bash was source-checked; the leading-hyphen rejection is shell-agnostic (shared validator). Out of scope per contract: `oracle`/`postgresql` empty-target in-band exit 0 and `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- Quoting/escaping the prog name in the generated script instead of rejecting: rejected — click owns the `complete` line and post-processing is click-version-fragile; a leading-dash command name is not a real executable name.
- Rejecting all hyphens: rejected — would break normal hyphenated names (`my-tool`); only the leading position is the bash `complete` option ambiguity.
- Re-probing wheel/editable/extras/sdist unchanged: ruled out (already evidenced; this change is in a covered module and the full gate is green).

### Next task
- Optional bounded verification: build the sdist from a `/tmp` copy, install into a clean venv, and confirm the shipped `ethscan` rejects `--prog-name=-foo` (exit 2, no files) while valid names still generate/source. If green, no code change. Otherwise none pending — repository is green at 100% coverage; do not fabricate work. If a fresh gap is found, reproduce it first, apply the smallest fix for one module, mirror affected `oracle_verify_*.py`, add unit (+CLI) tests, and rerun the full gate (coverage/mypy/ruff/check_readme). Do not modify `.github/workflows/**`; do not commit manually (controller commits). Preserve the out-of-scope `oracle`/`postgresql` empty-target contract and the `ethscan/cli.py:4318` unreachable guard.

## Session (Thu Dec 17 2026): close the last coverage gap in `ethscan/dns.py` (100% coverage gate)

### Completed work
- Identified the last untested defensive branch: `ethscan/dns.py:178-181` (`int(workers)` fallback raising `TypeError`/`ValueError`/`OverflowError` -> `workers = 1`) was uncovered (dns.py was at 99%).
- Added `test_run_dns_invalid_workers_falls_back_to_one` in `tests/test_dns.py`: calls `run_dns` with `workers=float("inf")` (cast to `Any` since the parameter is typed `int`), which triggers `OverflowError` in `int(workers)` and exercises the `workers = 1` fallback. Verifies sequential order is preserved.
- `ethscan/smb.py` confirmed 100% (its two gaps from session 167 were already closed).

### Verification (first-hand)
- `python -m pytest tests/test_dns.py ... --cov=ethscan.dns` -> dns.py 100% (151/151).
- `python -m pytest tests/test_smb.py ... --cov=ethscan.smb` -> smb.py 100% (498/498).
- Full suite: `python -m pytest -q` -> 71627 passed, 147 skipped, 0 failed.
- Full coverage: `python -m pytest --cov=ethscan` -> 100% (16763 statements, 0 missing) across all 61 modules; `fail_under=100` gate reached.
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 383 source files.
- `python -m ruff check ethscan/ tests/` -> All checks passed.
- `python -m pytest tests/test_coverage_config_gate.py -q` -> 4 passed.
- `git status` clean; working tree contains only the new test in `tests/test_dns.py`.

### What remains unresolved
- None. Pre-existing/harmless (out of scope per prior contract): `oracle`/`postgresql` empty-target in-band exit 0 and `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- None new; the coverage gap was reproduced first (coverage report showed missing lines 180-181) then fixed with a single focused test.

### Next task
- None pending. Repository fully green at 100% coverage. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.

## Session (Thu Dec 17 2026): MySQL HandshakeV10 part-2 fixed-length/NUL fix (committed at HEAD e7111d9) + protocol-parser audit (clean)

### Completed work
- `ethscan/mysql.py:_parse_handshake` fixed-length `MAX(13, len - 8)` part-2 field bug fixed (committed in `e7111d9` along with `tests/test_mysql.py`, `tests/test_mysql_handshake_property.py`). No uncommitted changes remain (`git status` clean, branch up to date with origin/main).
- Parser audit (this session's task): `ethscan/mongodb.py:_parse_buildinfo_response`, `ethscan/smb.py:_parse_smb_response`/`_parse_smb2_response`, `ethscan/ldap.py:_parse_ldap_response`/`_parse_attribute`, `ethscan/mssql.py:_parse_prelogin_response`.
  - Grep for the NUL-split pattern (`find`/`split`/`index`/`partition` on `b"\x00"`) across `ethscan/`: only already-fixed `mysql.py` and out-of-scope `postgresql.py`. None of the four in-scope parsers split a fixed-length field at the first NUL; all read length-prefixed/fixed-width fields with bounds checks.
  - Internal-NUL preservation confirmed for all four (mongodb BSON string value, smb1 8-byte challenge, ldap octet-string attribute value, mssql INSTINST instance name).
  - Hostile random-byte + truncation fuzz: 0 crashes, 0 shape violations.
  - Focused property tests: 10160 passed. `oracle_verify_mssql.py`: exit 0, all verifications passed.
  - **Result: no reproduced mismatch; no source or test changes made; baseline left intact** (reliability rules 6/8 — no fabrication of work).

### Verification (first-hand)
- Focused: `test_mongodb_buildinfo_property.py test_smb_response_property.py test_ldap_ber_property.py test_ldap_response_property.py test_mssql_prelogin_property.py test_mssql_prelogin_request_property.py` -> 10160 passed.
- `oracle_verify_mssql.py` -> ALL VERIFICATIONS PASSED (exit 0).
- Hostile/truncated fuzz probe -> 0 crashes / 0 mismatches; internal-NUL preservation confirmed.
- `git status` clean; `git diff --check` clean.

### What remains unresolved
- None for this audit. Pre-existing/harmless (out of scope per prior contract): `oracle`/`postgresql` empty-target in-band exit 0 and `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- NUL-split hunt via grep: negative. Speculative hardening of length-prefixed fields: ruled out (no reproduced mismatch).

### Next task
- None pending. Repository fully green. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.

(End of file)

### Session (Thu Dec 17 2026): fresh-environment baseline re-verification (no work pending)

### Completed work
- No prior agent assignment; HANDOFF_NEXT/NEXT_TASK both reported "None pending". Inspected the repository: working tree clean, branch up to date with origin/main, ethscan imports under Python 3.14.4.
- Re-confirmed the full baseline first-hand in this environment:
  - `python -m pytest -q` -> 71627 passed, 147 skipped, 0 failed (~400s).
  - `python -m pytest --cov=ethscan --cov-branch` -> 100% (16763 statements, 6368 branches, 0 missing); `fail_under=100` gate reached.
  - `python -m mypy ethscan/ tests/` -> Success: no issues found in 383 source files.
  - `python -m ruff check ethscan/ tests/` -> All checks passed.
  - `python3 check_readme.py` -> 54/54, README and CLI in sync.
  - All 44 `oracle_verify_*.py` scripts -> exit 0 (independent spec oracles agree with code).
- No TODO/FIXME markers in `ethscan/`; no uncovered line or branch; no type/lint errors; no README drift.
- The 11 modules lacking `oracle_verify_*` scripts (cli, main, dns, resolve, fuzz, s3, smb, postgresql, subdomains, subtake, trace) are all network-facing, so the offline hostile-matrix oracle pattern does not apply — not a fixable gap; no oracle script added.
- Per reliability rules 6/8 (no fabrication of work): no source or test changes made; no speculative fix invented for a non-existent gap.

### What remains unresolved
- None in scope. Out of scope (preserved): `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- Oracle_verify gap for the 11 network-facing modules: ruled out (pattern requires pure, offline-testable helpers; these all do network I/O, so a script would be flaky, not a genuine gap).

### Next task
- None pending. Repository fully green at 100% statement + branch coverage. If future work is needed, pick a single bounded, verifiable improvement, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not modify `.github/workflows/**`. Do not touch the out-of-scope `oracle`/`postgresql` empty-target contract or `cli.py:4318` guard.

# Session (Thu Dec 17 2026): baseline re-verification (no work pending)

### Completed work
- No prior agent assignment; HANDOFF_NEXT/NEXT_TASK both reported "None pending". Inspected the repository: working tree clean, branch up to date with origin/main, ethscan imports under Python 3.14.4.
- Confirmed the only remaining items are explicitly out of scope: `oracle.py:369` and `postgresql.py:328` swallow `TargetSpecError` into in-band error dicts (documented exit-0 contract — intentionally preserved); `ethscan/cli.py:4318` unreachable guard (out of scope per prior contract).
- Per reliability rules 6/8 (no fabrication of work): no source or test changes made; no speculative fix invented for a non-existent gap.

### Verification (first-hand, this session)
- `python -m pytest -q` -> 71627 passed, 147 skipped, 0 failed (baseline matches prior handoff).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 383 source files.
- `python -m ruff check ethscan/ tests/` -> All checks passed.
- `git status` clean; `git diff --check` clean.

### What remains unresolved
- None in scope. Out of scope (preserved): `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- None; no gap reproduced, so no fix attempted.

### Next task
- None pending. Repository fully green. If future work is needed, pick a single bounded, verifiable improvement, reproduce a concrete gap first, apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not modify `.github/workflows/**`. Do not touch the out-of-scope `oracle`/`postgresql` empty-target contract or `cli.py:4318` guard.

# Session (Thu Dec 17 2026): sdist/clean-venv end-to-end verification of completion `--prog-name` leading-hyphen fix (no code change)

### Completed work
- No prior agent assignment; baseline re-verified green: `python -m pytest -q` -> 71632 passed, 147 skipped, 0 failed (~400s); `python -m mypy ethscan/ tests/` -> Success: no issues found in 383 source files; `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed; `python3 check_readme.py` -> 54/54, README and CLI in sync.
- Executed the optional bounded verification from NEXT_TASK.md: built `ethscan-0.1.0.tar.gz` sdist from a clean `/tmp` copy (no `.git`/caches/egg-info), created a clean venv, installed the sdist offline (`--no-build-isolation` with locally cached setuptools/wheel/packaging/click/pyyaml), and ran the shipped `ethscan` CLI against it.

### What was actually verified (first-hand)
- Shipped sdist artifact (not just the dev checkout): `ethscan completion bash --install --prog-name=-foo` -> exit 2, error names the leading-hyphen rule, no `.ethscan_complete.bash`/`.bashrc` written (fake HOME); `--prog-name=--bar` -> exit 2, no files; `--prog-name=my-tool` -> exit 0, wrote `.bashrc` + `.ethscan_complete.bash`; the generated script sources cleanly in bash (rc=0, `complete -o nosort -F _my_tool_completion my-tool`). Fix survives packaging/installation; no code change needed.

### What remains unresolved
- None. Out of scope (preserved): `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- None new; end-to-end packaging check is green, so no fix is needed.

### Next task
- None pending. Repository fully green (71632 passed / 147 skipped / 0 failed; 100% statement + branch coverage; mypy clean; ruff clean; README in sync). Do not fabricate work. If future work is needed, pick a single bounded, verifiable improvement, reproduce a concrete gap first, apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not modify `.github/workflows/**`. Do not touch the out-of-scope `oracle`/`postgresql` empty-target contract or `cli.py:4318` guard.
