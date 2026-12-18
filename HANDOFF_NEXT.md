# Handoff

## Session (Fri Dec 18 2026, continued): mongodb oracle coverage added; full gate re-verified

### Status

Repository fully green. This session closed a real coverage gap: `mongodb`, `mysql`, and `smb` had no `oracle_verify_*.py` despite exposing pure wire builders/parsers, unlike the analogous `mssql`/`postgresql`/`redis`/`snmp`/`ntp`/`memcached` harnesses. Added the mongodb harness and its regression test. No `ethscan/` source changes.

### Baseline re-verified first-hand (not trusted from handoff)

- `python -m coverage run --source=ethscan -m pytest -q` → **71640 passed, 147 skipped, 0 failed** (71787 collected, 313s), exit 0.
- `python -m coverage report` → **TOTAL 16764 stmts, 0 missing, 100%**.
- `python -m mypy ethscan/ tests/` → **Success: no issues found in 384 source files**.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_mongodb.py tests/test_oracle_verify_mongodb.py` → **All checks passed**.
- `python3 check_readme.py` → **54 CLI commands; 0 drift; exit 0**.
- Full oracle sweep (all `oracle_verify_*.py`) → **47 pass, 0 fail**, including the new mongodb harness.
- `git status` → only `oracle_verify_mongodb.py` and `tests/test_oracle_verify_mongodb.py` untracked (plus this/handoff doc edits); no source modifications.

### What changed (this session)

- Added `oracle_verify_mongodb.py` — independent stdlib oracle for:
  - `_build_mongodb_message`: 500+ random/request cases (header length, IDs, opcode, concatenation; exception behavior for out-of-range).
  - `_build_buildinfo_request`: exact byte equality with an independently constructed OP_QUERY `{ buildInfo: 1 }` message.
  - `_parse_buildinfo_response`: 300+ well-formed OP_REPLY documents compared against an independent BSON document walker; hostile/truncated inputs must not raise and must return `{}` when length < 36 or `numberReturned == 0`.
  - `_assess_buildinfo`: documented version heuristic (flag `< 2.6`) plus hostile non-string versions (no exception).
- Added `tests/test_oracle_verify_mongodb.py` (repo convention: imports the oracle and asserts `main() == 0`), gating it in the full suite.
- During development, fixed **two bugs in my own oracle**, not the implementation:
  1. BSON document size must be `elements + 5` (includes the size field and terminator), not `elements + 1`.
  2. The oracle parser's end offset is the total document size (`end = doc_size`), not `4 + doc_size`.
  Confirmed the implementation was correct: the built request's document size field (22) equals the actual document length (22), and the message length field (61) equals the actual length (61). The initial mismatch was purely the oracle bug.

### What remains unresolved

- **No source defect.** All 47 oracle harnesses and the full suite pass.
- Modules still without an `oracle_verify_*.py`: `cli`, `dns`, `fuzz`, `main`, `mysql`, `ping`, `resolve`, `smb`, `subdomains`, `subtake`, `trace`. The prior handoff's claim that "only network-I/O (dns/ping/resolve) plus fuzz lack oracles" was **inaccurate** — `mongodb`/`mysql`/`smb`/`subdomains`/`subtake`/`trace` also lacked them (mongodb now covered). `fuzz` was previously probed clean; network-I/O modules are excluded from the pure-helper campaign by convention.
- `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error).
- The recurring `ethscan/cli.py:4318` "unreachable guard" note is **inaccurate**: line 4318 is `output = format_config_report_csv(loaded)`, a normal formatter call. No such guard exists. Ignore/do not spend time on it.

### Approaches tried / ruled out (this session)

- Full suite + coverage first-hand: green (71640/147/0, 100%).
- All 46 pre-existing oracle harnesses: all pass (including the never-run `oracle_verify_s3.py`, added in the prior session).
- mongodb fresh-angle oracle: found and fixed my own oracle bugs; implementation clean. Ruled out as a source defect.
- Prior closed angles (typing hygiene, formatter/assessor hostile sweeps, NUL-split parser audit, packaging/fresh-install, config/completion/numeric bounds, strict-JSON/huge-int, README examples): clean in prior sessions; not repeated.

### Next task

- **Add `oracle_verify_mysql.py` + `tests/test_oracle_verify_mysql.py`**, mirroring the mongodb/mssql pattern (independent stdlib oracle over the MySQL handshake builders/parsers and assessment helper, hostile matrix, regression test). Read `ethscan/mysql.py` first; target the pure wire/parse helpers (`_parse_handshake`, `_assess_handshake`, and any builder), not `run_mysql` transport. Apply a source fix only if the oracle reproduces a genuine mismatch (smallest change + test + mirrored oracle); otherwise leave source untouched. Then run focused tests, the full gate (`pytest`/coverage/mypy/ruff/check_readme), and the full oracle sweep. Do not modify `.github/workflows/**`; do not commit manually (controller commits). `smb` is the next candidate after mysql.
- Do not fabricate work or re-run verification-only sessions as progress. If a concrete gap is reproduced instead, fix that one module at a time.

(End of file)