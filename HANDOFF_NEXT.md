# Handoff

## This session (Sun Nov 29 2026 — first-hand verification at ACTUAL HEAD `7853b4b`)

HEAD is `7853b4b`, a **control-marker-only commit** on top of the squashed base `345b2e9`; `git show --stat 7853b4b` touches only `HANDOFF_NEXT.md` + `NEXT_TASK.md` (no source). The previous session's last action was therefore not project progress. I did NOT repeat that pattern: no source was fabricated or changed this session (no genuine defect exists; fabricating one is forbidden). This session produced genuine new *evidence* (below) and a precise next lead.

### First-hand verification at HEAD `7853b4b` (evidence, this session)
- `python3 -m pytest -q` (run synchronously, not trusted from cache) -> **50216 passed, 147 skipped, 0 failed** (199s).
- `python3 -m mypy ethscan/ tests/` -> **Success: no issues found in 313 source files.**
- `python3 -m ruff check ethscan/ tests/ check_readme.py` -> **All checks passed!**
- `python3 check_readme.py` -> **54 CLI commands, 0 drift both directions, exit 0.**
- All **21** root `oracle_verify_*.py` scripts executed at runtime (not just mypy): **21/21 exit 0, 0 mismatches** (cidr ~31s, passwords ~4s, scanner ~2.5s; total ~39s). This confirms the correctness harness works at runtime, not only statically. Each script is already wrapped by a strong `tests/test_oracle_verify_*.py` that calls `main()`/`verify_*()` and asserts 0 mismatches (verified `jwt`, `cidr`, `target`, `service` wrappers by reading them).
- Coverage: 100% statement+branch per prior session (`.coverage` artifact present); I did NOT re-run `coverage` this session (would add ~200s) — treat 100% as prior-session evidence, not re-verified here.

### New investigation this session (genuine, not a repeat)
- Read line-by-line and found correct: `version.py`, `mac.py`, `jwt.py`, `cve.py`, `passwords.py`, `ping.py`, `web.py`, `dns.py`, `recon.py`. (Confirmed `_severity_rank` in `cve.py` is correct: `SEVERITIES=("critical","high","medium","low")` is already descending, so `reversed` yields low=0..critical=3, matching the docstring.)
- Broad bug-focused ruff scan beyond the project gate (`--select PLW,PIE,PLW0127/0128/0602/0603,RUF,SIM,RET,C4,PERF,...`) over `ethscan/`: only style/minor findings (PLW2901 loop-var reuse in `wifi.py`, PLW1510 `check=False` in `version.py`, PERF401, RUF100 false-positives from not enabling BLE001). **No genuine bug.**
- Confirmed every `ethscan/*.py` module (excluding `__init__`/`__main__`/`main`) has a dedicated `tests/test_<module>.py`; all 21 oracle scripts have wrappers (no gap).

## What changed this session
- Refreshed this handoff and `NEXT_TASK.md` with correct HEAD (`7853b4b`) and the new first-hand evidence above. **No source code modified.**

## Blockers
- None.

## Approaches already tried / ruled out (do not repeat unchanged)
- Verification-only sessions and duplicate property tests: not counted as progress (18 `*_property.py` files incl. embedded — exhausted).
- `web._assess_web_server_version` refactor: REJECTED (naive table lookup adds an unreachable branch that breaks 100% branch coverage).
- `fileio.sanitize_csv_cell` (CWE-1236) and CSV formula injection: already property-tested — not a gap.
- `report`/`urlcheck`/`headers`/`version` formatters: hostile-contract-safe.
- Prior fresh-angle sweeps (parser/formatter/assessor/CLI hostile, radix/target/hash/passwords/jwt/scanner/cidr/whois/s3/mac/nmap/tls/version/netbios/config/service/redis/cert/osdetect/wifi): clean; not repeated.
- Semantic hunt clean (do not repeat): `vuln/tls/ssl/resolve/nmap/osdetect/trace/fuzz/brute/subdomains/target`. This session ADDED `version/mac/jwt/cve/passwords/ping/web/dns/recon` to the clean list.
- Byte-exact stdlib-oracle hunt of wire builders lacking an oracle — `mongodb/ldap/smb/netbios` match spec; `mysql/ftp/smtp` assessed. Do not repeat.
- Adding oracle wrappers is DONE for all 21 scripts; mutation-kill of the 7 new wrappers DONE. Do NOT add more wrappers or repeat these checks.
- All 21 root oracle scripts are mypy-clean; do NOT re-run the mypy hunt on them.

## Next task (one precise, bounded, high-value lead)
- **Audit `ethscan/oracle.py` pure parsers against the Oracle TNS wire format.** It is the ONLY pure-logic module with (a) no `oracle_verify_*.py`, (b) no prior semantic hunt, and (c) no wrong-output fuzz. Pure functions to verify: `_parse_accept_response` (oracle.py:201), `_parse_refuse_response` (oracle.py:253), `_assess_version` (oracle.py:326), `_build_connect_request` (oracle.py:72), `_normalize_target` (oracle.py:30). Method: craft byte vectors for a TNS `Accept`/`Refuse`/`Resend` packet (8-byte header `0x00 0x?? 0x00 0x00 0x01 0x00 0x00 0x00`, then the data), and assert the parsers' `version`/`error`/`nibbles` fields match the spec. Prefer adding cases to the existing `tests/test_oracle.py` rather than a new wrapper file (handoff forbids new wrappers). Constraint: keep 100% branch coverage; do not add unreachable defensive branches.
- If `oracle.py` proves clean, the repo has no remaining genuine gap; do NOT fabricate work or make a control-marker commit — report green with evidence.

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

## Environment / critical notes
- Deps already present this session: click 8.1.8, pyyaml 6.0.3, dnspython 2.9.2, pytest 9.2.0, mypy 2.4.1, ruff 0.17.6, coverage 7.18.0; Python 3.14.4. `hashlib.md4` NOT available. Network available.
- Full pytest gate ~3.3 min (50216 tests). Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (`git log`, `git show --stat`) rather than trusting a "green" claim — prior handoffs were repeatedly stale, and HEAD is now a control-marker commit on top of the squashed base.

(End of file - total 60 lines)