# Next task — commit and verify the md4 test-isolation/coverage fix (test-only)

Status: implemented and verified in the working tree; controller commit pending. HEAD `1d6c462` is green but does not contain this fix.

## Root cause
The full suite had 2 reproducible failures (`test_run_check_md4_iterations_cap_reports_error`, `test_run_hash_md4_iterations_cap`: 100001 md4 iterations took the 1M hashlib path instead of the 100k pure-Python path) plus coverage gaps in `ethscan/hash.py` (60-61, 160-172, 305).

Cause: `tests/test_all_assessors_hostile_contract.py` builds its assessor list at module level by importing every `ethscan.*` module, including `ethscan.cli`. That import happened after the OpenSSL MD4 provider became available, so `ethscan.hash` registered `"md4"` at import. The cap tests then used the hashlib path, and the pure-Python PBKDF2 / HMAC-fallback / except branches went uncovered. Running `tests/test_hash.py` alone passed, confirming import-order pollution. Before the fix, full collection had `"md4"` in the registry; after the early import, it did not.

## Changes (test-only; no source edits)
- `tests/test_hash.py`: both cap tests force the pure-Python path with `monkeypatch.delitem(ethscan.hash._HASHLIB_ALGORITHMS, "md4", raising=False)`, matching the existing pure-cap test.
- `tests/test_all_assessors_hostile_contract.py`: add `import ethscan.hash` before the module-level discovery so the registry is built before the discovery imports `ethscan.cli`.

## Verified
- Full suite + branch coverage: 78444 passed, 148 skipped, 0 failed (544.68s); TOTAL 17677/0/6808/0 = 100%; `COV_EXIT=0`.
- `bash scripts/verify_oracles.sh`: exit 0, 58/58 scripts 0.
- `ruff check .`: clean. `check_readme.py`: 54 commands, 0 drift. `git diff --check`: clean.
- `mypy --no-incremental --explicit-package-bases` on the two changed files: clean, 2 files.
- Before the fix, the full-dir `-k` selection failed 2/3; after the fix, 3/3.

## Next task / constraints
- Controller: commit the two test-only changes and, if HEAD/count changes, re-run the focused hash/assessor tests and the full gate; otherwise stop. If commits are not authorized, leave the working tree as the source of truth; the repo is green.
- Do not redo completed dnspython/sdist/ldap-oracle work. No pragmas/exemptions; no `.github/workflows/**` changes; no source edits unless a new reproducible defect is found; do not run source swaps in parallel with test runs; do not commit manually unless authorized.
- Environment note: bare `mypy ethscan/ tests/` reports an unrelated pre-existing unused-ignore at `tests/test_cli_api_url_ipv6.py:15` under mypy 2.5.0 + Click 8.1.8 (that file was not modified; Click 8.1.8 still accepts `mix_stderr`). Use `--explicit-package-bases` and check the pinned version before touching it.