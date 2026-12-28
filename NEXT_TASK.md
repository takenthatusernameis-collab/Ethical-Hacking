# Next task — incremental `disallow_untyped_defs` migration for `tests/` (one file at a time)

## State
- Working tree has `tests/test_target.py` annotation changes (5 → 0 `--disallow-untyped-defs` errors) plus this NEXT_TASK.md update (NOT committed — controller commits). Prior handoff-named seven files are already 0 errors.
- Baseline green at start of session: `pytest -q` → 75321 passed, 147 skipped, 0 failed; `mypy ethscan/ tests/` → clean (435 files); `ruff check ethscan/ tests/` → clean; `check_readme.py` → 54/54, 0 drift.
- `tests/test_target.py` cleared (5 errors → 0): annotations only — `monkeypatch: pytest.MonkeyPatch`, `-> None` on `FakeResponse.__init__`, `-> "FakeResponse"` string forward ref on `__enter__` (avoids ruff F821 self-reference false positive), `-> Literal[False]` on `__exit__` (mypy `exit-return`), `fake_urlopen(request: Any, timeout: float | None = None) -> FakeResponse`; added `Literal` import.
- Verified: `mypy --disallow-untyped-defs tests/test_target.py` → Success; ruff → passed; pytest test_target.py → 386 passed; full gate (mypy ethscan/ tests/, ruff, check_readme.py, full pytest 75321 passed/147 skipped/0 failed) all green.

## Task
- Continue the incremental `disallow_untyped_defs` migration for `tests/` one file at a time, starting with the next-smallest file: `tests/test_vuln_branch_gaps.py` (6 errors, reproduced below).
- Reproduce each target first: `python -m mypy --disallow-untyped-defs tests/<file>`. Fix minimally (annotations only), then re-run focused + full gate.

## Reproduction evidence (next target)
- `python -m mypy --disallow-untyped-defs tests/test_vuln_branch_gaps.py` → 6 errors:
  - `tests/test_vuln_branch_gaps.py:75`: missing type annotation for one or more parameters [no-untyped-def]
  - `tests/test_vuln_branch_gaps.py:81`: missing return type annotation [no-untyped-def]
  - (4 more at related lines — see full mypy output)

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Never enable `disallow_untyped_defs` globally in one step.
- Pitfall: annotating a shared oracle/helper with `str` when callers pass `IPv4Address`/`IPv6Address` reintroduces `arg-type` errors — annotate the actual call types.
- Pitfall: `__exit__` that always returns `False` needs `-> Literal[False]` (mypy `exit-return`), not `-> bool`; self-referential class annotations need a string forward ref (`-> "FakeResponse"`) to avoid ruff F821.

## Approaches already tried / ruled out
- The seven files named in the prior handoff were reproduced and found already clean (0 errors) — no fix needed there.
