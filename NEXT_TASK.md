# Next task

## This session (Thu Dec 03 2026, vuln._finding property test — green, +11, base HEAD `15d4c47`)

### What changed
- Fresh AST audit (top-level `def` per `ethscan/*.py`, `\b<name>\b` refs across `tests/*.py` + `oracle_verify_*.py`, property coverage by module PREFIX `test_<mod>..._property.py`) found a genuine gap: `vuln._finding` (vuln.py:618) is a pure finding-dict builder backing `run_vuln`/the report formatters with ZERO direct test references — only indirect via `run_vuln`. `vuln` had property files for the document validators but none for `_finding`.
- Added `tests/test_vuln_finding_property.py` (11 collected cases). Independent from-scratch oracle (`{k: entry[k] for k in REQUIRED}` then `update(extra)`, never calls the production helper) re-derives the contract. Locks: five required keys copied verbatim (`KeyError` if any missing), `extra` merged on top (can override and add keys), `dict` type guarantee, returns a new dict (input not mutated), determinism; spec vectors including heterogeneous value types; 4000-case seeded fuzz vs oracle; 3000-case never-raise sweep over valid entries.
- No `ethscan/` source change: an exploratory probe found NO defect; the builder matches its documented contract.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_vuln_finding_property.py -q` -> 11 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62517 passed, 147 skipped, 0 failed (baseline 62506; +11).
- `python -m coverage report` -> TOTAL 100% (16315 stmts, 6186 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 361 source files (was 360; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_vuln_finding_property.py` untracked. Base HEAD `15d4c47`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `15d4c47`, +11). Do NOT fabricate work or repeat a verification-only session as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate. Remaining zero-ref pure helpers (re-verify each with a direct `grep` first): `dnsbrute._format_records_table`, `nmap._parse_host`, `fileio.csv_writer` (trivial one-line factory — low value). Avoid `ssh._ssh_connect` (network/subprocess, impure). Modules with NO `*_property.py` (excluding out-of-scope cli/main): `completion`/`fileio`/`geo`/`headers`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

## This session (Thu Dec 03 2026, dnsbrute CSV row-builder property test + ruff F401 unblock — green, +31, base HEAD `788ffd9`)

### What changed
- AST audit found a genuine gap: `dnsbrute._dnsbrute_csv_header` (dnsbrute.py:741), `_dnsbrute_subdomain_row` (dnsbrute.py:761), `_dnsbrute_axfr_row` (dnsbrute.py:785) are pure CSV row builders backing `format_dnsbrute_report_csv` with ZERO direct test references. `dnsbrute` had only `test_dnsbrute_normalize_list_property.py`.
- Added `tests/test_dnsbrute_csv_rows_property.py` (31 cases). Independent from-scratch oracles re-derive every column from the documented 14-column spec. Locks header order + fresh-list + width parity; subdomain row spec vectors, `resolved` truthiness, space-joined A/AAAA + empty, `list[str]`/width, non-mutation, determinism; axfr row spec vectors, success/error `or ""` collapse, `depth`/`zone` defaulting (missing->`1`/`domain`; present falsy `depth=0`/`zone=None` win), `list[str]`/width, non-mutation, determinism; 4000+4000 fuzz vs oracles + 3000 never-raise hostile sweep.
- No `ethscan/` source change (builders correct; first oracle draft miscounted blanks, fixed).
- Unblocked ruff: removed two unused imports (`tempfile`, `os`) from `tests/test_report_ports_passwords_property.py` (pre-existing F401 at base HEAD, cheap deterministic fix, precedent set).

### Verified first-hand (evidence)
- `pytest tests/test_dnsbrute_csv_rows_property.py -q` -> 31 passed.
- `coverage run --branch --source=ethscan -m pytest -q` -> 62506 passed, 147 skipped, 0 failed.
- `coverage report` -> TOTAL 100% (16315 stmts, 6186 branches, 0 missing).
- `mypy ethscan/ tests/` -> Success: no issues in 360 source files.
- `ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> M `tests/test_report_ports_passwords_property.py`, ?? `tests/test_dnsbrute_csv_rows_property.py`. Base HEAD `788ffd9`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo green, 100% coverage (base HEAD `788ffd9`, +31). To find a real gap, AST-audit every `ethscan/*.py` top-level `def`, count `\b<name>\b` refs across `tests/*.py` + `oracle_verify_*.py`, match property coverage by module PREFIX. Pick a pure helper with a real contract, only indirect coverage, no property file; reproduce a concrete gap, apply smallest safe fix, rerun focused then full gate. Remaining zero-ref pure helpers: `dnsbrute._format_records_table`, `nmap._parse_host`, `ssh._ssh_connect`, `vuln._finding`, `fileio.csv_writer` (trivial factory, low value). `cli.*` out of scope. Modules with NO `*_property.py` (excl. cli/main): `fileio`/`geo`/`headers`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

## This session (Thu Dec 03 2026, dnssec CSV row-builder property test — green, +36, base HEAD `7f08481`)

### What changed
- AST audit (top-level `def` per `ethscan/*.py`, `\b<name>\b` refs across `tests/*.py` + `oracle_verify_*.py`, property coverage matched by module PREFIX) found a genuine gap: `dnssec._dnssec_csv_header` (dnssec.py:781), `dnssec._dnssec_row` (dnssec.py:801) and `dnssec._dnssec_status_row` (dnssec.py:836) are pure CSV row builders backing `format_dnssec_report_csv` with ZERO direct test references. `dnssec` had `test_dnssec_response_property.py` (covers the DNSKEY/DS response parsers) but NO test for the CSV row builders.
- Added `tests/test_dnssec_csv_rows_property.py` (36 collected cases). Independent from-scratch oracles (never call the production helpers) re-derive every column from the documented spec. Locks: header == documented 14-column order + fresh-list guarantee + width parity with rows; `_dnssec_row` spec vectors, `validated`→`"true"`/`"false"` rendering, `list[str]`/width guarantee, input non-mutation, determinism; `_dnssec_status_row` count-derivation spec vectors, success/error rendering, `list`-only (not tuple) count rule, falsy-items `or []` short-circuit to `"0"`, oracle equality, input non-mutation; 4000-case row fuzz + 4000-case status fuzz vs oracles + 3000-case never-raise hostile sweep.
- No `ethscan/` source change: an exploratory probe found NO defect; the builders match their documented contracts (the tuple-vs-list and falsy-`or []` behaviors are intentional hostile-shape handling, not bugs — locked explicitly by dedicated tests).

### What was verified first-hand (evidence)
- `python -m pytest tests/test_dnssec_csv_rows_property.py -q` -> 36 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62415 passed, 147 skipped, 0 failed (was 62379; +36).
- `python -m coverage report` -> TOTAL 100% (16315 stmts, 6186 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 353 source files (was 352; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_dnssec_csv_rows_property.py` untracked. Base HEAD `7f08481`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `7f08481`, +36). To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, possibly a source fix), rerun focused then the full gate. Remaining zero-ref pure helpers include: `ftp._normalize_findings`, `smtp._normalize_findings`/`_normalize_users`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `snmp._normalize_findings`/`_escape_markdown`, `vuln._finding`/`_scan_host`, `dnsbrute._format_records_table`/`_dnsbrute_csv_header`/`_dnsbrute_subdomain_row`/`_dnsbrute_axfr_row`/`_run_axfr_for_zone`, `netbios._escape_markdown`/`_name_fields`, `nmap._parse_host`, `ssh._ssh_connect`, `subtake._resolve_and_check`, `trace._recursive_trace`/`_write_hops`, `completion._expand_path`. Modules with NO `*_property.py` (excluding out-of-scope cli/main): `completion`/`fileio`/`geo`/`headers`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

---

## This session (Thu Dec 03 2026, ldap._is_ldaps_target property test + source fix — green, +6, base HEAD `6ec53e7`)

### What changed
- AST audit found a genuine gap the stale "remaining" lists missed: `ldap._is_ldaps_target` (ldap.py:170) is a pure boolean classifier backing `run_ldap` (ldap.py:579) with ZERO direct test references — only indirect via `run_ldap`/`_normalize_target`. `ldap` had property files for `ldap_response`/`ldap_ber` but none for `_is_ldaps_target`.
- Added `tests/test_ldap_is_ldaps_target_property.py` (6 collected cases). Independent from-scratch oracle (never calls `_is_ldaps_target`) re-implements: split on `://`, strip, lower, compare to `ldaps`, require separator. Locks spec vectors (case variants, whitespace, missing separator, non-ldaps schemes, empty/None, lookalikes), `bool` type guarantee, determinism, 4000-case seeded fuzz vs oracle, and a never-raise hostile sweep.
- Fixed a REAL defect the test surfaced: `_is_ldaps_target` crashed with `TypeError` on truthy non-string inputs (`123`, `3.14`, `True`) because `target or ""` returns the int itself, then `"://" in 123` fails. Widened the annotation to `target: object` and added an early `isinstance(target, str)` guard returning `False` — the helper now never raises on hostile input, matching its documented "pure boolean classifier" contract. No behavioral change for valid `ldaps://`/`ldap://` URLs.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_ldap_is_ldaps_target_property.py -q` -> 6 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62379 passed, 147 skipped, 0 failed (was 62373; +6).
- `python -m coverage report` -> TOTAL 100% (16315 stmts, 6186 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 352 source files (was 351; annotation widened).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `6ec53e7`, +6). To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, possibly a source fix like this session), rerun focused then the full gate. Remaining zero-ref pure helpers include: `ftp._normalize_findings`, `smtp._normalize_findings`/`_normalize_users`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `snmp._normalize_findings`/`_escape_markdown`, `vuln._finding`/`_scan_host`, `dnsbrute._format_records_table`/`_dnsbrute_csv_header`/`_dnsbrute_subdomain_row`/`_dnsbrute_axfr_row`/`_run_axfr_for_zone`, `dnssec._dnssec_csv_header`/`_dnssec_row`/`_dnssec_status_row`, `netbios._escape_markdown`/`_name_fields`, `nmap._parse_host`, `ssh._ssh_connect`, `subtake._resolve_and_check`, `trace._recursive_trace`/`_write_hops`, `completion._expand_path`.

---

### What changed
- Fixed a deterministic blocker introduced by the prior HEAD commit (`6ec53e7`): `tests/test_cidr_is_ipv4_property.py` imported `typing.Any`/`typing.cast` but never used them, so `ruff check` failed with 2 F401 errors. Removed the unused import line. No source change.
- Added `tests/test_mongodb_build_message_property.py` (20 collected cases). No `ethscan/` source change.
- Genuine gap found by a fresh AST audit: `mongodb._build_mongodb_message` (mongodb.py:110) is a pure binary builder (16-byte little-endian Wire Protocol header + payload) backing `_build_buildinfo_request`/the buildInfo probe with ZERO direct test references. `mongodb` had `test_mongodb_buildinfo_property.py` (covers `_parse_buildinfo_response`) but NO test for the message framer.

### What the new test locks (independent from-scratch oracle via `struct.pack("<IIII")`, never calls the production helper)
- Spec vectors (empty, buildInfo OP_QUERY, zeros, max-uint32, small) -> exact bytes.
- `bytes` type guarantee; total length == `16 + len(data)`; `messageLength` field == total; `data` preserved verbatim as suffix; input non-mutation; determinism.
- 4000-case seeded fuzz vs independent oracle + 2000-case header-field agreement fuzz + 3000-case never-raise sweep + int32 boundary round-trips + empty/large payload edges.
- No defect found: the framer matches the documented Wire Protocol contract.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_mongodb_build_message_property.py -q` -> 20 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62373 passed, 147 skipped, 0 failed (was 62353; +20).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 351 source files (was 350; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed (was 2 F401 errors before the fix).
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> `tests/test_cidr_is_ipv4_property.py` modified (1 deletion), `tests/test_mongodb_build_message_property.py` untracked. Base HEAD `6ec53e7`.

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Remaining ZERO-direct-ref pure helpers (re-verify each with a direct `grep` first): `ldap._is_ldaps_target`, `smtp._normalize_findings`/`_normalize_users`, `ftp._normalize_findings`, `vuln._finding`, `dnssec._dnssec_csv_header`/`_dnssec_row`/`_dnssec_status_row`, `netbios._escape_markdown`, `snmp._normalize_findings`/`_escape_markdown`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `nmap._parse_host`, `dnsbrute._format_records_table`/`_dnsbrute_csv_header`/`_dnsbrute_subdomain_row`/`_dnsbrute_axfr_row`. Modules still with NO property file (excluding out-of-scope cli/main): `completion`/`fileio`/`geo`/`headers`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `6ec53e7`, +20). Do NOT fabricate work or repeat a verification-only session as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Thu Dec 03 2026, whois normalize coercers property test — green, +74, base HEAD `b4d0520`)

### What changed
- Added `tests/test_whois_normalize_property.py` (74 collected cases). No `ethscan/` source change.
- Genuine gap found by a fresh AST audit: `whois._normalize_parsed` (whois.py:314), `whois._normalize_str_list` (whois.py:326) and `whois._normalize_hops` (whois.py:337) are pure hostile-input coercers backing `format_whois_report_markdown` / `format_whois_report_csv` with ZERO direct test references. `whois` had `test_whois.py` + `test_whois_parse_property.py` + `test_whois_referral_property.py` + `test_whois_branch_gaps.py` + `test_whois_formatter_hostile_sweep.py` + `test_oracle_verify_whois.py` but NO `*_property.py` for these three coercers.

### What the new test locks (independent from-scratch oracles, never calls the production helpers)
- `_normalize_parsed`: non-dict -> `{}`; dict -> identity. Spec vectors, `dict` type guarantee, identity preservation, idempotence, non-mutation.
- `_normalize_str_list`: non-list/tuple -> `[]`; list/tuple -> `[str(x) ...]`. Spec vectors, `list[str]` type guarantee, element identity preservation, list/tuple subclass acceptance, idempotence, non-mutation.
- `_normalize_hops`: non-list/tuple -> `[]`; list/tuple -> `[item for item in hops if isinstance(item, dict)]`. Spec vectors, `list[dict]` type guarantee, dict-element preservation, list/tuple subclass acceptance, idempotence, non-mutation.
- 4000-case seeded fuzz per helper vs independent oracles + 3000-case never-raise sweeps performing exact formatter ops (`.get`, `join`, iteration).
- No defect found: all three match their documented "formatters never raise on hostile shapes" contract.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_whois_normalize_property.py -q` -> 74 passed.
- `python -m pytest -q` -> 62332 passed, 147 skipped, 0 failed (was 62258; +74).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 349 source files (was 348; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_whois_normalize_property.py` untracked. Base HEAD `b4d0520`.

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Remaining ZERO-direct-ref pure helpers (re-verify each with a direct `grep` first): `cidr._is_ipv4` (no property file, trivial), `mongodb._build_mongodb_message`, `ldap._is_ldaps_target`, `smtp._normalize_findings`/`_normalize_users`, `ftp._normalize_findings`, `vuln._finding`, `dnssec._dnssec_csv_header`/`_dnssec_row`/`_dnssec_status_row`, `netbios._escape_markdown`, `snmp._normalize_findings`/`_escape_markdown`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `nmap._parse_host`. Modules still with NO property file: `cidr`/`cli`(out of scope)/`completion`/`fileio`/`geo`/`headers`/`main`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version` (dnsbrute/whois/hash/radix/target/passwords/report/smb/vuln/fuzz/config/subtake/brute now covered).

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `b4d0520`, +74). Do NOT fabricate work or repeat a verification-only session as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, radix network-merge primitive property test — green, +28, base HEAD `d8e7d7c`)

### What changed
- Added `tests/test_radix_merge_property.py` (28 collected cases). No `ethscan/` source change.
- Genuine gap found by a fresh AST audit: `radix._is_ipv4` (radix.py:35) and `radix._merge_once` (radix.py:199) are pure network-merge primitives backing `_merge_networks`/the radix-tree aggregation with ZERO direct test references. `radix` had `test_radix.py` + `test_radix_formatter_hostile_sweep.py` + `test_radix_hostile_sweep.py` but NO `*_property.py`.

### What the new test locks (independent from-scratch oracle, never calls production helpers)
- `_is_ipv4`: spec vectors (v4 True / v6 False), `bool` type guarantee, agreement with `network.version == 4`.
- `_merge_once` (single left-to-right pass): spec vectors (empty, single, nested→supernet, adjacent→supernet, disjoint kept, duplicate collapsed, mixed v4/v6 kept separate, docstring 3-network example stays at 2 nets after ONE pass), `list`-of-networks guarantee, count-never-increases, output sorted by `(version, network_address)`, no duplicates, input non-mutation.
- Fixpoint (repeated `_merge_once`) equals an independent stdlib `ipaddress.collapse_addresses` oracle per family (4000-case fuzz), is pairwise non-overlapping, idempotent; plus a 3000-case never-raise sweep and explicit nested/adjacent IPv6 + mixed-family non-cross-collapse vectors.
- No defect found.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_radix_merge_property.py -q` -> 28 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62229 passed, 147 skipped, 0 failed (was 62201; +28).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 347 source files (was 346; +1).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_radix_merge_property.py` untracked. Base HEAD `d8e7d7c`.

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Remaining ZERO-direct-ref pure helpers (re-verify each with a direct `grep` first): `dnsbrute._normalize_list` (no property file), `cidr._is_ipv4` (no property file, trivial), `whois._normalize_parsed`/`_normalize_str_list`, `mongodb._build_mongodb_message`, `ldap._is_ldaps_target`, `smtp._normalize_findings`/`_normalize_users`, `ftp._normalize_findings`, `vuln._finding`, `dnssec._dnssec_csv_header`/`_dnssec_row`/`_dnssec_status_row`, `netbios._escape_markdown`, `snmp._normalize_findings`/`_escape_markdown`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `nmap._parse_host`. Modules still with NO property file (radix now covered): `cidr`/`cli`(out of scope)/`completion`/`dnsbrute`/`fileio`/`geo`/`headers`/`main`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `d8e7d7c`, +28). Do NOT fabricate work or repeat a verification-only session as progress. If future work is needed, FIRST re-run the full gate and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX. Pick a pure helper with a real contract, only indirect coverage, and no property file for it (good next candidates: `dnsbrute._normalize_list`, `whois._normalize_parsed`/`_normalize_str_list`, `cidr._is_ipv4`); reproduce a concrete gap, apply the smallest safe fix (often a new property test), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, hash MD4/HMAC primitive property test — green, +41, base HEAD `7e30441`)

### What changed
- Added `tests/test_hash_md4_property.py` (41 collected cases). No `ethscan/` source change.
- Genuine gap found by a fresh AST audit: `hash._rol32` (hash.py:52), `hash._md4_hmac` (hash.py:116) and `hash._hmac_hex` (hash.py:222) are pure MD4/HMAC primitives backing `_md4_digest`/`_compute_peppered_hash`/`_compute_password_hash` with ZERO direct test references. `hash` had no `*_property.py`.

### What the new test locks (independent from-scratch oracle, never calls production helpers)
- `_rol32`: 32-bit left rotation (masked); spec vectors, 32-bit range, identity at shift 0/32, `ValueError` for shift > 32. Oracle uses 32-bit binary-string rotation.
- `_md4_hmac`: RFC 2104 HMAC-MD4; from-scratch MD4 oracle validated against published RFC 1320 vectors, key>64-byte hashing branch, 16-byte output, oracle equality.
- `_hmac_hex`: hashlib-backed algs match stdlib `hmac.new(...).hexdigest()`, `md4` matches the from-scratch HMAC-MD4 oracle, `ntlm`/unknown/`""`/`"MD4 "`/`"sha-1"` raise `ValueError`; lowercase hex of correct length.
- 4000-case `_rol32` fuzz, 4000-case `_md4_hmac` fuzz, 2000-case `_hmac_hex` fuzz (all vs oracle) + two 3000-case never-raise sweeps. No defect found (MD4 not exposed by hashlib here, so the pure-Python path is exercised).

### What was verified first-hand (evidence)
- `python -m pytest tests/test_hash_md4_property.py -q` -> 41 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62201 passed, 147 skipped, 0 failed (was 62160; +41).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 346 source files (was 345; +1).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_hash_md4_property.py` untracked. Base HEAD `7e30441`.

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Remaining ZERO-direct-ref pure helpers (re-verify with `grep` first): `dnsbrute._normalize_list`, `radix._is_ipv4`/`_merge_once`, `cidr._is_ipv4`, `whois._normalize_parsed`/`_normalize_str_list`, `mongodb._build_mongodb_message`, `ldap._is_ldaps_target`, `smtp._normalize_findings`/`_normalize_users`, `ftp._normalize_findings`, `vuln._finding`, `dnssec._dnssec_csv_header`/`_dnssec_row`/`_dnssec_status_row`, `netbios._escape_markdown`, `snmp._normalize_findings`/`_escape_markdown`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `nmap._parse_host`. Modules still with NO property file (hash/target/passwords now covered): `cidr`/`cli`(out of scope)/`completion`/`dnsbrute`/`fileio`/`geo`/`headers`/`main`/`memcached`/`radix`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `7e30441`, +41). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it (good next candidates: `hash._rol32`/`_md4_hmac`/`_hmac_hex`, `dnsbrute._normalize_list`, `radix._merge_once`, `whois._normalize_parsed`/`_normalize_str_list`); reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, target raw-string parsing property test — green, +57, base HEAD `a08e9a6`)

### What changed
- Added `tests/test_target_parsing_property.py` (57 collected cases). No `ethscan/` source change.
- Genuine gap found by a fresh AST audit (top-level `def` per `ethscan/*.py`, `\b<name>\b` refs across `tests/*.py` + `oracle_verify_*.py`, property coverage matched by module PREFIX `test_<mod>..._property.py`): `target._host_of` (target.py:219), `target._path_of` (target.py:276) and `target._bracket_ipv6_netloc` (target.py:63) are pure raw-target parsing helpers backing `check_target_host`/`check_target_path`/`parse_url` with ZERO direct test references (only indirect via those public wrappers). `target` had NO `*_property.py` at all.

### What the new test locks (independent from-scratch oracle, never calls the production helpers)
- `_host_of`: strip -> drop `scheme://` -> prefix up to the earliest of `/`, `?`, `#`; userinfo and port kept, case preserved.
- `_path_of`: strip -> drop scheme -> from the first `/` (else the first `?`) up to the first `#` after it (fragment excluded); the `/`-before-`?` precedence is locked (`host?q=a/b` -> `/b`, `host#f/x` -> `/x`).
- `_bracket_ipv6_netloc`: brackets an unbracketed IPv6 authority (with optional `:port`), leaves already-bracketed / IPv4 / userinfo / non-IP netlocs unchanged; idempotent.
- Spec vectors (all three), `str`/`ParseResult` type guarantees, idempotence, input non-mutation, a 4000-case seeded hostile-shape fuzz vs the oracle (host/path) and a 4000-case netloc fuzz (bracket), plus two 3000-case never-raise sweeps.
- No defect found: all three match their documented contracts.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_target_parsing_property.py -q` -> 57 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62160 passed, 147 skipped, 0 failed (was 62103; +57).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 345 source files (was 344; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_target_parsing_property.py` untracked (controller commits; not committed manually).

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Remaining ZERO-direct-ref pure helpers (re-verify each with a direct `grep` first): `hash._rol32`/`_md4_hmac`/`_hmac_hex` (module has NO property file), `dnsbrute._normalize_list` (no property file), `radix._is_ipv4`/`_merge_once` (no property file), `cidr._is_ipv4` (no property file, trivial), `whois._normalize_parsed`/`_normalize_str_list`, `mongodb._build_mongodb_message`, `ldap._is_ldaps_target`, `smtp._normalize_findings`/`_normalize_users`, `ftp._normalize_findings`, `vuln._finding`, `dnssec._dnssec_csv_header`/`_dnssec_row`/`_dnssec_status_row`, `netbios._escape_markdown`, `snmp._normalize_findings`/`_escape_markdown`, `ntp._normalize_findings`, `oracle._normalize_findings`, `report._parse_ports`/`_load_passwords`, `nmap._parse_host`. Modules still with NO property file (target now covered): `cidr`/`cli`(out of scope)/`completion`/`dnsbrute`/`fileio`/`geo`/`hash`/`headers`/`main`/`memcached`/`radix`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; base HEAD `a08e9a6`, +57). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it (good next candidates: `hash._rol32`/`_md4_hmac`/`_hmac_hex`, `dnsbrute._normalize_list`, `radix._merge_once`, `whois._normalize_parsed`/`_normalize_str_list`); reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, independent re-verification — no gap, HEAD `250de66`)

### What changed
- None. No source or test changes; working tree clean at HEAD `250de66`, up to date with origin/main. (Controller commit `250de66` already staged/committed the passwords coercers property test and handoff docs at HEAD `30b925e`.)

### Why no work was performed
- No prior agent assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md both said "None pending; repo fully green". Independently re-verified the FULL gate first-hand rather than trusting the claim. Per reliability rules 6/8, did not fabricate work and did not repeat a verification-only session as progress.

### What was verified first-hand (evidence)
- python -m pytest -q -> 62103 passed, 147 skipped, 0 failed
- python -m mypy ethscan/ tests/ -> Success: no issues in 344 source files
- python -m ruff check ethscan/ tests/ check_readme.py -> All checks passed
- python3 check_readme.py -> 54 commands, 0 drift both directions; exit 0
- python -m coverage run --branch --source=ethscan -m pytest -q -> 62103 passed, 147 skipped, 0 failed; coverage report -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing)

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage (first-hand re-verified this session at HEAD `250de66`). oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.

### Precise next task
None pending. Repository fully green with 100% coverage (first-hand re-verified this session at HEAD `250de66`). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. Reproduce a concrete gap (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, passwords report-coercer property test — green, +43, HEAD `30b925e`)

### What changed
- Added `tests/test_passwords_coercers_property.py` (43 collected cases). No `ethscan/` source change.
- Genuine gap found by a fresh AST audit: `passwords._as_passwords_list` (passwords.py:37) and `passwords._as_audit_rows` (passwords.py:46) are pure hostile-input coercers backing all three audit formatters (`format_audit_report_json`/`_markdown`/`_csv`) with ZERO direct test references. `passwords` had no `*_property.py`; the hostile sweep only exercised the formatters, not these coercers.

### What the new test locks (independent from-scratch oracle, never calls production helpers)
- `_as_passwords_list`: list/tuple -> `[str(x) ...]`; str -> `[value]`; else `[]`. Spec vectors, `list[str]` guarantee, list-subclass, idempotence, non-mutation.
- `_as_audit_rows`: non-list/tuple -> `[]`; items must be list/tuple len 2 (else skipped); non-str password -> `str(...)`; non-dict eval_data -> `{}`. Spec vectors, pair-shape/type guarantee, tuple-subclass, idempotence, non-mutation.
- 4000-case seeded hostile fuzz vs oracle + 3000-case never-raise sweep performing exact formatter ops (`len`, `pwd.replace`, `eval_data.get` defaults, `json.dumps`).
- No defect found.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_passwords_coercers_property.py -q` -> 43 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62103 passed, 147 skipped, 0 failed (was 62060; +43).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 344 source files (was 343; +1).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_passwords_coercers_property.py` untracked (controller commits; not committed manually).

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Remaining ZERO-direct-ref pure helpers (re-verify with `grep` first): `hash._rol32`/`_md4_hmac`/`_hmac_hex`, `target._bracket_ipv6_netloc`/`_host_of`/`_path_of`, `whois._normalize_parsed`/`_normalize_str_list`, `mongodb._build_mongodb_message`, `ldap._is_ldaps_target`, `smtp._normalize_findings`/`_normalize_users`, `ftp._normalize_findings`, `vuln._finding`, `cidr._is_ipv4`, `radix._is_ipv4`, `dnsbrute._normalize_list`. Modules with NO property file: `fileio`/`headers`/`recon`/`resolve`/`ssl`/`stale`/`subdomains`/`tls`/`version` (thin wrappers or I/O).

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session at HEAD `30b925e`). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, vuln document-validator property test — green, +40, HEAD `89a5d42`)

### What changed
- Added `tests/test_vuln_document_property.py` (40 collected cases). No `ethscan/` source change.
- Genuine gap found by a corrected AST audit (the audit MUST match property files by module prefix `test_<mod>..._property.py`; a naive per-file module-name extraction wrongly reports `osdetect`/`vuln` as uncovered — `test_osdetect_match_property.py` and `test_vuln_document_property.py` exist): `vuln._service_document` (vuln.py:631), `vuln._tls_document` (vuln.py:660), `vuln._certificate_document` (vuln.py:694) are pure `(document, reason)` validators backing `run_vuln` (vuln.py:838/860/916-918) and the report formatters, with ZERO direct test references (only indirect via a few fixed `run_vuln` cases). `vuln` has `test_vuln_version_range_property.py` but no property test for these document validators.

### What the new test locks (independent from-scratch oracle, never calls the production helpers)
- `_service_document`: None->(None,None); non-dict->({"results":[]},"not a JSON object"); results not list->({"results":[]},"no 'results' list"); list->dict entries only, with "entries that are not objects" reason iff any dropped; else ({"results":entries},None).
- `_tls_document`: None->(None,None); non-dict->(empty doc,"not a JSON object"); versions/ciphers coerced to [] with the versions-note taking PRIORITY over the ciphers-note.
- `_certificate_document`: None->(None,None); non-dict->({"cert":{}},"not a JSON object"); cert not dict->({"cert":{}},"no 'cert' object"); else ({"cert":cert},None).
- Spec vectors (all three), pair-shape guarantee, None-in/None-out, input non-mutation, document idempotence (re-feeding a returned doc yields the same doc), a 4000-case seeded hostile-shape fuzz vs the oracle, and a 3000-case never-raise sweep.
- No defect found: all three match their documented "never raise, name the unusable file" contract.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_vuln_document_property.py -q` -> 40 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62044 passed, 147 skipped, 0 failed (was 62004; +40).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 342 source files (was 341; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_vuln_document_property.py` untracked (controller commits; not committed manually).

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.
- Refined-audit evidence for the next agent: modules with NO property file AND NO oracle are `cli`(out of scope)/`completion`/`fileio`/`headers`/`recon`/`resolve`/`ssl`/`stale`/`subdomains`/`tls`/`version` — all thin wrappers or I/O. Genuine uncovered PURE helpers still live inside modules that DO have a property file, e.g. `config._option_is_known` (0 refs), `ldap._is_ldaps_target` (0 refs), `smtp._normalize_findings`/`_normalize_users` (0 refs), `ftp._normalize_findings` (0 refs), `mongodb._build_mongodb_message` (0 refs), `vuln._finding` (0 refs). Re-verify any candidate with a direct `grep` before writing.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session at HEAD `89a5d42`). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, and match property coverage by module PREFIX (`test_<mod>..._property.py`) — not by exact file stem. Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, smb security-normalizer property test — green, +36, HEAD `356ca14`)

### What changed
- Added `tests/test_smb_security_normalizers_property.py` (36 collected cases). No `ethscan/` source change.
- Genuine gap found by a corrected AST audit (the prior two sessions' "nothing pending" was accurate for *verification*, but a real coverage-by-contract gap remained): `smb._normalize_security_flags` (smb.py:384) and `smb._normalize_security_mode` (smb.py:397) are pure hostile-input coercers backing the markdown/CSV formatters (smb.py:883-986, `join(flags)` + `0x{mode:02x}`) with ZERO dedicated test references (only indirect). The existing `test_smb*` tests exercise only the wire parsers.

### What the new test locks (independent from-scratch oracle, never calls the production helpers)
- `_normalize_security_flags`: non-list/tuple -> `[]`; list/tuple -> `[str(x) ...]`; list-subclass accepted; idempotent; always `list[str]`.
- `_normalize_security_mode`: bool -> `int(bool)`; int -> unchanged (incl. negative/huge); everything else -> `0`; always plain `int` (never bool); idempotent.
- Spec vectors (both), type-guarantee checks, idempotence, a 4000-case seeded hostile-shape fuzz vs the oracle, and a 3000-case never-raise sweep that also performs the exact formatter ops (`"|".join`, `0x{:02x}`, `0x{:04x}`).
- No defect found: both helpers match their documented "formatters never raise" contract.

### What was verified first-hand (evidence)
- `python -m pytest tests/test_smb_security_normalizers_property.py -q` -> 36 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 62004 passed, 147 skipped, 0 failed (was 61968; +36).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 341 source files (was 340; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_smb_security_normalizers_property.py` untracked (controller commits; not committed manually).

### Unresolved / evidence for the next task
- None pending; repo fully green with 100% coverage. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session at HEAD `356ca14`). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def` and count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py` (the prior "0 reference" lists in this file were produced by a buggy `\b`-before-`_` regex — `_`-prefixed names DO match `\b`; re-verify any candidate with a direct `grep`). Pick a pure helper with a real contract, only indirect coverage, and no `*_property.py`; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, independent re-verification — no gap, HEAD `0e3a17f`)

### What changed
- None. No source or test changes; working tree clean at HEAD `0e3a17f`, up to date with origin/main.

### Why no work was performed
- No prior agent assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md both said "None pending; repo fully green". Independently re-verified the FULL gate first-hand rather than trusting the claim. Per reliability rules 6/8, did not fabricate work and did not repeat a verification-only session as progress.

### What was verified first-hand (evidence)
- python -m pytest -q -> 61968 passed, 147 skipped, 0 failed
- python -m mypy ethscan/ tests/ -> Success: no issues in 340 source files
- python -m ruff check ethscan/ tests/ check_readme.py -> All checks passed
- python3 check_readme.py -> 54 commands, 0 drift both directions; exit 0
- python -m coverage run --branch --source=ethscan -m pytest -q -> 61968 passed, 147 skipped, 0 failed; coverage report -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing)

### Unresolved / evidence for the next task
- None pending; repo fully green. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.

### Precise next task
None pending. Repository fully green with 100% coverage (first-hand re-verified this session at HEAD `0e3a17f`). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (python -m coverage run --branch --source=ethscan -m pytest -q, then mypy/ruff/check_readme) and do not trust a stale "green" claim. Reproduce a concrete gap (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, independent re-verification — no gap)

### What changed
- None. No source or test changes; working tree clean at HEAD `50ba6e2`, up to date with origin/main.

### Why no work was performed
- No prior agent assignment existed; HANDOFF_NEXT.md/NEXT_TASK.md both said "None pending; repo fully green". Independently re-verified the FULL gate first-hand rather than trusting the claim.

### What was verified first-hand (evidence)
- python -m pytest -q -> 61968 passed, 147 skipped, 0 failed
- python -m mypy ethscan/ tests/ -> Success: no issues in 340 source files
- python -m ruff check ethscan/ tests/ check_readme.py -> All checks passed
- python3 check_readme.py -> 54 commands, 0 drift both directions; exit 0
- python -m coverage run --branch --source=ethscan -m pytest -q -> 61968 passed, 147 skipped, 0 failed; coverage report -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing)

### Unresolved / evidence for the next task
- None pending; repo fully green. oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard remain intentionally out of scope.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.

### Precise next task
None pending. Repository fully green with 100% coverage (independently re-verified first-hand this session). Do NOT fabricate work or repeat verification-only sessions as progress. If future work is needed, FIRST re-run the full gate (python -m coverage run --branch --source=ethscan -m pytest -q, then mypy/ruff/check_readme) and do not trust a stale "green" claim. Reproduce a concrete gap (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate.

---

## This session (Wed Dec 02 2026, install dev toolchain + verify gate + fix DNSSEC key_tag oracle)

### What changed
- Installed dev toolchain: pytest 9.2.0, mypy 2.4.1, ruff 0.17.6, coverage 7.18.0, dnspython (pip install).
- Fixed a REAL defect in tests/test_dnssec_response_property.py: the independent oracle _oracle_key_id did not match dns.dnssec.key_id (the production standard used by ethscan/dnssec.py:377). It wrongly skipped RDATA byte index 2 (protocol) and returned 0 for algorithm 0, while dnspython folds big-endian 16-bit pairs over the whole RDATA plus an RSAMD5 special case. The known-vector value 41382 matched dnspython, confirming production was correct and the oracle was wrong. Rewrote _oracle_key_id to replicate dns.dnssec.key_id exactly (incl. RSAMD5). No ethscan/ source change.
- No other source/test changes.

### What was verified first-hand (evidence)
- python -m pytest -q -> 61968 passed, 147 skipped, 0 failed (was 5 failures pre-fix, all in test_dnssec_response_property.py; 0 after fix).
- python -m mypy ethscan/ tests/ -> Success: no issues in 340 source files.
- python -m ruff check ethscan/ tests/ check_readme.py -> All checks passed.
- python3 check_readme.py -> 54 commands, 0 drift both directions; exit 0.
- python -m coverage run --branch --source=ethscan -m pytest -q -> 61968 passed, 147 skipped, 0 failed; coverage report -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- git status -> only tests/test_dnssec_response_property.py modified (uncommitted; controller commits).

## Precise next task
None pending. Repository fully green with 100% coverage (independently re-verified first-hand this session; working tree has tests/test_dnssec_response_property.py modified only).
- python -m coverage run --branch --source=ethscan -m pytest -q -> 61968 passed, 147 skipped, 0 failed; coverage report -> TOTAL 100%.
- python -m mypy ethscan/ tests/ -> Success: no issues found.
- python -m ruff check ethscan/ tests/ check_readme.py -> All checks passed.
- python3 check_readme.py -> 54 commands, 0 drift; exit 0.

## Session (Tue Dec 01 2026, brute `_default_port` property test — green, +24)

## Session (Tue Dec 01 2026, brute `_default_port` property test)
- No prior agent assignment existed; the prior handoff said "None pending; repo fully green (61940 passed)". Per reliability rules I did NOT trust that claim: re-ran the FULL gate first-hand at HEAD `b9441d3` (tree clean). Confirmed 61940 passed / 100% coverage / mypy / ruff / check_readme all green — accurate, not stale.
- Per rules 6/8, did NOT repeat a verification-only session as progress. Audited every `ethscan/*.py` `def` (AST) for a pure helper lacking a `*_property.py` AND an `oracle_verify_*`, then cross-checked test references. The only remaining genuinely-uncovered pure helpers are `brute._default_port`, `completion._expand_path` (a thin `os.path.expanduser` wrapper) and `fileio.csv_writer` (a writer factory, not pure); `cli.*` helpers are out of scope. Picked `brute._default_port` (brute.py:73-77) — a pure protocol->port classifier (exact `"ssh"` -> `DEFAULT_SSH_PORT` 22, everything else -> `DEFAULT_FTP_PORT` 21) with NO `*_property.py`, NO `oracle_verify_*`, and no `test_*` naming it (only indirect via `run_brute`/`test_run_brute_ssh_default_port`).
- Added `tests/test_brute_default_port_property.py` (24 collected cases): an independent from-scratch oracle (never calls `_default_port`, re-derives 22/21 from the documented defaults) covering curated spec vectors, agreement with the published `DEFAULT_SSH_PORT`/`DEFAULT_FTP_PORT` constants, the `SUPPORTED_PROTOCOLS` mapping, the plain-`int` return type, case-sensitivity/whitespace/unicode-lookalike edges (`"SSH"`/`"ssh "`/Cyrillic/fullwidth all -> 21), a broad non-`"ssh"` fall-through corpus, a 4000-case seeded fuzz, a 4000-case `"ssh"`-mutation-biased fuzz, a 3000-case never-raise hostile non-string fuzz, and the `== "ssh"` duck-typing path.
- No `ethscan/` source change: an exploratory probe found NO defect; the helper matches its documented contract (case-sensitive exact match, FTP fall-through for everything else).

### What was actually verified (evidence)
- `python -m pytest tests/test_brute_default_port_property.py -q` -> 24 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 61964 passed, 151 skipped, 0 failed (was 61940; +24).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 340 source files (was 339; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> only `tests/test_brute_default_port_property.py` untracked. Not committed (controller commits).

## Prior session (Tue Dec 01 2026, subtake `check_takeover_signature` property test)
- No prior agent assignment existed; the prior handoff said "None pending; repo fully green (61925 passed)". Per reliability rules I did NOT trust that claim: re-ran the FULL gate first-hand at HEAD `77ee60c` (tree clean). Confirmed 61925 passed / 100% coverage / mypy / ruff / check_readme all green — accurate, not stale.
- Per rules 6/8, did NOT repeat a verification-only session as progress. Audited every `ethscan/*.py` `def` (AST) for a pure helper lacking a `*_property.py` AND an `oracle_verify_*`, then cross-checked test references. Found a genuine gap the prior "exhausted" audit missed: `ethscan/subtake.py` `check_takeover_signature` (subtake.py:...) is a pure first-match-wins, case-insensitive substring classifier over a 35-entry `TAKEOVER_SIGNATURES` table. `grep` shows only 7 fixed examples in `test_subtake.py` (one per a few services + one case check); `subtake` has NO `*_property.py` and NO `oracle_verify_*`. (The prior audit dismissed `subtake` as "`_escape`/`_normalize_*` wrappers" and overlooked this non-trivial classifier.)
- Added `tests/test_subtake_takeover_signature_property.py` (15 collected cases): an independent from-scratch oracle (never calls `check_takeover_signature`, re-implements the documented lowercased-substring + table-order first-match algorithm) covering curated per-service spec vectors, the substring-not-suffix edge, the first-match-wins ordering (incl. a two-service name resolving to the earlier table entry regardless of concatenation order), the real overlap quirk that `desk.com` shadows both `zendesk.com` and `freshdesk.com`, verbatim-cname echo + exact result keys, a no-match parametrized guard, a 4000-case seeded fuzz vs the oracle, a per-signature case-folding fuzz, and a 3000-case never-raise hostile fuzz.
- No `ethscan/` source change: the helper matches its documented contract; the new test found no defect (the `Desk.com` shadowing is correct per the substring + ordering contract, not a bug).

### What was actually verified (evidence)
- `python -m pytest tests/test_subtake_takeover_signature_property.py -q` -> 15 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 61940 passed, 151 skipped, 0 failed (was 61925; +15).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 339 source files (was 338; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> only `tests/test_subtake_takeover_signature_property.py` untracked. Not committed (controller commits).

## Prior session (Tue Dec 01 2026, config `_normalize_format_key` property test)
- No prior agent assignment existed; the prior handoff said "None pending; repo fully green (61902 passed)". Per reliability rules I did NOT trust that claim: re-ran the FULL gate first-hand at HEAD `60360b3` (latest commit added `test_fuzz_finding_status_property.py`; tree clean). Confirmed 61902 passed / 100% coverage / mypy / ruff / check_readme all green — the green claim was accurate, not stale.
- Per rules 6/8, did NOT repeat a verification-only session as progress. Audited `ethscan/*.py` for an exported pure helper lacking BOTH a `*_property.py` AND an `oracle_verify_*` AND any dedicated `test_*` reference (AST scan of every `def`, cross-checked against all `tests/*.py` + `oracle_verify_*.py`).
- Found a genuine gap: `ethscan/config.py` `_normalize_format_key` (config.py:209-228) is a pure dict remap with a documented contract (non-dict -> identity passthrough; no `"format"` key -> identity passthrough of the same object; `"format"` present -> new dict with `"format"` removed and `"fmt"` set unless already present; input never mutated). `grep -rn "_normalize_format_key" tests/ oracle_verify_*.py` returns nothing; only indirect coverage via `build_default_map`. `config` has NO `*_property.py` and NO `oracle_verify_*`.
- Added `tests/test_config_normalize_format_key_property.py` (23 collected cases): an independent from-scratch oracle (never calls `_normalize_format_key`) covering non-dict identity passthrough (parametrized over None/bool/int/float/nan/inf/str/bytes/tuple/list/set/frozenset/object/complex), no-`format` identity passthrough, `format`->`fmt` remap, no-clobber of an existing `fmt`, other-keys preservation, input non-mutation, verbatim copy of 12 value types, new-dict-only-when-present identity semantics, idempotence after the first remap, a 4000-case seeded dict fuzz vs the oracle, an exhaustive subset x value-matrix sweep, and a 3000-case never-raise hostile fuzz.
- No `ethscan/` source change: the helper matches its documented contract; the new test found no defect.

### What was actually verified (evidence)
- `python -m pytest tests/test_config_normalize_format_key_property.py -q` -> 23 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 61925 passed, 151 skipped, 0 failed (was 61902; +23).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 338 source files (was 337; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> only `tests/test_config_normalize_format_key_property.py` untracked. Not committed (controller commits).

## Session (Tue Dec 01 2026, fuzz `_is_finding_status` property test)
- No prior agent assignment existed; the prior handoff said "None pending; repo fully green (61840 passed)". Per reliability rules I did NOT trust that claim: re-ran the FULL gate first-hand at HEAD `7569c05` (latest commit touched only handoff docs; last code change `4809895`). Confirmed 61840 passed / 100% coverage / mypy / ruff / check_readme all green — the green claim was accurate, not stale.
- Per rules 6/8, did NOT repeat a verification-only session as progress. Audited `ethscan/*.py` for an exported pure helper lacking BOTH a `*_property.py` AND an `oracle_verify_*` AND any dedicated `test_*` reference (AST scan of every `def`, cross-checked against all `tests/*.py` + `oracle_verify_*.py`).
- Found a genuine gap: `ethscan/fuzz.py` `_is_finding_status` (fuzz.py:111-128) is a pure status-code classifier with a documented contract (non-int -> not a finding; 404/429/5xx -> not a finding; every other int -> finding). The prior handoff claimed it was "already directly unit-tested in test_fuzz.py" — that claim is FALSE: `grep -rn "_is_finding_status(" tests/` returns nothing; it is only exercised indirectly via `run_fuzz`/formatters. `fuzz` has NO `*_property.py` and NO `oracle_verify_*`.
- Added `tests/test_fuzz_finding_status_property.py` (62 collected cases): an independent from-scratch oracle (never calls `_is_finding_status`) covering curated spec vectors, an exhaustive `-100..1200` int sweep, a 4000-case int fuzz (incl. huge/negative magnitudes), a non-int parametrized guard (str/float/list/dict/bytes/complex/nan/inf/...), the `bool`-is-`int` quirk (`True`/`False` are both findings), `IntEnum`/int-subclass handling, actual-`bool`-type, a 3000-case never-raise hostile fuzz, and a findings-count cross-check.
- No `ethscan/` source change: an exploratory probe of 30+ edge cases (bools, floats, IntEnum, int subclass, negatives, 0, 10**9, non-int) found NO defect; the helper is correct per the documented contract.

### What was actually verified (evidence)
- `python -m pytest tests/test_fuzz_finding_status_property.py -q` -> 62 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 61902 passed, 151 skipped, 0 failed (was 61840; +62).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 337 source files (was 336; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> only `tests/test_fuzz_finding_status_property.py` untracked. Not committed (controller commits).

## Session (Tue Dec 01 2026, fix broken ftp target round-trip property test)
- No prior agent assignment existed; the prior handoff claimed "None pending; repo fully green (61806 passed)" but that claim was STALE. Independently re-running the full suite first-hand surfaced a DETERMINISTIC FAILURE: `tests/test_ftp_target_version_property.py::test_normalize_target_round_trip_generated` -> `AssertionError: ::1:15046` (`('::1:15046', 21) != ('::1', 15046)`). 1 failed, 61839 passed. This is the concrete gap the reliability rules require (a focused failing check), so it was fixed rather than fabricating a new property file.
- Root cause: a TEST-GENERATOR bug in the file added at HEAD `b4cd21f`, NOT a source defect. `_render_target` chose the render form independently of the host type, so (a) IPv6 literals were rendered in the unbracketed `host_port` form (`::1:15046`), which `_normalize_target` correctly keeps whole as the host per its documented contract ("An IPv6 literal with a port must be bracketed", `ethscan/ftp.py:51-54`), and (b) colon-free hostnames could be rendered in the bracketed-IPv6 forms (`ftp://[host]:port`), which `parse_url` rejects with `TargetSpecError`. Verified `ethscan/ftp.py` `_normalize_target` is correct: a direct probe of all 9 forms x all 6 IPv6 literals showed only the unbracketed `host_port` form mis-parses (as documented); `url_port`/`ipv6_*`/`url_ipv6_*` all round-trip.
- Fix (smallest reversible change, test-only): in `_render_target`, select the form from a set valid for the host type — IPv6 literals use bare/bare_ws/host_port/url_port/ipv6_port/ipv6_default/url_ipv6_port/url_ipv6_default (with host_port/url_port bracketing the literal), and colon-free hostnames use bare/bare_ws/host_port/url_port/url_default. No `ethscan/` source change.

### What was actually verified (evidence)
- `python -m pytest tests/test_ftp_target_version_property.py -q` -> 34 passed (was 1 failed, 33 passed).
- `python -m pytest tests/ -q -k ftp` -> 820 passed, 1 skipped.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 61840 passed, 151 skipped, 0 failed (was 61839 passed + 1 failed).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 336 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> `tests/test_ftp_target_version_property.py` modified. Not committed (controller commits).

## Prior session (Tue Dec 01 2026, report audit-sort property test)
- No prior agent assignment existed; the prior handoff's task ("None pending; repo fully green") was already committed at HEAD `4aece7f` and the tree was clean. Per reliability rules 6/8, did NOT repeat a verification-only session as progress. Audited `ethscan/*.py` for an exported pure helper lacking BOTH a `*_property.py` AND an `oracle_verify_*` counterpart AND any dedicated `test_*` reference.
- Found a genuine gap: `ethscan/report.py` `_sort_audit_results` (+ `VALID_SORT_KEYS`) is a pure list-ordering helper with a documented contract (invalid/`None` key -> copy in original order; `score`/`length` numeric; `verdict` case-insensitive; stable; input not mutated) that had NO dedicated test naming it (only indirect coverage via `run_report`), NO `*_property.py`, and NO `oracle_verify_*`. (Rejected `fuzz._join_url`/`_is_finding_status` as already directly unit-tested in `test_fuzz.py`; `config`/`completion`/`version`/`headers`/`recon`/`stale`/`subtake`/`ftp`/`brute`/`resolve` helpers are formatters, thin `_normalize_*` wrappers, or already covered.)
- Added `tests/test_report_sort_property.py` (15 collected cases): an independent from-scratch oracle (a hand-written stable insertion sort, deliberately NOT Python's `sorted`, never calling `_sort_audit_results`) covering a 3000-case seeded fuzz vs the oracle, copy/non-mutation over all valid keys x both directions, invalid/`None` key order preservation (parametrized), stability on equal keys, case-insensitive verdict stability, descending numeric order, empty/single element, and a 2000-case never-raise well-typed fuzz.
- No `ethscan/` source change: an exploratory probe found NO defect; the helper is correct per the documented contract.

### What was actually verified (evidence)
- `python -m pytest tests/test_report_sort_property.py -q` -> 15 passed.
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 61447 passed, 151 skipped, 0 failed (was 61432; +15).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues in 334 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift; exit 0.
- `git status` -> `tests/test_report_sort_property.py` new. Not committed (controller commits).

## Prior session (Tue Dec 01 2026, SMTP response/version property test)
- No prior agent assignment existed; the prior handoff's task (ping ICMP/ICMPv6 wire property test) was already committed at HEAD `b29ace5` and the tree was clean. Per reliability rules 6/8, did NOT repeat a verification-only session as progress. Audited `ethscan/*.py` for an exported pure helper lacking BOTH a `*_property.py` AND an `oracle_verify_*` counterpart.
- Found a genuine gap: `ethscan/smtp.py` `_reply_code` / `_parse_smtp_response` / `_classify_vrfy` / `_assess_smtp_version` are pure response/version helpers with only fixed examples (`test_smtp.py`) and branch-gap cases (`test_smtp_branch_gaps.py`); the `*_hostile_sweep` modules only exercise the report *formatters*. `smtp` has NO `oracle_verify_smtp.py` and NO `*_property.py`. (Rejected `version`/`headers`/`recon`/`stale`/`subtake`/`ftp` — formatters or thin `_normalize_*` wrappers.)