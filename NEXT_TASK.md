# Next task

None blocking. Repository is fully green with no demonstrated gap.

## This session (Sun Nov 29 2026 — None blocking)

No prior concrete assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md both said "None blocking; repo fully green". Per the reliability rules I did NOT repeat a verification-only session as progress and did NOT make a control-marker commit. I re-verified the baseline first-hand and found no genuine gap to fix:
- `python -m pytest -q` -> 50179 passed, 147 skipped, 0 failed (HEAD, working tree clean; matches prior handoff; verified first-hand, not stale).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 306 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- No production or test changes made; no genuine gap demonstrated. Leave "None blocking" rather than adding redundant tests.

## Last completed session (prior, already committed in HEAD)

Closed ONE genuine non-redundant gap: `ethscan.validate._validate_port_spec` port-spec parity property test (`tests/test_validate_port_spec_parity_property.py`, seed 20261129), already committed and 100% branch coverage held.

## Constraints / do-not-touch

- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col `finding` block after a blank separator); pinned by `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT "fix" it to be rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract. Do not add defensive coercion there to "fix" a non-reachable AttributeError.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry pre-existing BLE001 warnings — expected, out of scope.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The property-test track is near-exhausted (18 `*_property.py` files incl. embedded property tests in fileio/jwt/target). Do NOT add a duplicate property test or another `oracle_verify_*.py` that merely re-confirms green.
- The thin `_normalize_domain`/`_normalize_host` wrappers (subdomains/stale/cve) delegate to the already-property-tested `target.normalize_host` — not a gap.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent; do not force it green (that would weaken the assertion).
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).

## Environment / critical notes

- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8 preinstalled; `hashlib.md4` is NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50179 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale.

## Next task

None blocking. Repository is fully green with no demonstrated gap. If future work is needed, pick ONE bounded, high-value, verifiable improvement and reproduce it first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract) — do not speculate or weaken safety controls. If no genuine gap is demonstrated, leave a "None blocking" handoff instead of adding redundant tests.
