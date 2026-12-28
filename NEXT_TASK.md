# Next task — continue the incremental `disallow_untyped_defs` test batch (2026-12-28)

## State
- HEAD `4c8867e` on `main`; working tree has `tests/test_dnssec.py` modified (uncommitted; controller commits).
- test_dnssec.py: 150 `no-untyped-def` errors -> 0 via annotate_tests.py (322 insertions, annotations only, no behavior change).
  - `python -m mypy --disallow-untyped-defs tests/test_dnssec.py` → Success.
  - `python -m ruff check tests/test_dnssec.py` → All checks passed.
  - `python -m pytest tests/test_dnssec.py -q` → 148 passed.

## One precise next task
- Continue to test_osdetect.py (191 errors): reproduce with `python -m mypy --disallow-untyped-defs tests/test_osdetect.py`, fix annotations only (annotate_tests.py + hand-add any var annotations mypy reports), then `python -m ruff check tests/test_osdetect.py` and focused pytest.
- test_ping.py (161) is blocked by the pre-existing Python 3.14 `socket.timeout` read-only-descriptor failure — skip it. test_cli.py (1279) is too large for one session. test_config.py/test_smtp.py are already clean (their quoted counts were stale).
- Do not enable `disallow-untyped_defs` globally in one step (~1600 errors / 3 files remain; test_cli.py dominates).

(End of file - total 21 lines)
