# Next task — incremental `disallow_untyped_defs` migration for `tests/` (one file at a time)

## State
- HEAD `07b6cce` == origin/main; working tree clean. `tests/test_target.py` (5 → 0) committed in `07b6cce`; `tests/test_vuln_branch_gaps.py` (6 → 0) committed prior; `tests/test_smtp_hostile_sweep.py` (7 → 0) and `tests/test_brute_run_property.py` (7 → 0) fixed this session (annotations only).
- Baseline green at start of this session: `pytest -q` → 75321 passed, 147 skipped, 0 failed; `mypy ethscan/ tests/` → clean (435 files); `ruff check ethscan/ tests/` → clean; `check_readme.py` → 54/54, 0 drift.
- `tests/test_brute_run_property.py` cleared (7 → 0 `--disallow-untyped-defs` errors): added `Literal` import; annotated `_RecorderExecutor.__init__`, `submit`, `__enter__`, `__exit__(...) -> Literal[False]`, `shutdown`; annotated `_mock_attempt(host, port, username, password, timeout) -> dict[str, object]`; annotated `_run(max_workers: object) -> dict[str, object]`. Diff: `tests/test_brute_run_property.py` (+22/-11 approx).
- Verified this session: `mypy --disallow-untyped-defs tests/test_brute_run_property.py` → Success; ruff → passed; pytest test_brute_run_property.py → 32 passed; full gate (mypy ethscan/ tests/, ruff, check_readme.py, full pytest 75321 passed/147 skipped/0 failed) all green.

## Task
- Continue the incremental `disallow_untyped_defs` migration for `tests/` one file at a time, starting with the next-smallest file: `tests/test_ftp_hostile_sweep.py` (7 errors per prior scan — reproduce first).
- Reproduce each target first: `python -m mypy --disallow-untyped-defs tests/<file>`. Fix minimally (annotations only), then re-run focused + full gate.

## Reproduction evidence (next target)
- `python -m mypy --disallow-untyped-defs tests/test_ftp_hostile_sweep.py` → reproduce; expected ~7 `[no-untyped-def]` errors (confirm before fixing).

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Never enable `disallow_untyped_defs` globally in one step.
- Pitfall: annotating a shared oracle/helper with `str` when callers pass `IPv4Address`/`IPv6Address` reintroduces `arg-type` errors — annotate the actual call types.
- Pitfall: `__exit__` that always returns `False` needs `-> Literal[False]` (mypy `exit-return`), not `-> bool`; self-referential class annotations need a string forward ref (`-> "FakeResponse"`) to avoid ruff F821.

## Approaches already tried / ruled out
- The seven files named in the prior handoff were reproduced and found already clean (0 errors) — no fix needed there.
- `tests/test_target.py`, `tests/test_vuln_branch_gaps.py`, and `tests/test_smtp_hostile_sweep.py` cleared this cycle.
