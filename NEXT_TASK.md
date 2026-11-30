# Next task

## Precise next task
None blocking. Repository fully green (verified this session at HEAD `5cf2e51` + new test file `tests/test_smb_response_property.py`, no source change):
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 50384 passed, 147 skipped, 0 failed.
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 322 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

## Current verified state
- This session added `tests/test_smb_response_property.py` (+69 tests): an independent-oracle property
  test for the SMB response parsers `_parse_smb_response` (SMB1) and `_parse_smb2_response` (SMB2) plus
  the negotiate-context sub-parsers (`_parse_smb2_negotiate_contexts` / `_parse_preauth_integrity_context`
  / `_parse_encryption_capabilities`), which previously had only fixed-example tests (no property test).
- The tests use independent from-scratch SMB1/SMB2 encoders (no `ethscan` helper called) and assert
  full-dict round-trip equality vs an independent oracle, known vectors, a 4k-case hostile-bytes fuzz
  per parser, and an exhaustive truncation sweep (every prefix) proving the parsers only return/raise
  nothing but a dict/list with the full documented key set. No source defect was found (parsers correct).
- All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling
  intentionally in-band (exit 0) per their documented contract; `ethscan/cli.py` unreachable defensive
  guard out of scope; `ssl`/`tls` key_size/signature_algorithm always None on Python 3.14 (stdlib
  `_test_decode_cert` no longer returns those fields) — documented, needs DER parsing (cryptography not
  a dep).

## Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually (the controller stages/commits).
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate property/oracle files for already-covered helpers (NetBIOS name
  encode/decode is oracle-tested in `tests/test_netbios.py`; SNMP TLV in `tests/test_snmp_tlv_property.py`;
  LDAP BER primitives in `tests/test_ldap_ber_property.py`; LDAP response parsers in
  `tests/test_ldap_response_property.py`; SMB response parsers now in `tests/test_smb_response_property.py`).
  A NEW property file for a genuinely uncovered helper is the accepted way to add durable progress.
- `ethscan/cli.py` unreachable guard and `ssl`/`tls` Python-3.14 key_size/signature_algorithm are out
  of scope.
- Subagent-based bug hunts fail in this environment (gateway 600s timeout / model-access limit); audit
  directly instead.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken safety controls. Candidate
genuinely-uncovered pure helper to property-test next (confirm no existing property test first):
`mongodb._parse_buildinfo_response`. Verify it lacks a property test before adding.