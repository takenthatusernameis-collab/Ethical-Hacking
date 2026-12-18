# Handoff

## Session (Fri Dec 18 2026): mysql oracle coverage added; full gate re-verified

### Status

Repository fully green. This session closed the `mysql` coverage gap: `mysql` exposes pure wire parser/assessor helpers (`_parse_handshake`, `_assess_handshake`) but had no `oracle_verify_*.py`, unlike the analogous mssql/postgresql/redis/snmp/ntp/memcached/mongodb harnesses. Added `oracle_verify_mysql.py` + `tests/test_oracle_verify_mysql.py`. No `ethscan/` source changes.

### Baseline re-verified first-hand (not trusted from handoff)

- `python -m coverage run --source=ethscan -m pytest -q` → **71642 passed, 147 skipped, 0 failed** (311s), exit 0.
- `python -m coverage report` → **TOTAL 16764 stmts, 0 missing, 100%**.
- `python -m mypy ethscan/ tests/` → **Success: no issues found in 385 source files**.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_mysql.py tests/test_oracle_verify_mysql.py` → **All checks passed**.
- `python3 check_readme.py` → **54 CLI commands; 0 drift; exit 0**.
- Full oracle sweep (all `oracle_verify_*.py`) → **48 pass, 0 fail**, including the new mysql harness.
- `git status` → only `oracle_verify_mysql.py` and `tests/test_oracle_verify_mysql.py` untracked; no source modifications.

### What changed (this session)

- Added `oracle_verify_mysql.py` — independent stdlib oracle for:
  - `_parse_handshake`: Protocol::HandshakeV10 walk (protocol version, server version, thread ID, fixed-window salt1, capabilities lower/upper, charset, status, auth plugin data length, salt2 with single trailing-NUL strip, auth plugin name) verified over 400+ random well-formed packets (embedded NULs in salt1, extreme version/charset/capabilities values, random auth plugin data lengths) plus exact byte-equality vs an independently hand-encoded packet layout, truncated-at-every-offset prefixes, short inputs (0–40 bytes), 300 random byte inputs, and constant/control/high-byte hostile patterns — every case must return a dict without raising.
  - `_assess_handshake`: documented version heuristic (old-version flag `major < 5 or (major == 5 and minor <= 1)`, MariaDB compat-prefix handling, substring fallback for unparseable versions) plus capability flags (bit 11 secure connection, bit 9 SSL/TLS) over version × capability matrix, hostile capabilities types (suppressed bitwise errors), and hostile server_version values (None, 0, 3.14, True, [], {}, bytes, object()).
- Added `tests/test_oracle_verify_mysql.py` (repo convention: imports the oracle and asserts `main() == 0`), gating it in the full suite.
- During development, fixed two ruff findings in the new oracle file (unused `struct` import; bare `except...pass` → `contextlib.suppress`, matching `ethscan/mysql.py` style). No implementation bugs found; the mysql helpers were already correct.

### What remains unresolved

- **No source defect.** All 48 oracle harnesses and the full suite pass.
- Modules still without an `oracle_verify_*.py`: `cli`, `dns`, `fuzz`, `main`, `smb`, `subdomains`, `subtake`, `trace`. (`oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract.)
- Network-I/O modules (`dns`, `ping`, `resolve`) plus `fuzz` are excluded from the pure-helper campaign by convention (`fuzz` previously probed clean).
- The recurring `ethscan/cli.py:4318` "unreachable guard" note is **inaccurate**: line 4318 is `output = format_config_report_csv(loaded)`, a normal formatter call. No such guard exists. Ignore/do not spend time on it.

### Approaches tried / ruled out (this session)

- Full suite + coverage first-hand: green (71642/147/0, 100%).
- All 47 pre-existing oracle harnesses: all pass; the new mysql harness brings the sweep to 48 pass/0 fail.
- mysql fresh-angle oracle: implementation clean; no source defect found. Ruled out as a source defect.
- Prior closed angles (typing hygiene, formatter/assessor hostile sweeps, NUL-split parser audit, packaging/fresh-install, config/completion/numeric bounds, strict-JSON/huge-int, README examples): clean in prior sessions; not repeated.

### Next task

- **Add `oracle_verify_smb.py` + `tests/test_oracle_verify_smb.py`**, mirroring the mongodb/mysql/mssql pattern. Read `ethscan/smb.py` first; target the pure wire/parse helpers (response parsers and any builders), not transport (`run_smb`/sockets). Apply a source fix only if the oracle reproduces a genuine mismatch (smallest change + test + mirrored oracle); otherwise leave source untouched. Then run focused tests, the full gate (`pytest`/coverage/mypy/ruff/check_readme), and the full oracle sweep. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
- Do not fabricate work or re-run verification-only sessions as progress. If a concrete gap is reproduced instead, fix that one module at a time.

(End of file)