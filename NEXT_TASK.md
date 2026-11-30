# Next task

## Precise next task
None blocking. Repository fully green (verified this session at HEAD `7a36b13` + new test file + one-line `ethscan/ldap.py` fix):
- `coverage run --branch --source=ethscan -m pytest -q` -> 50315 passed, 147 skipped, 0 failed.
- `coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 321 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

## Current verified state
- This session added `tests/test_ldap_response_property.py` (+10 tests): an independent-oracle property test
  for the LDAP response parsers `_parse_search_entry` and `_parse_ldap_message` (plus `_parse_result_content`
  via dispatch), which previously had no property test (unlike the BER primitives covered by
  `tests/test_ldap_ber_property.py`).
- This session also fixed a real defect in `ethscan/ldap.py:392`: `_parse_ldap_message` appended to
  `result["entries"]` without ensuring the key exists, so calling it directly with a fresh `{}` and a
  `searchResultEntry` op raised `KeyError`. Changed to `result.setdefault("entries", []).append(...)`.
  `_parse_ldap_response` pre-seeds `entries: []` so the bug only surfaced for direct callers; the fix is
  behavioral-identical when the caller pre-seeds and robust otherwise.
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
  `tests/test_snmp_tlv_property.py`; LDAP BER primitives in `tests/test_ldap_ber_property.py`; LDAP
  response parsers now in `tests/test_ldap_response_property.py`). A NEW property file for a genuinely
  uncovered helper is the accepted way to add durable progress.
- `ethscan/cli.py` unreachable guard and `ssl`/`tls` Python-3.14 key_size/signature_algorithm are out
  of scope.
- Subagent-based bug hunts fail in this environment (gateway 600s timeout / model-access limit); audit
  directly instead.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken safety controls. Candidate
genuinely-uncovered pure helpers to property-test next (confirm no existing property test first):
`mongodb._parse_buildinfo_response`, `smb` message parsers (`_parse_smb_response`/`_parse_smb2_response`
and the SMB2 context parsers). Verify they lack a property test before adding.
