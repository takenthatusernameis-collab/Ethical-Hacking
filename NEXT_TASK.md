# Next task

None blocking. Repository is fully green (verified first-hand this session).

## Last completed session (Sat Nov 28 2026)

Closed a genuine, untested invariant gap for the rectangular CSV formatters:
- Added `tests/test_csv_rectangularity_property.py` (3 tests). The hostile
  sweeps assert the formatters never raise and that JSON is valid, but nothing
  asserted that the single-table CSV formatters (report/recon/dns/brute) keep a
  consistent column count. A ragged header/row would silently emit a document
  `csv.reader`/`pandas` cannot load; the new property test pins that invariant
  and round-trips through `csv.reader`.
- Non-vacuity proven by mutation: injecting an extra header column into
  `report.format_report_csv` makes the test fail; file restored after.
- No `ethscan/` source changed. No `oracle_verify_*.py` added (would only
  re-confirm green).

## Full gate (all green, this session, first-hand)

- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 303 source files.
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python -m pytest -q` -> 50156 passed, 147 skipped, 0 failed.

## Constraints / do-not-touch

- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col
  `finding` block after a blank separator); pinned by
  `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT
  "fix" it to be rectangular.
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
- Full pytest gate ~4.3 min (50156 tests).
- Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting the "green" claim — prior
  handoffs were repeatedly stale.

## Next task

None blocking. If future work is needed, pick a single bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken
safety controls. The five modules without an independent oracle (brute, dns,
headers, recon, report) were confirmed clean this session under a strong
property oracle (CSV rectangularity, JSON round-trip, sort correctness,
port-resolution equivalence); do NOT re-hunt them expecting a source defect, and
do NOT add an `oracle_verify_*.py` that merely re-confirms green. If no genuine
gap is demonstrated, leave a "None blocking" handoff instead of adding redundant
tests.