# Next task

## Status: none pending

The protocol-parser fixed-length/NUL audit is complete: `ethscan/mongodb.py:_parse_buildinfo_response`, `ethscan/smb.py:_parse_smb_response`/`_parse_smb2_response`, `ethscan/ldap.py:_parse_ldap_response`/`_parse_attribute`, and `ethscan/mssql.py:_parse_prelogin_response` were audited (independent spec oracles + hostile/truncated fuzz). None exhibits the fixed-length/NUL class fixed in `mysql.py`; all use length-prefixed/fixed-width fields with bounds checks and preserve internal NUL bytes. No defect was reproduced, so no source or test changes were made and the baseline was left intact.

This session (Thu Dec 17 2026): no assignment existed; baseline re-verified green first-hand — `pytest -q` 71627 passed / 147 skipped / 0 failed; `mypy ethscan/ tests/` clean (383 source files); `ruff check ethscan/ tests/` clean; working tree clean, up to date with origin/main. No source or test changes made (no fabrication of work; no in-scope gap).

Evidence: `pytest -q` 71627 passed; `mypy` success; `ruff` all checks passed; `git status` clean.

### Constraints (for any future task)
- Do not modify `.github/workflows/**`.
- Do not commit manually (controller commits).
- Preserve the out-of-scope `oracle`/`postgresql` empty-target in-band contract (exit 0) and the `ethscan/cli.py:4318` unreachable guard.
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract); apply the smallest safe fix for one module at a time; mirror any affected `oracle_verify_*.py`; add unit (+CLI if reachable) tests; rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme); preserve safety.

(End of file)
