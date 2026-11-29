# Next task

One precise, bounded, high-value lead. Repository is otherwise fully green at HEAD `b3a97eb` (a docs/control-marker commit on top of `7ac7c33`, which added `tests/test_oracle.py`).

## This session's change (the one real improvement)
- `pyproject.toml`: added `readme = "README.md"` and `license = "MIT"` under `[project]`. The built distribution previously shipped with an empty `License:` and no long description; now the wheel METADATA carries `License-Expression: MIT`, `Description-Content-Type: text/markdown`, `License-File: LICENSE`, and the full README as the long description. No `ethscan/` source touched.

## First-hand verification at HEAD `b3a97eb` + this change (this session)
- `python3 -m pytest -q` -> 50240 passed, 147 skipped, 0 failed (198s; identical before/after the change).
- `python3 -m mypy ethscan/ tests/` -> Success: no issues found in 313 source files.
- `python3 -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed; `check_readme.py` -> 54 commands / 0 drift.
- Focused gate (`test_coverage_config_gate`, `test_readme_sync`, `test_version`) -> 31 passed. Coverage config gate intact (pyproject `[tool.coverage]` untouched); no source change so 100% coverage unchanged.
- NEW: clean-venv `pip install .` + `ethscan` entry point + offline commands (version/validate/cidr/hash/radix/dns) all work; bad input exits 2. `python -m build` succeeds; wheel METADATA verified (see above).

## Next task
- None pending. The only demonstrated gap (packaging metadata) is FIXED and verified. If future work is needed, pick a single bounded, verifiable improvement and reproduce the gap first — do not speculate or weaken safety controls.

## Approaches already tried / ruled out (do not repeat unchanged)
- oracle.py audit is done; do not re-add wrappers or repeat it.
- Port-spec parity is ALREADY tested (`tests/test_validate_port_spec_parity_property.py`); README<->CLI sync is ALREADY tested (`tests/test_readme_sync.py`); coverage gate is ALREADY tested (`tests/test_coverage_config_gate.py`). Do not duplicate.
- Packaging metadata fix is DONE; do not re-add.
- All prior fresh-angle sweeps (CSV injection, parser/STRING fuzz, formatter/assessor/CLI hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix math, `target.py` parsers, hash/passwords/jwt/scanner/cidr wrong-output fuzz, whois/s3/mac/nmap/tls/version/netbios/config/service probes, cert/snmp/wifi/mac helpers, stale/subtake/validate semantic reads): clean; not repeated.
- Adding another `oracle_verify_*.py` or duplicate `*_property.py`: track exhausted; would be redundant. Do not.

## Constraints / do-not-touch
- `headers.csv` heterogeneous by design (pinned by `tests/test_headers.py`); `oracle`/`postgresql` empty-target handling intentional (exit 0, in-band); `cli.py` unreachable guard documented; `_geo_csv_row` contract; root `oracle_verify_*.py` outside ruff gate with expected BLE001 (mypy-clean).
- Do not modify `.github/workflows/**`. Do not force the flaky UDP assertion (`test_scanner.py:437`) green.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits. After a mutation check, clear `__pycache__` before re-running. Build artifacts are gitignored; do not commit them.

## Environment / critical notes
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.18.0; click 8.1.8; pyyaml 6.0.3; dnspython 2.9.2; build 1.6.1; `hashlib.md4` NOT available; network available. Deps already installed. `setuptools` not in project venv (build isolation fetches latest, supports PEP 639 SPDX license).
- Full pytest gate ~3.3 min. Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (`git log`, `git show --stat`) rather than trusting a "green" claim — prior handoffs were repeatedly stale.

(End of file)