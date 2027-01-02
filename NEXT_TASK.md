# Next task — none pending for a code fix; the web fetch_headers unbracketed-IPv6 fix is complete and verified

## Why
The prior handoff said the repo was green. Probing the URL paths that the earlier unbracketed-IPv6 support touched surfaced a reproducible regression: `web.fetch_headers` validated the target with `parse_url` (which brackets IPv6) but built the request from the raw target via `strip_userinfo`, so `urllib`/`http.client` still saw an unbracketed literal. `http.client` received the whole authority including the port as the host with `port=None`; `http://2001:db8::1:8080/path` therefore went to the wrong host/port instead of `[2001:db8::1]:8080`. `web`, `headers`, and `urlcheck` all funnel through `fetch_headers`/`run_web_checks`.

## Task (completed)
1. Fixed `ethscan/web.py::fetch_headers` to keep the `ParseResult` from `ensure_http_url` and build the request from `strip_userinfo(parsed.geturl())`, so bracketing and userinfo removal happen on the validated URL. `strip_userinfo` itself was not changed (its contract/oracle still preserve the URL otherwise).
2. Added 4 regression tests in `tests/test_web.py`: unbracketed IPv6, unbracketed IPv6 + userinfo, already-bracketed IPv6 (no double bracketing), and `run_web_checks` with userinfo + unbracketed IPv6 (asserts host/port and the exact request URL).

## Completion note (Sat Jan 02 2027)
- Regression validity proven: with `ethscan/web.py` temporarily reverted (sequential stash), 3 of the 4 new tests fail (`assert 'http://2001:db8::1:8080/path' == 'http://[2001:db8::1]:8080/path'`); the already-bracketed test passes either way. Restored the fix; all 4 pass.
- Focused: `pytest tests/test_web.py tests/test_headers.py tests/test_urlcheck.py tests/test_fuzz.py -q` -> 233 passed.
- Full suite + branch coverage: 78400 passed, 148 skipped, 0 failed (510.33s); TOTAL 17671/0/6808/0 = 100%; COV_EXIT=0.
- `mypy --no-incremental ethscan/ tests/` clean (441 files); `mypy --no-incremental --strict ethscan/` clean (60 files) with `types-PyYAML` installed in the temp venv (the prior config.py:923 artifact is the known missing-stubs issue, not a defect); `ruff check .` clean; `check_readme.py` 54/54, 0 drift; `bash scripts/verify_oracles.sh` exit 0 (58/58).
- 2 modified files: `ethscan/web.py` (+10/-3) and `tests/test_web.py` (+65). No pragmas/exemptions, no workflow changes, no commits (controller commits).

## Next task
- **None pending** for a code fix. Recommended bounded follow-up (verification-only, no source change): add a userinfo + unbracketed-IPv6 case to `oracle_verify_ldap.py` and `oracle_verify_oracle.py` (and their `tests/test_oracle_verify_*.py` mirrors) using the same split/reattach bracketing as `oracle_verify_target.py`, confirm 0 mismatches and exit 0, then re-run the focused tests and `verify_oracles.sh`. Do not re-run the completed dnspython precedence work, the sdist/wheel matrices, or verification-only sessions as progress.

## Known-intentional / latent (not defects)
- `oracle`/`postgresql` empty-target in-band exit 0; `cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported; `config --validate` missing-base ambiguity (documented, not a crash).
- TASK.md's `mac._extract_oui` "8 hex chars" note is stale; the function returns 6 (24-bit) and docstring/tests agree.
- Latent oracle coverage gap: `oracle_verify_ldap.py` and `oracle_verify_oracle.py` still bracket without splitting userinfo; their generated cases do not combine userinfo with an unbracketed IPv6 literal, and `verify_oracles.sh` exits 0. Mirror the same userinfo split there if fuzzing is extended to that combination (recommended next task above).