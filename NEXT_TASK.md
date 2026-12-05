# Next task

## This session (Sat Dec 05 2026 — memcached mixed-type-key regression guard)

### What changed
- Added a regression test only: `tests/test_memcached_formatter_hostile_sweep.py`
  now covers mixed `int`/`str` keys in the memcached `others` stats bucket
  (`sorted(others, key=str)`). No source change.

### Verified first-hand (this session)
- Focused: 52 passed.
- Guard proven: reverting `key=str` makes the new test fail with `TypeError`
  (`'<' not supported between instances of 'str' and 'int'`); source restored.
- `ruff` + `mypy` clean on the changed file.
- Full gate: `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed.
- Source byte-identical → prior 100% coverage preserved.

### Do NOT repeat (exhausted with evidence)
- Mixed-type-key formatter crash hunt — was "exhausted"; memcached fix had no test, now guarded. Re-audit only with a NEW angle.
- Other `sorted(dict)` sites (ldap/radix/hash) verified safe this session.
- Hostile nested-shape formatter crash hunt — exhausted, all defended.
- Clean-install/packaging — verified sound.
- urlcheck `_normalize_url` oracle verification — complete, 0 mismatches.
- wifi/mac property checks — clean in prior sessions; only revisit with NEW angle.

### Precise next task
- None pending. Repository fully green with no demonstrated gap (62572 passed, 100% coverage). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented-contract mismatch with an actual measurement), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not fabricate work or repeat verification-only sessions as progress. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`.

(End of file)