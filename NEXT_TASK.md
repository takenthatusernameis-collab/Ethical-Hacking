# Next task

None pending. Repository is fully green (verified first-hand this session).

## Last completed session (Sat Nov 28 2026)

Fixed a genuine ruff blocker on HEAD that the prior handoff's "green" claim
missed:
- `python -m ruff check ethscan/ tests/ check_readme.py` failed with F841 in
  `tests/test_whois_referral_property.py:75` — `expected` assigned but never
  used.
- Root cause: `_make_snippet()` computed an `expected` value in an if/elif/else
  block, but the function returns `(text, referral_host)` and the test compares
  against the independent `_oracle(text)`. The block was dead code.
- Fix: removed the dead block (12 deletions). No source/behavior change.

## Full gate (all green, this session, first-hand)

- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python -m mypy ethscan/ tests/` -> Success: no issues in 297 source files.
- `python check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python -m pytest -q` -> 50135 passed, 147 skipped, 0 failed.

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
- Full pytest gate ~4.3 min (50135 tests).
- Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (install deps, run the gate) rather than
  trusting the "green" claim — prior handoffs were repeatedly stale (this
  session proved it again: ruff was red on HEAD).

## Next task

None pending. If future work is needed, pick a single bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken
safety controls. Modules still WITHOUT an independent oracle (candidates only
if a genuine defect-hunting gap is identified first): brute, cert, dns,
dnsbrute, fileio, fuzz, headers, recon, report, resolve, scanner, stale, etc.