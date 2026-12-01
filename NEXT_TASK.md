# Next task

## Precise next task
None blocking. Repository fully green (verified this session at HEAD `faa9ccc` + new test file
`tests/test_mssql_prelogin_request_property.py`; no `ethscan/` source changes):
- `python -m coverage run --branch --source=ethscan -m pytest -q` -> 60556 passed, 151 skipped, 0 failed
  (prior 50551; +10005 from the new parametrized property cases).
- `python -m coverage report` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 328 source files (was 327; +1 new test file).
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `git status` -> only `tests/test_mssql_prelogin_request_property.py` untracked. Not committed (controller commits).

## Current verified state
- This session added `tests/test_mssql_prelogin_request_property.py` (~10005 collected cases): an
  independent-oracle property test for the MSSQL PRELOGIN *request builder* `_build_prelogin_request`
  (previously only fixed-example tests `test_mssql*` plus `oracle_verify_mssql.py`; no `*_property.py`
  existed for the builder).
- The new tests use an independent from-scratch wire encoder and spec-based oracle (never calling any
  `ethscan` helper) to assert: output is input-independent (builder hardcodes all option values and
  ignores its `version`/`encryption`/`instinst`/`threadid` params), matches the documented TDS header
  + VERSION/ENCRYPTION/INSTINST/THREADID option layout (22 bytes), never raises for any input, and
  round-trips through `_parse_prelogin_response` -> {"version": "0.0.0", "encryption": "OFF",
  "instance_name": "", "thread_id": None, "error": None}. Includes a 2000-case seeded input fuzz.
- All previously documented limitations unchanged: `oracle`/`postgresql` empty-target handling
  intentionally in-band (exit 0); `ethscan/cli.py` unreachable defensive guard out of scope; `ssl`/`tls`
  key_size/signature_algorithm always None on Python 3.14 (stdlib `_test_decode_cert` no longer returns
  those fields) — documented, needs DER parsing (cryptography not a dep). `dnspython` is NOT installed
  here, so `DNS_AVAILABLE` is False and `key_tag` is always None (1 of the 151 skips).

## Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits).
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql`.
- Do not add duplicate property/oracle files for already-covered helpers. Already property-tested:
  NetBIOS name encode/decode, SNMP TLV, LDAP BER, LDAP response parsers, SMB response parsers,
  mongodb buildinfo, postgresql response parsers, DNSSEC response parsers, Oracle accept/refuse
  response parsers, MSSQL PRELOGIN response parser, and now MSSQL PRELOGIN request builder
  (`_build_prelogin_request`). A NEW property file for a genuinely uncovered helper is the accepted
  way to add durable progress.
- `ethscan/cli.py` unreachable guard and `ssl`/`tls` Python-3.14 key_size/signature_algorithm are out
  of scope.
- Subagent-based bug hunts fail in this environment (gateway 600s timeout / model-access limit); audit
  directly instead.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value,
verifiable improvement and reproduce it first — do not speculate or weaken safety controls. Candidate
genuinely-uncovered pure helpers to audit next (confirm no existing `*_property.py` first): scan
`ethscan/*.py` for exported pure parsers/builders lacking a matching `tests/test_*_property.py`.
