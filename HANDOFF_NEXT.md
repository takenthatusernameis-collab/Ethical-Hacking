# Handoff

## Session (Thu Dec 17 2026): MySQL HandshakeV10 part-2 fixed-length/NUL fix (committed at HEAD e7111d9) + protocol-parser audit (clean)

### Completed work
- `ethscan/mysql.py:_parse_handshake` fixed-length `MAX(13, len - 8)` part-2 field bug fixed (committed in `e7111d9` along with `tests/test_mysql.py`, `tests/test_mysql_handshake_property.py`). No uncommitted changes remain (`git status` clean, branch up to date with origin/main).
- Parser audit (this session's task): `ethscan/mongodb.py:_parse_buildinfo_response`, `ethscan/smb.py:_parse_smb_response`/`_parse_smb2_response`, `ethscan/ldap.py:_parse_ldap_response`/`_parse_attribute`, `ethscan/mssql.py:_parse_prelogin_response`.
  - Grep for the NUL-split pattern (`find`/`split`/`index`/`partition` on `b"\x00"`) across `ethscan/`: only already-fixed `mysql.py` and out-of-scope `postgresql.py`. None of the four in-scope parsers split a fixed-length field at the first NUL; all read length-prefixed/fixed-width fields with bounds checks.
  - Internal-NUL preservation confirmed for all four (mongodb BSON string value, smb1 8-byte challenge, ldap octet-string attribute value, mssql INSTINST instance name).
  - Hostile random-byte + truncation fuzz: 0 crashes, 0 shape violations.
  - Focused property tests: 10160 passed. `oracle_verify_mssql.py`: exit 0, all verifications passed.
  - **Result: no reproduced mismatch; no source or test changes made; baseline left intact** (reliability rules 6/8 — no fabrication of work).

### Verification (first-hand)
- Focused: `test_mongodb_buildinfo_property.py test_smb_response_property.py test_ldap_ber_property.py test_ldap_response_property.py test_mssql_prelogin_property.py test_mssql_prelogin_request_property.py` -> 10160 passed.
- `oracle_verify_mssql.py` -> ALL VERIFICATIONS PASSED (exit 0).
- Hostile/truncated fuzz probe -> 0 crashes / 0 mismatches; internal-NUL preservation confirmed.
- `git status` clean; `git diff --check` clean.

### What remains unresolved
- None for this audit. Pre-existing/harmless (out of scope per prior contract): `oracle`/`postgresql` empty-target in-band exit 0 and `ethscan/cli.py:4318` unreachable guard.

### Approaches already tried / ruled out
- NUL-split hunt via grep: negative. Speculative hardening of length-prefixed fields: ruled out (no reproduced mismatch).

### Next task
- None pending. Repository fully green. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.

(End of file)
