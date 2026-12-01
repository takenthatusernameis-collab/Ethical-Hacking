# Next task

## Precise next task
None blocking. Repository fully green (verified this session at HEAD `fe71122` + new test file
`tests/test_mssql_prelogin_property.py` + one-line source fix in `ethscan/mssql.py`):
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 50551 passed, 151 skipped, 0 failed.
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 327 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.

## Current verified state
- This session added `tests/test_mssql_prelogin_property.py` (41 collected cases): an independent-oracle
  property test for the MSSQL PRELOGIN response parser `_parse_prelogin_response` (previously only
  fixed-example tests `test_mssql*` plus `oracle_verify_mssql.py`, whose oracle re-implements the SAME
  byte-parsing loop and so is not an independent round-trip oracle).
- The new tests use an independent from-scratch TDS wire encoder (no `ethscan` helper called) and a
  **spec-based** oracle that computes the expected dict directly from the high-level option list (it
  never re-parses the encoded bytes): 2000 random full-dict round-trips (version/encryption/instance/
  thread_id, known + unknown option types, arbitrary byte values incl. NUL / invalid UTF-8), 500
  trailing-bytes-ignored round-trips, encryption-byte mapping, version rendering, thread-id round-trip,
  duplicate-option last-wins, unknown-option ignore, header-length boundary handling (msg_len 0 / shorter
  than payload), short/empty/None + wrong-TDS-type handling, a 4k-case hostile-byte fuzz, a 4k-case
  hostile-structured fuzz, and an exhaustive truncation sweep (every prefix).
- Source fix (real, reproduced defect): `ethscan/mssql.py:396` — `_parse_prelogin_response(None)` raised
  `TypeError` because the too-short error message formatted `len(data)` on a falsy non-bytes value (the
  `not data` guard caught `None` but the message still called `len(None)`). Changed to
  `len(data) if data else 0`. Behavior-preserving for all `bytes` inputs (empty/short bytes unchanged);
  makes the exported parser return the documented error dict instead of crashing on `None`, matching the
  sibling `mongodb` parser's never-raise contract.
- All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling
  intentionally in-band (exit 0); `ethscan/cli.py` unreachable defensive guard out of scope; `ssl`/`tls`
  key_size/signature_algorithm always None on Python 3.14 (stdlib `_test_decode_cert` no longer returns
  those fields) — documented, needs DER parsing (cryptography not a dep). `dnspython` is NOT installed
  here, so `DNS_AVAILABLE` is False and `key_tag` is always None (1 of the 151 skips).

## Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually (the controller stages/commits).
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate property/oracle files for already-covered helpers. Already property-tested:
  NetBIOS name encode/decode, SNMP TLV, LDAP BER, LDAP response parsers, SMB response parsers, mongodb
  buildinfo, postgresql response parsers, DNSSEC response parsers, Oracle accept/refuse response parsers,
  and now MSSQL PRELOGIN response parser (this session). A NEW property file for a genuinely uncovered
  helper is the accepted way to add durable progress.
- `ethscan/cli.py` unreachable guard and `ssl`/`tls` Python-3.14 key_size/signature_algorithm are out
  of scope.
- Subagent-based bug hunts fail in this environment (gateway 600s timeout / model-access limit); audit
  directly instead.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken safety controls. Candidate
genuinely-uncovered pure helper to property-test next (confirm no existing `*_property.py` first):
`mysql._parse_handshake` is already covered (`tests/test_mysql_handshake_property.py`); remaining
candidates to audit for a real gap include `mssql._build_prelogin_request` (only oracle-verified, no
property test) and any other exported pure parser lacking a `*_property.py`.