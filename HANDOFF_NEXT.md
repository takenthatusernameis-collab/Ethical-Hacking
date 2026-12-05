# Handoff

## Prior session (Sat Dec 05 2026 — memcached mixed-type-key regression guard)

### What changed
- `tests/test_memcached_formatter_hostile_sweep.py`: added
  `test_memcached_formatters_tolerate_mixed_type_stat_keys`, a regression test
  that feeds a `stats` dict with mixed `int`/`str` keys (all non-primary, so they
  land in the `others` bucket that calls `sorted(others, key=str)`).
- No source changes. `ethscan/memcached.py` is byte-identical to the prior commit
  (the `key=str` fix from commit c4147d9 is preserved).

### What was actually verified (evidence, this session)
- Focused: `python -m pytest tests/test_memcached_formatter_hostile_sweep.py -q`
  → **52 passed**.
- Regression guard proven: temporarily reverted `sorted(others, key=str)` →
  `sorted(others)`; the new test **FAILED** with
  `TypeError: '<' not supported between instances of 'str' and 'int'` at
  `ethscan/memcached.py:391`; source then restored. The fix is now guarded.
- `python -m ruff check tests/test_memcached_formatter_hostile_sweep.py` → All checks passed.
- `python -m mypy tests/test_memcached_formatter_hostile_sweep.py` → Success: no issues.
- Full gate: `python -m pytest -q` → **62572 passed, 147 skipped, 0 failed** (was 62570; +2 new cases).
- Coverage: source unchanged, so the prior 100% (16318 stmts, 6190 branches, 0 missing) is preserved.
- `git status` → only `tests/test_memcached_formatter_hostile_sweep.py` modified (not committed).

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually.
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.

### Approaches already failed / exhausted (do not repeat)
- Mixed-type-key formatter crash hunt: was declared exhausted, but the memcached
  `key=str` fix (landed AFTER the prior handoff) had **no regression test** — now
  guarded. Re-audit only with a NEW angle.
- Other `sorted(<dict>)` sites verified safe this session: `ldap._normalize_root_dse`
  coerces keys to `str` (`ethscan/ldap.py:827`, so `sorted(root_dse.items())` at
  `ethscan/ldap.py:806` is safe); `radix` groups by int `version`; `hash` sorts a set of
  strings. Full audit of all 89 `sorted()` sites in `ethscan/`: every dict-key sort uses
  `key=str` or str-coerced keys — no memcached-class latent crash remains.
- Hostile nested-shape formatter crash hunt: exhausted, all defended.
- **Formatter hostile fuzz (this session)**: fuzzed the dict-based formatters lacking a
  formatter hostile sweep (`version`, `headers`, `hash`, `passwords`, `report`, `ftp`,
  `subdomains`, `smb`, `config`, `completion`) with realistic mixed `int`/`str` hostile
  input — none crash (`json.dumps` stringifies int keys). Tuple-key rejections violate the
  `dict[str, ...]` contract, not bugs. No concrete crash gap found; no fix warranted.
- Clean-install/packaging: verified sound.
- urlcheck `_normalize_url` oracle verification: complete, 0 mismatches.
- Property-check `wifi._parse_proc_net_wireless` vs independent oracle: clean; only revisit with a NEW angle.
- `mac._normalize_mac_for_api`/`_is_mac_address` vs stdlib oracle: clean; only revisit with a NEW angle.

### Investigation this session (evidence)
- Audited all `sorted()` call sites in `ethscan/` for mixed-type-key crashes (memcached class): none vulnerable.
- Fuzzed dict-based formatters lacking formatter hostile sweeps with realistic hostile input: no crashes.
- Full gate: `python -m pytest -q` → **62572 passed, 147 skipped, 0 failed** (fresh, this session).
- `git status` → clean; no source or test files modified. Nothing fabricated.

### Precise next task
- **None pending.** Repository is fully green (62572 passed, 100% coverage preserved) and no concrete
  gap was found despite a targeted investigation. If future work is needed, reproduce a concrete gap
  first (focused failing check, fresh-install failure, or behavioral-vs-documented-contract mismatch
  with an actual measurement), apply the smallest safe fix, rerun focused then the full gate
  (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not fabricate work or repeat
  verification-only sessions as progress. `oracle`/`postgresql` empty-target handling and
  `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify
  `.github/workflows/**`.

(End of file)