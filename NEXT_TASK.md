# Next task — mutation-proof control test for the dnssec TCP fallback

## Why

The previous task added mocked tests for the UDP TC-flag (0x0200) → TCP fallback
in `_query_dnskey_dnspython` / `_query_ds_dnspython` (`tests/test_dnssec.py`)
and restored full-suite branch coverage to 100%. The repo's standing pattern is
to mutation-proof new guards/tests (see
`test_standalone_guard_catches_dropped_oracle_guard` in
`tests/test_oracle_verify_target.py:1253`). The new dnssec fallback tests should
be shown non-vacuous: a dropped TCP retry must make them fail.

## Task

1. Add a control + mutation test (or one parametrized test) in
   `tests/test_dnssec.py`:
   - Build the same mocked `dns` used by the success tests:
     `dns.query.udp` returns a response with `flags=0x0200` and an empty answer;
     `dns.query.tcp` returns the DNSKEY/DS record.
   - Control: normal TCP path → assert the TCP-derived key/record is present
     (reuse the success assertions).
   - Mutation: replace `dns.query.tcp` with the UDP TC response (simulating a
     dropped TCP retry) → assert the TCP-derived key/record is absent, i.e. the
     success test's expectations would fail.
   - Cover both `_query_dnskey_dnspython` and `_query_ds_dnspython` (or parametrize).
2. Keep the tests deterministic, ruff-clean, and mypy-clean (annotate locals as
   needed; the file uses `Any`/`cast`).

## Verify

1. `python -m pytest tests/test_dnssec.py -q` → all pass.
2. Mutation check: in a scratch copy (or by monkeypatching `tcp=udp`), confirm
   the success tests fail when the TCP retry is dropped; restore and confirm
   green.
3. Focused: `python -m pytest tests/test_dnssec.py tests/test_dnssec_branch_gaps.py -q`
   → all pass.
4. Full gate with coverage: `python -m coverage run --branch -m pytest -q` →
   0 failed; coverage TOTAL 100% (0 missing/partial). `ethscan/dnssec.py` 100%.
5. `python -m mypy ethscan/ tests/` → Success.
6. `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` →
   All checks passed.
7. `python check_readme.py` → 54 commands, 0 drift.
8. `python oracle_verify_target.py` → exit 0.

## Constraints

- Do not modify `.github/workflows/**`; do not commit manually (controller commits).
- Leave the tree with only intended changes; keep ruff-clean and the standalone
  exit contract (0 OK / 1 mismatch).
- No `ethscan/` source changes are expected; if a source change seems required,
  stop and report rather than weakening the fallback.
