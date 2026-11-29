# Next task

One precise, bounded, high-value lead. Repository is otherwise fully green at HEAD `7ac7c33` (which added `tests/test_oracle.py` — the oracle.py TNS wire-format audit assigned by the prior handoff — on top of squashed base `345b2e9`).

## First-hand verification at HEAD `7ac7c33` (this session)
- `python3 -m pytest -q` (synchronous) -> 50240 passed, 147 skipped, 0 failed (198s).
- `python3 -m mypy ethscan/ tests/` -> Success: no issues found in 313 source files.
- `python3 -m ruff check ethscan/ tests/` -> All checks passed; `check_readme.py` -> 54 commands / 0 drift.
- Coverage -> TOTAL 100% (16295 stmts, 6180 branches, 0 missing).

## Next task
- None pending. The oracle.py audit assigned by the prior handoff is COMPLETE (HEAD `7ac7c33` added `tests/test_oracle.py` covering `_normalize_target`, `_build_connect_request`, `_parse_accept_response`, `_parse_refuse_response`, `_assess_version`, `_send_recv`, `run_oracle`, formatters, and TNS wire-format audit tests). If future work is needed, pick a single bounded, verifiable improvement and reproduce the gap first — do not speculate or weaken safety controls.

## Approaches already tried / ruled out (do not repeat unchanged)
- The oracle.py audit task is done; do not re-add wrappers or repeat the audit.
- All prior fresh-angle sweeps (CSV injection, parser/STRING fuzz, formatter/assessor/CLI hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix math, `target.py` parsers, hash/passwords/jwt/scanner/cidr wrong-output fuzz, whois/s3/mac/nmap/tls/version/netbios/config/service probes, cert/snmp/wifi/mac helpers): clean; not repeated.
- Adding another `oracle_verify_*.py` or duplicate `*_property.py`: track exhausted; would be redundant. Do not.

## Constraints / do-not-touch
- `headers.csv` heterogeneous by design (pinned by `tests/test_headers.py`); `oracle`/`postgresql` empty-target handling intentional (exit 0, in-band); `cli.py` unreachable guard documented; `_geo_csv_row` contract; root `oracle_verify_*.py` outside ruff gate with expected BLE001 (mypy-clean).
- Do not modify `.github/workflows/**`. Do not force the flaky UDP assertion (`test_scanner.py:437`) green.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits. After a mutation check, clear `__pycache__` before re-running.

## Environment / critical notes
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.18.0; click 8.1.8; pyyaml 6.0.3; dnspython 2.9.2; `hashlib.md4` NOT available; network available. Deps already installed.
- Full pytest gate ~3.3 min. Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (`git log`, `git show --stat`) rather than trusting a "green" claim — prior handoffs were repeatedly stale, and HEAD is now `7ac7c33` (2 commits past the stale `7853b4b`).

(End of file)
