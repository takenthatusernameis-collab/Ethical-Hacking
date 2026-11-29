# Next task

None blocking. Repository is fully green (verified first-hand this session).

## Last completed session (Sun Nov 29 2026)

Independent first-hand re-verification of HEAD `843b1c5` (working tree clean). Prior HANDOFF_NEXT.md green claim was accurate, not stale — all gates exit 0:
- `python -m pytest -q` -> 50165 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 304 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> TOTAL 100% (16295 stmts, 6180 branches, 0 missing).

Then closed a genuine non-redundant test gap (no production change): `tests/test_validate_port_spec_parity_property.py` (6 tests). `ethscan.validate._validate_port_spec` documents (validate.py:59-62) that it must accept exactly the specs `scanner.parse_port_range` accepts, but the contract was only pinned by 18 fixed examples. New property test generalizes the parity to 40,000 random specs (validity + port set + count + error-None). Evidence-first differential fuzz (200k cases each) confirmed both `_validate_port_spec`/`parse_port_range` and `_validate_cidr`/ipaddress-oracle correct (0 mismatches). Mutation checks (disable single-port range check; disable inverted-range check) each fail the new tests. Full gate after: 50171 passed / 147 skipped / 0 failed; mypy clean (305 files); ruff clean; check_readme 54/54; coverage TOTAL 100%.

## Constraints / do-not-touch

- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col `finding` block after a blank separator); pinned by `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT "fix" it to be rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract. Do not add defensive coercion there to "fix" a non-reachable AttributeError.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry pre-existing BLE001 warnings — expected, out of scope.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The property-test track is exhausted (17+ `tests/*_property.py` files; `test_csv_rectangularity_property.py` covers geo/mac/urlcheck/wifi; `test_mac_is_mac_address_property.py` covers `_is_mac_address`/`_normalize_mac_for_api`/`_extract_oui`; `test_validate_port_spec_parity_property.py` covers validate/scanner port-spec parity). Do NOT add a duplicate property test.

## Environment / critical notes

- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8 preinstalled; `dnspython` is not preinstalled in a fresh env; `hashlib.md4` is NOT available here.
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50171 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale.

## Next task

None blocking. Repository is fully green with no demonstrated gap. If future work is needed, pick ONE bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls. The "add an independent oracle per module" track is exhausted for genuine-defect reasons; do NOT add an `oracle_verify_*.py` or a duplicate `*_property.py` that merely re-confirms green. If no genuine gap is demonstrated, leave a "None blocking" handoff instead of adding redundant tests.