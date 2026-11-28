# Next task

None pending. Repository is fully green.

## Last completed session (Sat Nov 28 2026)

Extended independent-oracle verification to `ethscan.geo` (the last major
pure-helper module that lacked one). No source defect was found — the oracle
confirms the implementation is correct:
- New file `oracle_verify_geo.py`: stdlib-only oracles re-deriving each helper's
  spec independently. Covers `_is_cache_valid` (fixed-clock, boundary + hostile
  timestamp types), `_markdown_escape`, `_normalize_hops`, `_normalize_geo`,
  `_geo_csv_header`, `_geo_csv_row` (raw-row value parity), and full end-to-end
  string parity for `format_geo_report_csv` (re-implements CWE-1236 CSV
  sanitisation from spec, not via fileio) and `format_geo_report_markdown`.
- New file `tests/test_oracle_verify_geo.py`: 1 pytest wrapper.
- ~11,600 targeted + randomized cases, 0 mismatches. No source changed.

## Full gate (all green, this session, first-hand)

- `python oracle_verify_geo.py` -> ALL VERIFICATIONS PASSED, exit 0.
- `python -m pytest -q` -> 50133 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 297 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_geo.py` -> All checks passed.
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.

## Constraints / do-not-touch

- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is
  intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known
  limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract; the
  real caller always normalises via `_normalize_geo`/`_normalize_hops`. Do not
  add defensive coercion there to "fix" a non-reachable AttributeError.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or
  make empty/control-marker commits.

## Environment / critical notes

- Test deps are NOT preinstalled. Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml`
  preinstalled; `dnspython` is not. `hashlib.md4` is NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
  `coverage` not on PATH; use `python -m coverage ...`.
- Full pytest gate ~4.3 min (50133 tests).
- Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting the "green" claim — prior handoffs were repeatedly stale.

## Next task

None pending. If future work is needed, pick a single bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken
safety controls. Modules still WITHOUT an independent oracle (candidates only
if a genuine defect-hunting gap is identified first): brute, cert, dns,
dnsbrute, fileio, fuzz, headers, recon, report, resolve, scanner, stale, etc.