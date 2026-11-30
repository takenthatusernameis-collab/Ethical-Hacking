# Handoff

## This session (Mon Nov 30 2026, ssh parser property hardening, from HEAD `02cd550`)

### What changed
- Added `tests/test_ssh_parser_property.py` (new, 8 tests, seed 20261130): durable property tests for the three pure SSH parsing helpers that feed the JSON/Markdown/CSV SSH assessment reports and the weak-algorithm findings — `ssh._parse_ssh_banner` (RFC 4253 banner decomposition), `ssh._parse_kexinit` (SSH_MSG_KEXINIT name-list offset walk), and `ssh._analyze_algorithms` (weak/strong partition). `tests/test_ssh.py` only spot-checked these with fixed examples; a regression in dash-splitting, the name-list offset walk, truncation handling, or the weak/strong partition would pass the examples. Oracles are independent and LOCAL (no ethscan helper/constant imported): a hand-derived RFC 4253 banner parser, an independent KEXINIT encoder + truncation sweep, and hand-derived per-category weak/strong sample sets. No production code changed. Test-only, fully reversible.
- No source (`ethscan/`) changes.

### What was verified first-hand
- Differential fuzz BEFORE writing tests: `_parse_ssh_banner` vs independent oracle over 50,000 random banners -> 0 mismatches; `_parse_kexinit` round-trip vs independent encoder over 20,000 cases + every strict-prefix truncation -> 0 failures / 0 crashes; `_analyze_algorithms` partition invariants over 20,000 cases -> 0 failures. Implementation correct, not a defect.
- Mutation checks (each caught; source restored, `git diff ethscan/ssh.py` empty after):
  1. `banner.split("-", 2)` -> `split("-", 1)` -> 2 tests FAIL.
  2. `offset = 17` (skip msg_type+cookie) -> `offset = 16` -> 1 test FAIL.
  3. kex `"weak": [... WEAK_KEX_ALGORITHMS]` -> `STRONG_KEX_ALGORITHMS` -> 1 test FAIL.
- `python3 -m pytest tests/test_ssh_parser_property.py -q` -> 8 passed.
- `python3 -m mypy tests/test_ssh_parser_property.py` -> Success; `python3 -m ruff check tests/test_ssh_parser_property.py` -> All checks passed.
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 317 source files.
- `python3 -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions, exit 0.
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 50275 passed, 147 skipped, 0 failed (was 50267; +8); TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `git status` -> only new `tests/test_ssh_parser_property.py` (untracked). Not committed (controller commits). `git diff --check` clean.

### Unresolved / evidence for the next task
- No known defect. All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling intentionally in-band (exit 0) per their documented contract; `ethscan/cli.py` unreachable defensive guard out of scope; `ssl`/`tls` key_size/signature_algorithm always None on Python 3.14 (stdlib `_test_decode_cert` no longer returns those fields) — documented known limitation, needs DER parsing (cryptography not a dep).
- Pre-existing `tests/test_snmp_tlv_property.py` mypy/ruff errors were fixed in the prior session (HEAD `02cd550`); the tree is clean now.

### Approaches already tried / ruled out
- `ssh._parse_ssh_banner`/`_parse_kexinit`/`_analyze_algorithms` differential fuzz: correct, not a defect; now property-tested — do not re-probe unchanged.
- `brute.py` / `cve.py` (`_lookup_cve_id`, `_extract_cve_summary`) / `service._parse_banner_*` source review + prior probes: clean/heuristic; no crisp oracle. Do not re-probe unchanged.
- Adding another `oracle_verify_*.py` or duplicate `*_property.py` for an already-covered helper: the track is exhausted (21 `*_property.py` files + 19 `oracle_verify_*.py`); would be redundant. Do not. (A NEW property file for a genuinely uncovered helper — like this session's ssh parsers — is the accepted way to add durable progress.)
- All prior fresh-angle sweeps (CSV injection, parser/adversarial STRING fuzz, formatter/assessor/CLI hostile sweeps, nested-field & per-key hostile sweeps, broad `except Exception`, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, whois/s3/mac/nmap/tls/version/netbios/config/service/cert/snmp/wifi/redis/trace/dns probes): clean; not repeated.

### Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually; the workflow controller stages and commits.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- `ethscan/cli.py` unreachable defensive guard remains intentionally out of scope.
- After a mutation check, clear `__pycache__` / restore source before rerunning tests.
- If future work is needed, pick a single bounded, high-value, verifiable improvement and reproduce the gap first — do not speculate or weaken safety controls. Do not fabricate work or repeat verification-only sessions as progress.

(End of file)