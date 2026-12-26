# Handoff — target-path oracle sync verified; next: direct `_path_of` oracle

- Branch `main`; HEAD `aa40435` (committed). Working tree has two uncommitted files from this session: `oracle_verify_target.py` and `tests/test_oracle_verify_target.py`. Not committed (controller commits).
- The prior handoff (HEAD 17d82b1) was stale: it did not include aa40435's committed `_path_of` fix or the new `oracle_verify_web.py` `_parse_url` check.

## What changed

### Committed in aa40435 (previous session)

- `ethscan/target.py`: `_path_of` now strips the fragment first and starts the request target at the first `/` or `?`, whichever comes first. Before, a query containing `/` (e.g. `https://example.com?q=a b/path`) was split at that slash, so the space/control character before it was missed by `check_target_path`.
- `tests/test_target.py`, `tests/test_target_parsing_property.py`: regression/spec cases for query slashes and fragment slashes; property oracle updated to the corrected semantics.
- `oracle_verify_web.py`: added an independent stdlib oracle + hostile matrix for `_parse_url` (the function whose netloc fallback was removed in 2284040), wired into `main`.

### Uncommitted this session

- `oracle_verify_target.py`: `oracle_check_target_path` still had the OLD first-`/` logic and would ACCEPT `https://example.com?q=a b/path` while the fixed implementation correctly rejects it. Corrected it (fragment first, then earliest of `/`/`?`) and added the query-slash/control and fragment-slash cases to `generate_hostile_paths`.
- `tests/test_oracle_verify_target.py`: updated the test-local oracle copy the same way and added `test_check_target_path_oracle_agrees_on_query_slash_regression` (10 parametrized cases) so the shipped oracle cannot silently revert to the old behavior.
- No source behavior changed in this session; only the stale oracle and its regression guard.

## What was actually verified (evidence)

- Full gate first-hand after the edits:
  - `python -m pytest -q` -> 75267 passed, 159 skipped, 0 failed (493.81s). (Prior 75241 predates aa40435 and the 10 new oracle-agreement cases.)
  - `python -m mypy ethscan/ tests/` -> Success: no issues in 433 source files.
  - `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
  - `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- Focused: `pytest tests/test_oracle_verify_target.py tests/test_target.py tests/test_target_parsing_property.py` -> 490 passed.
- Standalone: `python oracle_verify_target.py` and `python oracle_verify_web.py` -> ALL VERIFICATIONS PASSED.
- Reproduced the old oracle divergence before the fix (`impl=reject`, old `oracle_accept=True`); the new test fails against the old oracle.
- Note: `.pytest_cache/v/cache/lastfailed` held two stale entries from a pre-fix run; cleared (not tracked).

## Remaining / known limitations (intentionally out of scope)

- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) and `ethscan/cli.py:4318` unreachable defensive guard remain as documented. Do not change without a reproduced contract violation.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Next task

Add a direct `_path_of` differential oracle to `oracle_verify_target.py` and wire it into its `main` / `test_standalone_oracle_verifier_passes` path, with a test asserting `verify_path_of() == []` over the hostile matrix (including the new query-slash and fragment-slash cases).

Rationale: the shipped verifier now covers `check_target_path` accept/reject, but the aa40435 fix was in the private `_path_of` itself. The test-only `tests/test_target_parsing_property.py` already covers `_path_of` directly, so this is hardening the shipped standalone verifier, not fixing a known failure. Implement an independent stdlib-based extractor (fragment first, then earliest of `/`/`?`), add `verify_path_of` and a matrix, keep oracle and implementation semantics identical, and rerun focused -> full gate. If a mismatch appears, fix the smallest layer (implementation vs oracle) with evidence, not by weakening either.

## Approaches already tried / ruled out

- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep nesting, cyclic YAML, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards). Do not re-probe unchanged.
- The aa40435 `_path_of` first-`/` split and the stale `oracle_verify_target.oracle_check_target_path` first-`/` split: both fixed/updated. The old oracle accepted space/control characters hidden in a query before a slash (reproduced before the fix).