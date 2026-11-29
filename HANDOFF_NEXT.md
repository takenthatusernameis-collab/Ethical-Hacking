# Handoff

## This session (Sun Nov 29 2026 — first-hand verification at ACTUAL HEAD `7ac7c33`)

HEAD is `7ac7c33`, which is 2 commits ahead of the stale `7853b4b` referenced by the prior handoff. `git show --stat 7ac7c33` touches only `tests/test_oracle.py` (344 insertions) — no source change. The prior handoff's assigned task ("Audit `ethscan/oracle.py` pure parsers vs the Oracle TNS wire format") is therefore ALREADY DONE: `tests/test_oracle.py` covers all five pure functions (`_normalize_target` oracle.py:30, `_build_connect_request` oracle.py:72, `_parse_accept_response` oracle.py:201, `_parse_refuse_response` oracle.py:253, `_assess_version` oracle.py:326) plus `_send_recv`, `run_oracle`, the three formatters, and TNS wire-format audit tests (minimal/standard/complete Accept packets, Refuse packets, Redirect/Resend type 0x03, wire-format field verification, error-code/struct-error/decode-fallback paths). No source or test change was needed this session — the commit already landed.

### First-hand verification at HEAD `7ac7c33` (this session)
- `python3 -m pytest -q` (synchronous) -> **50240 passed, 147 skipped, 0 failed** (198s).
- `python3 -m mypy ethscan/ tests/` -> **Success: no issues found in 313 source files.**
- `python3 -m ruff check ethscan/ tests/ check_readme.py` -> **All checks passed!**
- `python3 check_readme.py` -> **54 CLI commands, 0 drift both directions, exit 0.**
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> **TOTAL 100% (16295 stmts, 6180 branches, 0 missing).**

## What changed this session
- Refreshed this handoff and `NEXT_TASK.md` with correct HEAD (`7ac7c33`) and the completed oracle.py audit evidence. **No source code modified.**

## Blockers
- None.

## Approaches already tried / ruled out (do not repeat unchanged)
- The oracle.py audit task assigned by the prior handoff is complete (HEAD `7ac7c33` added `tests/test_oracle.py`); do not re-add wrappers or repeat the audit.
- All prior fresh-angle sweeps (CSV formula injection, parser/adversarial STRING fuzz, formatter/assessor/CLI hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix math, `target.py` parsers, hash/passwords/jwt/scanner/cidr wrong-output fuzz, whois/s3/mac/nmap/tls/version/netbios/config/service probes, cert/snmp/wifi/mac helpers): clean in prior sessions; not repeated.
- Adding another `oracle_verify_*.py` or duplicate `*_property.py`: track exhausted; would be redundant. Do not.

## Next task
- None pending. Repository is fully green with no demonstrated gap (50240 passed, 100% coverage). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not fabricate work or repeat verification-only sessions as progress.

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
- Deps present: click, pyyaml, dnspython, pytest, mypy, ruff, coverage; Python 3.14.4. `hashlib.md4` NOT available. Network available.
- Full pytest gate ~3.3 min. Do not commit manually; the workflow controller stages and commits.
- ALWAYS re-verify HEAD first-hand (`git log`, `git show --stat`) rather than trusting a "green" claim — prior handoffs were repeatedly stale.

(End of file)
