# Next task — none pending: md4 test-isolation/coverage fix committed and verified

Status: COMPLETE at commit `9566625` (controller checkpoint with an empty commit message; contains the test-only fix and the handoff docs). `1d6c462` is the green baseline without the fix. Working tree was clean and in sync with `origin/main` before this doc update.

## What was done
- `tests/test_hash.py`: both md4 cap tests force the pure-Python path with `monkeypatch.delitem(ethscan.hash._HASHLIB_ALGORITHMS, "md4", raising=False)`.
- `tests/test_all_assessors_hostile_contract.py`: add `import ethscan.hash` before module-level discovery so the registry is built before the discovery imports `ethscan.cli`.
- No source edits, no pragmas/exemptions, no workflow changes. Committed in `9566625` (empty message; do not rewrite history without approval).

## Verified
- `pytest tests/test_hash.py tests/test_all_assessors_hostile_contract.py -q`: 639 passed.
- `pytest -q -k "md4"` (full collection): 67 passed, 78525 deselected.
- Full suite + branch coverage: 78444 passed, 148 skipped, 0 failed (540.45s); TOTAL 17677/0/6808/0 = 100%; COV_EXIT=0.
- `ruff check .`: clean; `check_readme.py`: 54 commands, 0 drift; `git diff --check`: clean.
- `bash scripts/verify_oracles.sh`: exit 0, 58/58 scripts 0.
- `mypy --no-incremental --explicit-package-bases ethscan/ tests/` with Click 8.5.1: Success, 442 files.
- `mypy --no-incremental --strict ethscan/` with types-PyYAML: Success, 60 files.
- With preinstalled Click 8.1.8, non-strict mypy reports one pre-existing unused-ignore at `tests/test_cli_api_url_ipv6.py:15` (8.1.8 still accepts `mix_stderr`); latest Click is clean. File unmodified; not a code defect.

## Unresolved / known-intentional (not defects)
- `oracle`/`postgresql` empty-target in-band exit 0; `cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported; `config --validate` missing-base ambiguity (documented, not a crash).
- TASK.md's `mac._extract_oui` "8 hex chars" note is stale; the function returns 6 (24-bit) and docstring/tests agree.
- `9566625` has an empty commit message; if clean history is required, amend/reword with force-push approval.

## Next task
- Controller: commit the two handoff doc files (`HANDOFF_NEXT.md`, `NEXT_TASK.md`) and confirm the tree is clean; `9566625` is the code/test final state. If a descriptive commit message is required, amend `9566625` only with force-push approval.
- None pending otherwise. Repository is fully green at `9566625` with 100% branch coverage and all gates current. Do not redo the md4 fix, dnspython precedence work, sdist/wheel matrices, or ldap/oracle follow-up.
- If a bounded task is required: controller-only commit-message cleanup (amend `9566625` with force-push approval) or optional test hardening. Otherwise stop; do not fabricate work or repeat verification-only sessions.
- Constraints: test-only unless a new reproducible defect is found; no pragmas/exemptions; no `.github/workflows/**` changes; controller commits; do not run source swaps in parallel with test runs.