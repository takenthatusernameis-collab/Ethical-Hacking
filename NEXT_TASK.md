# Next task

## Precise next task
None blocking. Repository fully green (verified this session at HEAD `3fec491` + new test file
`tests/test_dnssec_response_property.py`, no source change):
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 50475 passed, 151 skipped, 0 failed.
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 325 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

## Current verified state
- This session added `tests/test_dnssec_response_property.py` (+49 test functions; 91 collected cases
  incl. parametrization): an independent-oracle property test for the DNSSEC response parsers
  `_parse_dnskey_response` (DNSKEY) and `_parse_ds_response` (DS), which previously had only
  fixed-example tests (`test_dnssec*`) and NO property test.
- The tests use an independent from-scratch wire encoder (no `ethscan` helper called) and an oracle
  that computes the expected result from the high-level message spec (it never re-parses the bytes):
  full-dict round-trip equality for 2000 random DNSKEY + 2000 random DS specs (known/unknown
  algorithms & digest types, key/digest lengths 0..20, multiple records, 0..4 answers), compression-
  pointer round-trips, known vectors, response-code 1..15 errors, too-short / no-answer / wrong-record-
  type handling, a 4k-case hostile-bytes fuzz per parser, and an exhaustive truncation sweep (every
  prefix) proving the parsers only return/raise nothing but a dict with the full documented key set.
  A dnspython-gated self-check validates the independent RFC 4034 key-tag oracle. No source defect
  was found (parsers correct).
- All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling
  intentionally in-band (exit 0) per their documented contract; `ethscan/cli.py` unreachable defensive
  guard out of scope; `ssl`/`tls` key_size/signature_algorithm always None on Python 3.14 (stdlib
  `_test_decode_cert` no longer returns those fields) — documented, needs DER parsing (cryptography not
  a dep). Note: `dnspython` is NOT installed in this environment, so `DNS_AVAILABLE` is False and
  `key_tag` is always None here; the dnspython-gated test is skipped (1 of the 151 skips).

## Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually (the controller stages/commits).
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate property/oracle files for already-covered helpers. Already property-tested:
  NetBIOS name encode/decode (`tests/test_netbios.py`), SNMP TLV (`tests/test_snmp_tlv_property.py`),
  LDAP BER (`tests/test_ldap_ber_property.py`), LDAP response parsers
  (`tests/test_ldap_response_property.py`), SMB response parsers (`tests/test_smb_response_property.py`),
  mongodb buildinfo (`tests/test_mongodb_buildinfo_property.py`), postgresql response parsers
  (`tests/test_postgresql_response_property.py`), DNSSEC response parsers (this session,
  `tests/test_dnssec_response_property.py`). A NEW property file for a genuinely uncovered helper is
  the accepted way to add durable progress.
- `ethscan/cli.py` unreachable guard and `ssl`/`tls` Python-3.14 key_size/signature_algorithm are out
  of scope.
- Subagent-based bug hunts fail in this environment (gateway 600s timeout / model-access limit); audit
  directly instead.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken safety controls. Candidate
genuinely-uncovered pure helpers to property-test next (confirm no existing property test first):
`oracle._parse_accept_response` / `oracle._parse_refuse_response` (decode untrusted Oracle TNS
responses; `test_oracle*` are fixed-example + hostile-sweep only), or
`mssql._parse_prelogin_response` (decode untrusted MSSQL prelogin; `oracle_verify_mssql.py` is an
independent oracle but there is no `*_property.py`).