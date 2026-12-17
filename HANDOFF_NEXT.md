# Handoff

## Session (Thu Dec 17 2026): fixed MySQL HandshakeV10 part-2 fixed-length/NUL bug

### Defect reproduced (pre-fix)
`ethscan/mysql.py:_parse_handshake` read `auth-plugin-data-part-2` as a
NUL-terminated slice and started the auth-plugin name at the first `0x00`.
Per Protocol::HandshakeV10 the field is fixed-length `MAX(13, len - 8)`, so a
scramble containing an internal NUL truncated `salt2` and garbled
`auth_plugin_name`. Reproduced with a spec-compliant len-21 packet
(`salt2 = b"12\x00345678901\x00"`, plugin `mysql_native_password`):
pre-fix -> `salt2='12'`, `auth_plugin_name='34567890'`; post-fix ->
`salt2='12\x00345678901'`, `auth_plugin_name='mysql_native_password'`.
A random 20-byte scramble has an internal NUL in the first 12 bytes with
probability ~4.7%, so this misreported the plugin/salt for a meaningful share
of real MySQL handshakes.

### Fix (ethscan/mysql.py + tests)
- Parse the fixed `MAX(13, auth_plug_len - 8)` part-2 field (0 when length is
  0), strip one trailing NUL for the reported `salt2`, and start the plugin
  name after the fixed field (no first-NUL search).
- Updated the independent property oracle to the spec layout (12-char scramble
  + terminator, `MAX(13, len-8)`, internal NULs allowed) and added assertions
  for `salt2`/`auth_plugin_name`.
- Updated two unit tests that had codified the old split-at-NUL behavior and
  added `test_run_mysql_handshake_internal_nul_in_salt2` (end-to-end via
  `run_mysql`/connector).

### Verification (first-hand)
- Focused: `tests/test_mysql.py tests/test_mysql_handshake_property.py` -> 132 passed.
- Full: `coverage run --branch --source=ethscan -m pytest -q` -> 71616 passed,
  157 skipped, 0 failed; TOTAL 100% (16763 stmts, 6368 branches, 0 missing).
- `mypy ethscan/ tests/` -> clean (383 files); `ruff check ethscan/ tests/
  check_readme.py` -> clean; `check_readme.py` -> 54 commands, 0 drift;
  `git diff --check` clean.
- Working tree changes are uncommitted (controller should commit):
  `ethscan/mysql.py`, `tests/test_mysql.py`, `tests/test_mysql_handshake_property.py`.

### What remains unresolved
- None for this defect. Pre-existing/harmless: a minimal len-0 packet returns
  early and omits `salt2`/`auth_plugin_name` keys (the protocol says length 0
  means no plugin-auth fields). Out of scope per prior contract: `oracle`/
  `postgresql` empty-target in-band exit 0 and `ethscan/cli.py:4318` unreachable
  guard.

### Approaches already tried / ruled out
- The old split-at-first-NUL model and the old property oracle
  (`min(len-8,13)`, 13 random salt2 bytes) are superseded; do not revert. The
  two updated unit tests previously codified the bug; keep the new fixed-length
  expectations.

### Next task
- Audit the remaining protocol parsers for the same fixed-length/NUL class:
  `ethscan/mongodb.py:_parse_buildinfo_response`, `ethscan/smb.py:_parse_smb_response`
  and `_parse_smb2_response`, `ethscan/ldap.py:_parse_ldap_response`/`_parse_attribute`,
  `ethscan/mssql.py:_parse_prelogin_response`. Build independent spec oracles,
  fuzz hostile/truncated inputs, and fix only a reproduced mismatch (smallest
  change + regression test + oracle mirror). Constraints: do not modify
  `.github/workflows/**`; do not commit manually (controller commits); preserve
  the out-of-scope items; rerun focused then the full gate
  (pytest+coverage/mypy/ruff/check_readme).

(End of file - total 44 lines)