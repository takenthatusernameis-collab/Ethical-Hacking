# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `9b48a44` on `main`; controller handles commits. This session's 5 modified test files and these handoff docs are left uncommitted for the controller.
- This session completed 5 files (~305 errors): test_snmp.py (54), test_completion.py (59), test_cli_unreachable_sweep.py (60), test_protocol_hostile_sweep.py (67), test_dns.py (10). Annotations only, no behavior changes.
- All 5 files: mypy Success, ruff passed, focused pytest 662 passed.
- Full mypy ethscan/ tests/: 2744 errors in 32 files remaining (down from 3049 in 37).
- Full ruff check: All checks passed.
- check_readme.py: no drift, exit 0.

## One precise next task
- Continue the same batch with the next five smallest regular test files, one file per edit:
  - tests/test_whois.py (67)
  - tests/test_smb.py (70)
  - tests/test_dnsbrute.py (71)
  - tests/test_s3.py (71)
  - tests/test_cve.py (74)
- For each: reproduce with `python -m mypy --no-incremental --disallow-untyped-defs <file>` first, fix only missing annotations (no behavior changes; use `Any` for fixtures/mocks), then `python -m ruff check <file>` and focused pytest. After the five, rerun the full gate (coverage pytest, global mypy, ruff, check_readme).
- Annotation script at /home/runner/work/_temp/kilo-tmp/annotate_tests.py handles most defs; hand-add var annotations where mypy reports `var-annotated` (e.g. `self.nameservers: list[Any] = []`).
- Optional after the batch: add per-module mypy overrides; do not enable `disallow_untyped_defs` globally in one step.

## Constraints / known limitations
- No source/behavior change; annotations only (plus local variable annotations needed by inference). Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- `oracle`/`postgresql` empty-target handling (exit 0, in-band per contract) and `ethscan/cli.py:4318` unreachable defensive guard remain intentionally out of scope. PBKDF2+NTLM remains intentionally unsupported.

## Approaches already tried / ruled out
- All prior closed angles stand; no functional gap reproduced. This session completed the 5-file batch (~305 errors) and re-verified focused gate; no speculative source edits.
- Re-probing closed paths unchanged: rejected.
