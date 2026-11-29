# Next task

None blocking. Repository is fully green with no demonstrated gap.

## This session (Sun Nov 29 2026 — no code gap; clean-room packaging verified)

No prior concrete assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md both said "None blocking; repo fully green". Per the reliability rules I did NOT repeat a verification-only session as progress, did NOT add a redundant test, and did NOT make a control-marker commit. I re-verified the baseline first-hand and performed a fresh check no prior session had done (clean-room install), then recorded the durable finding.

- Baseline re-verified first-hand at HEAD `19bf288` (working tree clean, up to date with `origin/main`):
  - `python -m pytest -q` -> 50179 passed, 147 skipped, 0 failed.
  - `python -m mypy ethscan/ tests/` -> Success: no issues in 306 source files.
  - `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
  - `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions, exit 0.
- NEW durable finding — clean-room packaging (no prior session did this):
  - Wheel `ethscan-0.1.0-py3-none-any.whl` builds and offline-installs into a `--system-site-packages` venv.
  - Installed `ethscan` console script works from outside the repo (`ethscan --version` -> `ethscan, version 0.1.0`); `python -m ethscan` works; `py.typed` ships in the installed package. No packaging defect.
  - Limitation: sdist build + real dependency resolution NOT verified (offline; `build` module absent; no PyPI wheel cache) — environment limitation, not a defect.
- No source or test changes made; no genuine gap demonstrated. Leave "None blocking" rather than adding redundant tests or refactoring explicitly-"do-not-repeat" helpers.

## Approaches already tried / ruled out (do not repeat unchanged)
- `web._assess_web_server_version`: already property-tested (`test_web_server_version_property.py`) — correct; TASK.md says do not repeat.
- `fileio.sanitize_csv_cell` (CWE-1236): already property-tested (`test_fileio.py::test_sanitize_csv_cell_numeric_vs_formula_property`) — NOT a gap.
- `report`/`urlcheck`/`headers`/`version` formatters: hostile-contract-safe; no defect.
- Refactor of `_assess_web_server_version` dead-data/triplication: REJECTED (marginal; naive table lookup adds an unreachable branch that breaks the 100% branch-coverage gate).
- All prior fresh-angle sweeps (CSV injection, parser/formatter/assessor/CLI hostile sweeps, radix/target/hash/passwords/jwt/scanner/cidr/whois/s3/mac/nmap/tls/version/netbios/config/service/redis/cert/osdetect/wifi): clean; not repeated.

## Constraints / do-not-touch
- `headers.csv` is intentionally heterogeneous (2-col sections + a 1-col `finding` block after a blank separator); pinned by `tests/test_headers.py::test_format_headers_report_csv_with_findings`. Do NOT "fix" it to be rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional — out of scope.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes a dict `geo` and `dict | None` hop by contract. Do not add defensive coercion there.
- Root `oracle_verify_*.py` scripts are outside the ruff gate target and carry pre-existing BLE001 warnings — expected, out of scope.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The property-test track is exhausted (18 `*_property.py` files incl. embedded property tests in fileio/jwt/target/web). Do NOT add a duplicate property test.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent; do not force it green (that would weaken the assertion).
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).

## Environment / critical notes
- Test deps installed (`pytest`, `mypy`, `ruff`, `coverage`, `dnspython`); `click` 8.1.8; `pyyaml` 6.0.3; `dnspython` 2.9.2; `setuptools` 78.1.1; `hashlib.md4` NOT available; `build` module NOT installed; offline (no PyPI wheel cache).
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.17.x.
- Full pytest gate ~3 min (50179 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand rather than trusting a "green" claim — prior handoffs were repeatedly stale.

## Next task
- None blocking. Repository is fully green with 100% coverage and no demonstrated gap.
- One precise, bounded, evidence-based lead for a future session WITH network + the `build` module (not doable offline here): run `python -m build` to produce sdist+wheel, then `pip install` the **sdist** into a **fresh** venv (real dependency resolution) and smoke-test the `ethscan` entry point + `python -m ethscan`. Evidence: this session verified wheel build + offline install + entry point + `py.typed`, but could not verify sdist or real dep resolution offline. If that surfaces a concrete failure, apply the smallest safe packaging fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.