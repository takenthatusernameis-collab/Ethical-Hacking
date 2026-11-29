# Next task

One precise, bounded, high-value lead. Repository is otherwise fully green at HEAD `7853b4b` (a control-marker-only commit on top of squashed base `345b2e9`).

## First-hand verification at HEAD `7853b4b` (this session)
- `python3 -m pytest -q` (synchronous) -> 50216 passed, 147 skipped, 0 failed (199s).
- `python3 -m mypy ethscan/ tests/` -> 313 files clean; `ruff` clean; `check_readme.py` 54 commands / 0 drift.
- All 21 root `oracle_verify_*.py` executed at runtime -> 21/21 exit 0, 0 mismatches (each already wrapped by a strong `tests/test_oracle_verify_*.py`). Coverage 100% is prior-session evidence (not re-run here).
- Audited clean this session (added to ruled-out list): `version/mac/jwt/cve/passwords/ping/web/dns/recon`. Broad bug-focused ruff scan (PLW/PIE/RUF/SIM/RET/C4/PERF) -> only style, no bug.

## Next task
- **Audit `ethscan/oracle.py` pure parsers vs the Oracle TNS wire format** — the only pure-logic module with no `oracle_verify_*.py`, no prior semantic hunt, and no wrong-output fuzz. Verify: `_parse_accept_response` (oracle.py:201), `_parse_refuse_response` (oracle.py:253), `_assess_version` (oracle.py:326), `_build_connect_request` (oracle.py:72), `_normalize_target` (oracle.py:30). Method: craft TNS packet byte vectors (8-byte header `00 00 00 00 01 00 00 00` + data) and assert parsed version/error fields match spec. Add cases to the existing `tests/test_oracle.py` (do NOT add a new wrapper file). Keep 100% branch coverage; no unreachable defensive branches.
- If `oracle.py` is clean, there is no remaining genuine gap: report green with evidence and do NOT fabricate work or make a control-marker commit.

## Approaches already tried / ruled out (do not repeat unchanged)
- Verification-only sessions, duplicate property tests (18 `*_property.py` exhausted), oracle-wrapper/mutation-kill (done for all 21), oracle mypy hunt (done).
- `web._assess_web_server_version` refactor REJECTED (breaks 100% branch coverage).
- CSV injection / `fileio.sanitize_csv_cell` property-tested; formatters hostile-safe.
- Prior sweeps + semantic hunts clean: `vuln/tls/ssl/resolve/nmap/osdetect/trace/fuzz/brute/subdomains/target` and (new) `version/mac/jwt/cve/passwords/ping/web/dns/recon`.
- Byte-exact oracle hunt done for `mongodb/ldap/smb/netbios`; `mysql/ftp/smtp` assessed.

## Constraints / do-not-touch
- `headers.csv` heterogeneous by design (pinned by `tests/test_headers.py`); `oracle`/`postgresql` empty-target handling intentional; `cli.py` unreachable guard documented; `_geo_csv_row` contract; root `oracle_verify_*.py` outside ruff gate with expected BLE001 (mypy-clean).
- Do not modify `.github/workflows/**`. Do not force the flaky UDP assertion (`test_scanner.py:437`) green.
- Do NOT fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits. After a mutation check, clear `__pycache__` before re-running.

## Environment / critical notes
- Python 3.14.4; pytest 9.2.0; mypy 2.4.1; ruff 0.17.6; coverage 7.18.0; click 8.1.8; pyyaml 6.0.3; dnspython 2.9.2; `hashlib.md4` NOT available; network available. Deps already installed.
- Full pytest gate ~3.3 min. Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (`git log`, `git show --stat`) rather than trusting a "green" claim.

(End of file - total 40 lines)