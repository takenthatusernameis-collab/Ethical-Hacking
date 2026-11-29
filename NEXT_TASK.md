# Next task

None blocking. Repository is fully green (verified first-hand this session).

## Last completed session (Sun Nov 29 2026)

Independent first-hand re-verification of HEAD `8b6d70b` (working tree clean). The prior HANDOFF_NEXT.md green claim was accurate, not stale — all gates exit 0:
- `python -m pytest -q` -> 50156 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 303 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> TOTAL 100% (16295 stmts, 6180 branches, 0 missing).

Then added durable test hardening (no production change) for the last non-redundant gap: `tests/test_mac_normalize_target_property.py` (9 tests) property-tests `mac._normalize_target` and `mac._strip_mac_port` (the only security-relevant mac helpers lacking a property test; they gate MAC extraction from URLs and prevent fabricated-OUI API calls). Evidence-first differential fuzz (45k cases, 0 mismatches) confirmed the implementation correct; mutation checks (break `_strip_mac_port`; drop the port-strip in `_normalize_target`) each fail the new tests. Full gate after: 50165 passed / 147 skipped / 0 failed; mypy clean (304 files); ruff clean; check_readme 54/54; coverage TOTAL 100%.

## Constraints / do-not-touch

- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col `finding` block after a blank separator); pinned by `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT "fix" it to be rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract. Do not add defensive coercion there to "fix" a non-reachable AttributeError.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry pre-existing BLE001 warnings — expected, out of scope.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The property-test track is exhausted (16+ `tests/*_property.py` files; `test_csv_rectangularity_property.py` covers geo/mac/urlcheck/wifi; `test_mac_is_mac_address_property.py` covers `_is_mac_address`/`_normalize_mac_for_api`/`_extract_oui`). Do NOT add a duplicate property test.

## Environment / critical notes

- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8 preinstalled; `dnspython` is not preinstalled in a fresh env; `hashlib.md4` is NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50165 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale.

## Next task

None blocking. Repository is fully green with no demonstrated gap. If future work is needed, pick ONE bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls. The "add an independent oracle per module" track is exhausted for genuine-defect reasons; do NOT add an `oracle_verify_*.py` or a duplicate `*_property.py` that merely re-confirms green. If no genuine gap is demonstrated, leave a "None blocking" handoff instead of adding redundant tests.