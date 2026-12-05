# Handoff

## Prior session (Sat Dec 05 2026 — oracle-verify vuln pure helpers)

### What changed
- Added `oracle_verify_vuln.py` (standalone regression script for `ethscan.vuln` pure helpers):
  - `parse_banner` — regex-based banner parsing
  - `_version_tuple` — version string to tuple conversion
  - `_pad_versions` — version tuple padding for comparison
  - `version_in_range` — version range checking with inclusive/exclusive bounds
  - `match_service_vulns` — service vulnerability matching
  - `match_protocol_vulns` — protocol vulnerability matching
  - `match_cipher_vulns` — cipher vulnerability matching
  - `match_certificate_vulns` — certificate vulnerability matching
  - `_severity_rank` — severity ranking
  - `_extract_hosts_from_banner` — host extraction from banners
  - `_compute_password_hash` — hash computation with salt/pepper
  - `_compute_peppered_hash` — HMAC-based peppered hashing
  - `_transform_banner` — banner transformation with salt/pepper
  - `_apply_salt_pepper_to_banner` — salt/pepper application to banners
- The oracle is genuinely independent of the implementation: it re-implements the same specification using only stdlib (`re`, `hashlib`, `hmac`, `math`, `random`), then compares outputs over a hostile matrix (~12,000+ cases per function family).
- No source or test changes.

### What was actually verified (evidence, this session)
- `python oracle_verify_vuln.py` → **0 mismatches** over hostile matrices. Non-vacuous: all code paths exercised including error branches (`ValueError` for unsupported HMAC algorithms).
- `python -m pytest tests/test_vuln.py -q` → 119 passed.
- `python -m pytest tests/test_vuln_hostile_sweep.py -q` → 18 passed.
- `python -m pytest tests/test_all_formatters_hostile_contract.py -q` → 35,373 passed.
- `python -m mypy ethscan/vuln.py` → Success: no issues.
- `python -m ruff check ethscan/vuln.py oracle_verify_vuln.py` → All checks passed.
- `python check_readme.py` → 54 commands, 0 drift.
- `git status` → clean except new `oracle_verify_vuln.py`.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.

### Approaches already failed / exhausted (do not repeat)
- Mixed-type-key formatter crash hunt: exhausted; memcached `key=str` fix guarded by `tests/test_memcached_formatter_hostile_sweep.py`. Re-audit only with a NEW angle.
- Hostile nested-shape formatter crash hunt: exhausted, all defended.
- Direct high-volume binary-parser fuzz: 4000+ random/truncated/mutated inputs per parser across `smb/ldap/mssql/oracle/netbios/snmp/mongodb/postgresql/mysql/redis` low-level `_parse_*` → only *intentional* `ValueError`; no unexpected `IndexError`/`struct.error`/`KeyError`/`TypeError`.
- Version-threshold comparison audit: all use int/tuple parsing — no float `8.10 < 8.4` class bug.
- Documented offline CLI behavior (`version`/`cidr`/`validate`/`mac`) matches README.
- Direct "never-raise unexpected exception" property tests already exist for every binary parser — do NOT add redundant ones.
- Clean-install/packaging: verified sound. Oracles now exist for: target, urlcheck, cidr, dnsbrute, dnssec, ftp, geo, hash, jwt, mac, memcached, mssql, nmap (new), ntp, oracle, osdetect (new), passwords, postgresql, radix, redis, scanner, service, smtp, snmp, ssh, **vuln (new)**, validate, web, whois.
- Property-test track exhausted (21+ `*_property.py` files); all prior "leads not yet done" already implemented.

### Precise next task
- **None critical pending.** Repo is fully green. If future work is needed, pick a NEW module that still lacks an oracle and has non-trivial pure logic (e.g. `cert._extract_subdomains` / `_is_cache_valid`, `dns._normalize_domain` / `resolve_a_records`, `headers._parse_security_headers`, `subtake._fingerprint_service`, `wifi._parse_scan_output`), write an independent stdlib/minidom oracle over a hostile matrix, and only change source if a concrete mismatch is reproduced. Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme). Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`.