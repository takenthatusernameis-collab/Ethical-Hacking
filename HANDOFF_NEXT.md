# Handoff — mutation-proof test for oracle check_port guard COMPLETE

- Branch `main`; HEAD `b4ca4bc`; working tree clean (controller commits only).
- The assigned task from the previous session is DONE and verified first-hand this session:
  `test_standalone_guard_catches_dropped_oracle_guard` exists at
  `tests/test_oracle_verify_target.py:1253` (control call + monkeypatched dropped guard → 4 mismatches,
  all expected `TargetSpecError`).

## Verified this session

- `pytest tests/test_oracle_verify_target.py -q` → 38 passed (includes the new regression test).
- `python oracle_verify_target.py` → exit 0, `=== ALL VERIFICATIONS PASSED ===`.
- MUTATION PROOF: temp copy of `oracle_verify_target.py` with the oracle guard
  (`raise TargetSpecError(...)` → `return None`) → standalone exits 1 with
  `FAIL: 4 mismatches` under `oracle_check_port_type_guard`; clean copy exits 0.
- `python -m ruff check tests/test_oracle_verify_target.py oracle_verify_target.py check_readme.py` → passed.
- `python check_readme.py` → 54 commands, no drift.
- Prior full-suite verification (from previous session): `pytest -q` → 75236 passed,
  159 skipped, 0 failed; `python -m mypy ethscan/ tests/` → Success (433 files).

## Remaining (pre-existing, unrelated to this task)

- Full-suite branch coverage is 99%, not 100%: `ethscan/dnssec.py:536` and `:577`
  (TCP fallback when a UDP reply has the TC flag 0x0200) are unhit, plus 7 partial
  branches. This predates the check_port change (no `ethscan` files were modified).
- Separate next task: add dnssec TC-fallback tests for `_query_dnspython` /
  `_query_ds_dnspython` and the partial branches to restore 100% branch coverage.
  Do not attribute coverage gaps to the check_port change.

## Constraints

- Do not modify `.github/workflows/**`; do not commit manually (controller commits);
- leave the tree with only intended changes; keep ruff-clean and the standalone exit
  contract (0 OK / 1 mismatch).
