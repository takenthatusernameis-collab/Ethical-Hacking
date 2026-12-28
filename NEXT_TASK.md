# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `50f906a` on `main`; controller handles commits. This session's 5 modified test files and these handoff docs are left uncommitted for the controller.
- Prior batches committed up to `436bdf5` (test_mac.py, test_memcached.py, test_oracle.py, test_stale.py annotations) and `0f5ed95` (test_cert.py, test_headers.py, test_mysql.py, test_report.py).
- This session completed 5 files (197 errors): `test_brute.py` (36), `test_vuln.py` (36), `test_ssh.py` (38), `test_ftp.py` (43), `test_ldap.py` (44). Annotations only, no behavior changes.
- Full gate re-verified green after the batch: coverage pytest 75321 passed / 147 skipped / 0 failed; coverage TOTAL 100%; mypy ethscan/ tests/ clean (435 files); ruff all passed; check_readme exit 0, no drift.

## One precise next task
- Continue the same batch with the next five smallest regular test files, one file per edit:
  - `tests/test_tls.py` (44)
  - `tests/test_subdomains.py` (49)
  - `tests/test_netbios.py` (50)
  - `tests/test_fileio.py` (53)
  - `tests/test_ssl.py` (53)
- Cheap alternatives first if desired: the thin `tests/test_oracle_verify_*.py` shims (1–7 errors each).
- For each: reproduce with `python -m mypy --no-incremental --disallow-untyped-defs <file>` first, fix only missing annotations (no behavior changes), then `python -m ruff check <file>` and focused pytest. After the five, rerun the full gate (coverage pytest, global mypy, ruff, check_readme).
- Optional after the batch: add per-module mypy overrides (or a documented gate invocation); do not enable `disallow_untyped_defs` globally in one step.

## Constraints / known limitations
- No source/behavior change; annotations only (plus local variable annotations needed by inference). Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the 5-file batch (197 errors) and re-verified the full gate; no speculative source edits.
- Re-probing closed paths unchanged: rejected.
