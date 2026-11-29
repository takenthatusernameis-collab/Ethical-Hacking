# Handoff

## This session (Sun Nov 29 2026 — first-hand verification at ACTUAL HEAD `b3a97eb`)

HEAD is `b3a97eb`, one commit ahead of the `7ac7c33` referenced by the prior handoff. `git show --stat b3a97eb` touches only `HANDOFF_NEXT.md` + `NEXT_TASK.md` (a docs/control-marker commit, NOT project progress). The prior handoff's assigned task was "None pending — repo fully green." Per the loop rules I did NOT repeat a verification-only/control-marker session: I reproduced a concrete, previously-unverified gap (packaging/fresh-install), fixed it with the smallest safe change, and verified it.

### What changed this session (the one real, durable improvement)
- `pyproject.toml`: added `readme = "README.md"` and `license = "MIT"` under `[project]`. Before this, the built distribution shipped with an EMPTY `License:` field and NO long description (the README existed in the repo but was never declared as the project long-description). This is the only demonstrated gap in the repo; everything else is exhaustively tested.
- No `ethscan/` source or test files were modified.

### First-hand verification at HEAD `b3a97eb` + this change (evidence, this session)
- `python3 -m pytest -q` (synchronous) -> **50240 passed, 147 skipped, 0 failed** (198s). Re-run AFTER the pyproject change: identical result (no regression).
- `python3 -m mypy ethscan/ tests/` -> **Success: no issues found in 313 source files.**
- `python3 -m ruff check ethscan/ tests/ check_readme.py` -> **All checks passed!**
- `python3 check_readme.py` -> **54 CLI commands, 0 drift both directions, exit 0.**
- Focused gate after change: `pytest tests/test_coverage_config_gate.py tests/test_readme_sync.py tests/test_version.py` -> 31 passed. (Coverage config gate reads pyproject via `coverage debug config`; adding `[project]` readme/license does not touch `[tool.coverage]`, so the 100% gate is intact. No `ethscan/` source changed, so 100% statement+branch coverage is unchanged from prior verified 100%.)
- **NEW evidence — clean-venv install (never done by prior sessions, which ran from the source tree):**
  - `python3 -m venv freshenv && pip install .` -> installs cleanly; `ethscan` console entry point works.
  - `ethscan version` -> valid JSON, reports `dnspython: not installed` (graceful optional-dep degradation).
  - Offline commands all work without dnspython/network: `validate`, `cidr`, `hash`, `radix`, `dns` (degrades), and bad input (`scan --ports abc`) exits 2 with a usage error (no traceback).
- **NEW evidence — built distribution metadata (the fix):**
  - `python3 -m build` -> `Successfully built ethscan-0.1.0.tar.gz and ethscan-0.1.0-py3-none-any.whl`.
  - Wheel `METADATA` now contains: `License-Expression: MIT`, `Description-Content-Type: text/markdown`, `License-File: LICENSE`, and the full README as the long description (`README content present in METADATA: True`). Prior to the change these were empty/absent.

## What changed this session
- `pyproject.toml` metadata fix (above) + refreshed this handoff and `NEXT_TASK.md`. **No `ethscan/` source modified.**

## Blockers
- None.

## Approaches already tried / ruled out (do not repeat unchanged)
- The oracle.py audit (prior task) is complete (`tests/test_oracle.py` at `7ac7c33`); do not re-add wrappers or repeat the audit.
- Port-spec parity between `validate._validate_port_spec` and `scanner.parse_port_range` is ALREADY enforced by `tests/test_validate_port_spec_parity_property.py` — do not add another parity test (I checked; it exists).
- README<->CLI sync is ALREADY enforced by `tests/test_readme_sync.py` (commands + options, both directions); the 100% coverage gate is ALREADY enforced by `tests/test_coverage_config_gate.py`. Do not duplicate these.
- Packaging metadata (readme/license) was the only real gap and is now FIXED; do not re-add.
- All prior fresh-angle sweeps (CSV formula injection, parser/adversarial STRING fuzz, formatter/assessor/CLI hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix math, `target.py` parsers, hash/passwords/jwt/scanner/cidr wrong-output fuzz, whois/s3/mac/nmap/tls/version/netbios/config/service probes, cert/snmp/wifi/mac helpers, stale/subtake/validate semantic reads): clean in prior/this session; not repeated.
- Adding another `oracle_verify_*.py` or duplicate `*_property.py`: track exhausted; would be redundant. Do not.

## Next task
- None pending. Repository is fully green with no demonstrated gap (50240 passed, 100% coverage, fresh-install + built-metadata verified). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not fabricate work or repeat verification-only sessions as progress.

## Constraints / do-not-touch (carried forward)
- `headers.csv` is intentionally heterogeneous; pinned by `tests/test_headers.py`. Do not make rectangular.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error) is intentional.
- `ethscan/cli.py` unreachable defensive guard is a documented known limitation — do not change to game coverage.
- `_geo_csv_row` assumes dict `geo` / `dict | None` hop by contract — no defensive coercion.
- Root `oracle_verify_*.py` are outside the ruff gate target and carry pre-existing BLE001 warnings by design; they ARE mypy-clean. Do not force ruff clean on them.
- Do not modify `.github/workflows/**`.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- The skipped flaky UDP assertion (`test_scanner.py:437`) is environment-dependent; do not force it green.
- After mutating source for a mutation check, clear `__pycache__` before re-running (stale `.pyc` can mask a restore).
- Build artifacts (`dist/`, `build/`, `*.egg-info/`) are gitignored; do not commit them.

## Environment / critical notes
- Deps present: click, pyyaml, dnspython, pytest, mypy, ruff, coverage, build; Python 3.14.4. `hashlib.md4` NOT available. Network available. `setuptools` not in the project venv (build uses isolation, fetches latest which supports PEP 639 SPDX `license = "MIT"`).
- Full pytest gate ~3.3 min. Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (`git log`, `git show --stat`) rather than trusting a "green" claim — prior handoffs were repeatedly stale.

(End of file)