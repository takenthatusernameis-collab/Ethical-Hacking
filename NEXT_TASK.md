# Next task — restore 100% branch coverage (dnssec TCP fallback)

## Why

Full-suite coverage is stuck at 99%: `ethscan/dnssec.py:536` and `:577` (TCP fallback
when a UDP reply has the TC flag 0x0200) are unhit, plus 7 partial branches. This
predates the oracle `check_port` type-guard change (no `ethscan` files were touched
by that change). The mutation-proof regression test
(`tests/test_oracle_verify_target.py:1253`) is complete and verified.

## Task

Add pytest tests that exercise the dnssec TCP fallback path so branch coverage
returns to 100%:

- Cover `ethscan/dnssec.py:536` and `:577` in `_query_dnspython` / `_query_ds_dnspython`
  (UDP reply with TC flag 0x0200 → TCP fallback).
- Cover the 7 remaining partial branches reported by the coverage run.

Do not modify `ethscan/dnssec.py` source unless a test genuinely requires it; prefer
adding tests. Do not attribute the coverage gap to the check_port change.

## Verify

1. `pytest tests/test_oracle_verify_target.py -q` → all pass (regression test intact).
2. `pytest -q` → 0 failed (full suite ~8 min).
3. Coverage report → 100% branches on `ethscan/dnssec.py` (TC-fallback lines hit).
4. `python -m mypy ethscan/ tests/` → Success.
5. `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → passed.
6. `python check_readme.py` → 0 drift.
7. `python oracle_verify_target.py` → exit 0.

## Constraints

- Do not modify `.github/workflows/**`; do not commit manually (controller commits);
- leave the tree with only intended changes; keep ruff-clean and the standalone exit
  contract (0 OK / 1 mismatch).
