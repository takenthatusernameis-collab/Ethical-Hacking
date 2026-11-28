# Handoff

## Session (Sat Nov 28 2026, `ethscan.geo` independent-oracle verification)

## This session
- No fresh assignment existed; prior handoff (HANDOFF_NEXT/NEXT_TASK) said "None
  pending" but instructed to re-verify HEAD first-hand and pick a single bounded,
  high-value improvement. Verified HEAD: mypy/ruff/check_readme all green.
- Genuine gap identified first: `ethscan.geo` was the last major pure-helper
  module with thorough unit + hostile-sweep tests but NO independent oracle
  (cidr/dnssec/hash/jwt/mac/passwords/radix/service/target/validate/whois all
  have one). That is the defect-hunting gap the prior handoff pointed at.
- Wrote `oracle_verify_geo.py`: stdlib-only oracles that re-derive each helper's
  spec from scratch and are independent of the impl. Notably the CSV oracle
  re-implements the CWE-1236 formula-injection sanitisation from its documented
  spec (NOT by calling `ethscan.fileio.sanitize_csv_cell`), and the Markdown
  oracle is a full independent re-implementation of the formatter.
- Wrote `tests/test_oracle_verify_geo.py`: 1 pytest wrapper (matches convention).

## Defect hunt result (genuine, evidence-based)
- No source defect found. The oracle confirms value-parity across ~11,600
  targeted + randomized cases (0 mismatches):
  `_is_cache_valid` (95, fixed-clock incl. boundary/hostile types),
  `_markdown_escape` (510), `_normalize_hops`/`_normalize_geo` (13),
  `_geo_csv_header` (1), `_geo_csv_row` (3000, raw-row value parity),
  `format_geo_report_csv` (4000, full end-to-end string parity incl.
  sanitisation), `format_geo_report_markdown` (4000, full string parity).
- Two apparent mismatches during development were ORACLE bugs, not impl defects,
  and were fixed in the oracle (evidence below): passing a non-dict `hop`/`geo`
  directly to `_geo_csv_row` (violates its `dict | None` / `dict` contract — the
  real caller always normalises via `_normalize_hops`/`_normalize_geo`), and
  sanitising inside the row builder (impl sanitises later in the csv writer).
  End-to-end formatter parity then matched on all 4000 cases each.

## What changed
- New: `oracle_verify_geo.py` (~450 lines), `tests/test_oracle_verify_geo.py` (1 test).
- No source touched. Controller commits; nothing committed manually.

## What was actually verified (full gate, this session, first-hand)
- `python oracle_verify_geo.py` -> ALL VERIFICATIONS PASSED, exit 0.
- `python -m pytest tests/test_oracle_verify_geo.py tests/test_geo.py tests/test_geo_hostile_sweep.py tests/test_geo_formatter_hostile_sweep.py -q` -> 191 passed.
- `python -m pytest -q` -> 50133 passed, 147 skipped, 0 failed (258s).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 297 source files;
  `python -m mypy oracle_verify_geo.py` -> clean.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_geo.py` -> All checks passed.
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.

## Blockers
- None.

## Approaches already tried / ruled out
- First approach (independent oracles over a randomized matrix) worked; it
  surfaced only oracle-side contract/sanitisation mistakes, which were corrected.
  No impl change was warranted — the geo helpers are correct.
- Do NOT re-run a geo oracle session expecting a defect; the module is now
  oracle-covered and clean.

## Next task
- None pending. Repository is fully green and now oracle-covers geo. If future
  work is needed, pick a single bounded, high-value, verifiable improvement and
  reproduce it first. Remaining modules WITHOUT an independent oracle (candidates
  only if a genuine defect-hunting gap is identified first): brute, cert, dns,
  dnsbrute, fileio, fuzz, headers, recon, report, resolve, scanner, stale, etc.
  Do NOT fabricate work, repeat verification-only sessions as progress, or make
  control-marker commits.

## Environment / critical notes
- Test deps are NOT preinstalled. Run:
  `pip install --quiet pytest mypy ruff coverage dnspython` (installs to
  `~/.local/bin`, not on PATH; use `python -m <tool>`). `click`/`pyyaml`
  preinstalled; `dnspython` is not. `hashlib.md4` NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.5.
  `coverage` not on PATH; use `python -m coverage ...`.
- Full pytest gate ~4.3 min (50133 tests). Do not commit manually; the workflow
  controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting this handoff's "green" claim — prior handoffs were repeatedly stale.