# Handoff

## Prior session (Sat Dec 05 2026 — oracle-verify nmap pure XML parser)

### What changed
- Added `oracle_verify_nmap.py` (standalone regression script for `ethscan.nmap.parse_nmap_xml` / `_parse_host` / `_parse_port`).
- The oracle is genuinely independent of the implementation: it re-parses the same XML with `xml.dom.minidom` (the implementation uses `xml.etree.ElementTree`) and re-implements the host/port extraction spec from scratch, then compares the full normalized host list.
- No source or test changes.

### What was actually verified (evidence, this session)
- `python oracle_verify_nmap.py` → **0 mismatches** over a 3060-case hostile matrix (3055 well-formed → 4497 hosts / 5637 ports parsed; 5 malformed → both impl and oracle raise a parse error). Non-vacuous: both ok/error branches exercised.
- `python -m pytest tests/test_nmap.py -q` → 34 passed.
- `python -m pytest -q` (full) → **62572 passed, 147 skipped, 0 failed** (263s).
- `python -m mypy ethscan/ tests/` → Success: no issues in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide).
- `python3 check_readme.py` → exit 0 (54 commands, 0 drift).
- `git status` → clean except new `oracle_verify_nmap.py` + handoff docs.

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
- Clean-install/packaging: verified sound. Oracles now exist for: target, urlcheck, cidr, dnsbrute, dnssec, ftp, geo, hash, jwt, mac, memcached, mssql, ntp, oracle, passwords, postgresql, radix, redis, scanner, service, smtp, snmp, ssh, **nmap (new)**, validate, web, whois.
- Property-test track exhausted (21+ `*_property.py` files); all prior "leads not yet done" already implemented.

### Precise next task
- **None critical pending.** Repo is fully green. If future work is needed, pick a NEW module that still lacks an oracle and has non-trivial pure logic (e.g. `cve._extract_cve_summary` / `_is_cache_valid`, or `osdetect._match_os_from_ttl` / `_match_os_from_behavior`), write an independent stdlib/minidom oracle over a hostile matrix, and only change source if a concrete mismatch is reproduced. Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme). Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`.

(End of file - total 41 lines)