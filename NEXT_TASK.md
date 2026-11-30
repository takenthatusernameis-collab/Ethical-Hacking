# Next task

## Precise next task
None blocking. Repository is fully green (verified this session at HEAD `a884b77` + new test file):
- `coverage run --branch --source=ethscan -m pytest -q` -> 50292 passed, 147 skipped, 0 failed.
- `coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 319 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

## Current verified state
- This session added `tests/test_ldap_ber_property.py` (+10 tests): an independent-oracle property test
  for the LDAP BER reader (`_read_length`/`_read_tlv`) and encoders (`_ber_length`/`_ber_tlv`/`_int_bytes`),
  which previously had no property test (unlike SNMP's `_parse_tlv`). No `ethscan/` source changed.
- No defect was found; the readers are correct. The new file is durable regression protection only.
- All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling
  intentionally in-band (exit 0) per their documented contract; `ethscan/cli.py` unreachable defensive
  guard out of scope; `ssl`/`tls` key_size/signature_algorithm always None on Python 3.14 (stdlib
  `_test_decode_cert` no longer returns those fields) — documented, needs DER parsing (cryptography not
  a dep).

## Constraints
- Do not modify `.github/workflows/**` or commit manually (the controller stages/commits).
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate property/oracle files for already-covered helpers (e.g. NetBIOS name
  encode/decode is already oracle-tested in `tests/test_netbios.py`; SNMP TLV in
  `tests/test_snmp_tlv_property.py`). A NEW property file for a genuinely uncovered helper is the
  accepted way to add durable progress.
- `ethscan/cli.py` unreachable guard and `ssl`/`tls` Python-3.14 key_size/signature_algorithm are out
  of scope.
- Subagent-based bug hunts fail in this environment (gateway 600s timeout / model-access limit); audit
  directly instead.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken safety controls. Candidate
genuinely-uncovered pure helpers to property-test next (confirm no existing property test first):
`ldap._parse_ldap_message`/`_parse_search_entry`, `mysql._parse_handshake`, `mongodb._parse_buildinfo`,
`smb` message parsers.