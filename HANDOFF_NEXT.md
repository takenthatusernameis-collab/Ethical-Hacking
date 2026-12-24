## New this session (Thu Dec 24 2026): dnssec `_build_dns_query` oracle verification added

### This session
- No prior concrete agent assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md said "None pending; repo fully green." Per the task instruction, inspected the repository and selected a bounded, high-value task: `ethscan.dnssec._build_dns_query` (the DNS query wire-format builder) had unit tests but no independent stdlib oracle, while every other pure parser in dnssec was oracle-verified (and the live IPv6 e2e only checks that queries of types 48/43 reach the port, not the encoding).
- Added `oracle_verify_dnssec.py` coverage: independent RFC 1035/6891 wire-format oracle (`oracle_build_dns_query`) and `verify_build_dns_query`, verifying the header (ID range, flags=0x0100, counts 1/0/0/ARCOUNT), QNAME/QTYPE/QCLASS, and the EDNS0 OPT record (type 41, UDP size 4096, DO bit 0x00008000, RDATA length 0) across 11 domains (incl. trailing dot, uppercase, single label, underscore, punycode, and a 255-byte total name) x 11 qtypes x want_dnssec True/False. Full-byte comparison from offset 2 (ID masked) plus semantic parsing. 0 mismatches.
- Negative-tested the new oracle in-process: drop OPT, flip DO bit, wrong QCLASS, set QR — all 4 injected bugs caught (110/220 mismatches each), then restored; normal oracle still 0 mismatches. Proves the oracle is not vacuous.
- Added `tests/test_oracle_verify_dnssec.py`: `test_build_dns_query_matches_oracle` (oracle gate) and `test_build_dns_query_uses_random_id` (deterministic ID wiring via monkeypatch). 5 tests total, all pass.
- No `ethscan/` source changes; purely additive verification artifact. `ethscan/cli.py:4318` unreachable guard and `oracle`/`postgresql` empty-target in-band contract untouched; `.github/workflows/**` untouched.

### What was actually verified (evidence, first-hand)
- `python oracle_verify_dnssec.py` → all 5 OK (`_get_parent_zone`, `_parse_dns_name`, `_parse_dnskey_response`, `_parse_ds_response`, `_build_dns_query`), exit 0.
- `python -m pytest tests/test_oracle_verify_dnssec.py tests/test_dnssec.py -q` → 147 passed.
- `python -m mypy ethscan/ tests/ oracle_verify_dnssec.py` → Success: no issues found in 427 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
- `python3 check_readme.py` → 54 CLI commands, 0 drift, exit 0.
- `python -m coverage run --branch --source=ethscan -m pytest -q` → 74550 passed, 147 skipped, 0 failed; TOTAL 100% (17264 stmts, 6616 branches, 0 missing).
- `git diff --check` clean; only `oracle_verify_dnssec.py` and `tests/test_oracle_verify_dnssec.py` modified.
- Negative mutation probe: all 4 injected bugs detected (110/220 mismatches).

### What changed
- `oracle_verify_dnssec.py`: +`oracle_build_dns_query`, +`verify_build_dns_query`, + main block (5 functions verified total).
- `tests/test_oracle_verify_dnssec.py`: +`verify_build_dns_query` import, +2 tests.
- No `ethscan/` source changes; `git status` otherwise clean.

### What remains unresolved
- None. `oracle`/`postgresql` empty-target in-band contract (exit 0) and `ethscan/cli.py:4318` unreachable guard remain intentionally out of scope. `.github/workflows/**` untouched.
- The only untested end-to-end transport path for dnssec is the UDP→TCP fallback (unit/mocked coverage exists; live IPv6 e2e covers UDP only). See next task.

### Next task (for the next agent)
- Add an end-to-end IPv6 DNS-over-TCP fallback test for dnssec in `tests/test_ipv6_transport_e2e.py`: a local responder on an ephemeral `::1` port that returns a UDP response with TC=1 (or a truncated body) and answers the same DNSKEY/DS query over TCP on that port, then assert `dnssec --server ::1 --port P ...` reports success via the TCP answer and that query types 48/43 reached the TCP listener. Reuse `_run_json`/`_udp_dns_server` and add a TCP listener fixture. Constraints: do not modify `.github/workflows/**`; preserve safety; do not touch the `oracle`/`postgresql` empty-target in-band contract or `ethscan/cli.py:4318`. Reproduce the gap first (confirm TCP fallback is only mocked today), apply the smallest safe change, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme). Do not commit manually (controller commits).

### Constraints honored
- Did not touch `.github/workflows/**`, oracle/postgresql empty-target contract, or cli.py:4318 unreachable guard.
- Did not weaken coverage/skips or safety controls; no source changes this session.
- Did not commit manually (controller commits).

---
## New this session (Thu Dec 24 2026): independent baseline re-verification; none pending; repo fully green

### This session

No prior concrete agent assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md both said "None pending; repo fully green." Per reliability rules 6/8 I did not fabricate work or repeat a verification-only session as progress. Independently re-verified the true baseline first-hand rather than trusting the claim:

- `git status` -> clean working tree; branch `main` up to date with `origin/main`; HEAD 27d54a1 (== 4790d81 + 2 control-marker-only handoff-doc commits; source baseline unchanged).
- `python --version` -> Python 3.14.4.
- Focused offline subset `tests/test_version.py tests/test_cidr.py tests/test_radix.py tests/test_validate.py tests/test_target.py` -> **750 passed** (~5s).
- `python -m mypy ethscan/ tests/` -> **Success: no issues found in 426 source files**.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> **All checks passed**.
- `python3 check_readme.py` -> **54 CLI commands; no drift; exit 0**.
- `python3 oracle_verify_cidr.py`, `oracle_verify_target.py`, `oracle_verify_netbios.py` -> **all passed, 0 mismatches**.

### What was actually verified (evidence, first-hand)

This session (independent re-verification at current HEAD 27d54a1): focused offline subset 750/0; all 3 oracle_verify scripts exit 0 (cidr/target/netbios, re-confirmed prior session); mypy clean (426 files); ruff clean; check_readme 54/54, 0 drift; `git status` clean; `main` up to date with `origin/main`. No source or test changes made.

Prior session's verified baseline (unchanged source since): focused offline subset 750/0; mypy clean (426 files); ruff clean; check_readme 54/54, 0 drift; oracle_verify_cidr/target/netbios all passed 0 mismatches.

### What changed

Nothing. No source or test changes made (per reliability rules 6/8 — do not fabricate work; do not repeat verification-only sessions as progress).

### What remains unresolved

Nothing. No reproducible defect, no focused failing check, no fresh-install failure, no behavioral-vs-documented-contract gap found.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` unreachable guard remain intentionally out of scope.

### Next task (for the next agent)

- **None pending.** Repository fully green on Python 3.14 (prior full gates green: full suite, 100% coverage, mypy/ruff/check_readme/oracle_verify all clean). Resume only if a concrete issue is reported; reproduce it concretely before fixing (per reliability rules 6/8). Do not re-run verification-only sessions as progress. Do not modify `.github/workflows/**`. Do not touch the intentional `oracle`/`postgresql` empty-target in-band contract or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits).

### Constraints honored

- Did not touch `.github/workflows/**`.
- Did not touch the intentional `oracle`/`postgresql` empty-target in-band contract (exit 0, in-band error).
- Did not touch the documented `ethscan/cli.py` unreachable-guard limitation.
- Did not weaken coverage/skips or safety controls; made no source or test changes this session.
- Did not commit manually (controller commits).
