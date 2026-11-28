# Next task

None blocking. Repository is fully green (verified first-hand this session).

## Last completed session (Sat Nov 28 2026)

Wired the 3 remaining orphaned independent-oracle scripts into the pytest suite
so their verification runs in CI (previously manual-only):
- Added `tests/test_oracle_verify_dnssec.py`, `tests/test_oracle_verify_mac.py`,
  `tests/test_oracle_verify_whois.py` (11 tests), mirroring the existing
  `tests/test_oracle_verify_hash.py` pattern.
- Made `oracle_verify_dnssec.py` and `oracle_verify_whois.py` mypy-clean (the gate
  now follows the new imports): annotated `mismatches` as `list[tuple]`, relaxed
  `verify_*` return types to `list[tuple]`, and `cast(list, ...)` around
  `.get(...) or []` in dnssec. Behavior unchanged; all 3 scripts still report
  0 mismatches.
- All 12 oracle scripts are now enforced in CI.

## Full gate (all green, this session, first-hand)

- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 300 source files.
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python -m pytest -q` -> 50146 passed, 147 skipped, 0 failed.

## Constraints / do-not-touch

- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is
  intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known
  limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract; the
  real caller always normalises via `_normalize_geo`/`_normalize_hops`. Do not
  add defensive coercion there to "fix" a non-reachable AttributeError.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry
  pre-existing BLE001 warnings — expected, out of scope.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or
  make empty/control-marker commits.

## Environment / critical notes

- Test deps are NOT preinstalled. Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml`
  preinstalled; `dnspython` is not. `hashlib.md4` is NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
- Full pytest gate ~4.3 min (50146 tests).
- Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting the "green" claim — prior
  handoffs were repeatedly stale.

## Next task

None blocking. If future work is needed, pick a single bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken
safety controls. Modules still WITHOUT any independent oracle (candidates only
if a genuine defect-hunting gap is identified first): brute, dns, dnsbrute,
headers, recon, report, scanner, etc. Do not add an oracle that merely
re-confirms green without a demonstrated gap.