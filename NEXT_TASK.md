# Next task — add CLI-level regression tests for API URL userinfo + unbracketed IPv6

> Status: COMPLETE and committed, with one uncommitted lint fix. HEAD `b3ba004` contains the requested hardening of `tests/test_cli_api_url_ipv6.py` (exact `len(captured) == 1` / no-`u:p@` / bracketed-host assertions in `test_cli_cve_api_url_ipv6` and `test_cli_geo_api_url_ipv6`, plus a working CVE services fixture). That commit left an unused `from pathlib import Path` import in the CVE test, which fails `ruff check .` (F401). The working tree now has that one line removed (`git diff` is exactly that deletion), and the full gate was re-run with the fix: 78444 passed, 148 skipped, 0 failed (500.66s); TOTAL 17677/0/6808/0 = 100%; `COV_EXIT=0`; oracles 58/58 exit 0; ruff clean after the fix; `check_readme.py` 54/54 no drift; `mypy --no-incremental --explicit-package-bases ethscan/ tests/` clean, 442 files (the bare invocation trips mypy's duplicate `test_cli`/`tests.test_cli` module detection because `tests/` has no `__init__.py`; `--strict` on `ethscan/` alone is clean at 60 files with mypy 1.15.0). `git diff --check` clean. `c151519` is superseded and must not be treated as a good final state.

## Status / next task
- The assigned hardening is complete in `b3ba004`: the two `if captured:` guards are replaced by exact one-request/no-`u:p@`/bracketed-host assertions, and the CVE test now builds a real services fixture and asserts `--no-offline-fallback` behavior. The committed copy has one uncommitted leftover: an unused `from pathlib import Path` in `test_cli_cve_api_url_ipv6` (ruff F401). The working tree currently contains only that one-line deletion (`git diff`), so the next action is to commit it (controller commit) and re-run `ruff check .` plus `pytest tests/test_cli_api_url_ipv6.py -q`. If the controller commits it, the repo is fully green and there is no pending task; otherwise fix/commit that one line before any further work. Do not rewrite history or reuse `c151519`. Otherwise, reproduce one concrete reproducible issue first, then the smallest safe change + regression test + full gate. Do not redo the completed dnspython precedence work, the sdist/wheel matrices, or the ldap/oracle follow-up.

## Why
The source fix for API base URLs carrying userinfo plus an unbracketed IPv6
literal is complete and verified at the module level and end-to-end, but the
CLI boundary has no committed regression test. A future refactor of the CLI
argument plumbing (or of the fetchers) could silently reintroduce the bug:
`http.client` receives `u:p@host:port` as the host with `port=None` and the
request never goes out, so the command reports a failed lookup.

## Task (test-only; no source changes)
Add CLI-level tests using `click.testing.CliRunner` and a fake
`urllib.request.urlopen` that records `request.full_url` and returns a valid
response. Cover at least:

- `mac --target 00:11:22:33:44:55 --api-url http://u:p@2001:db8::1:18080 --no-cache`
- `cert --target example.com --api-url http://u:p@2001:db8::1:18092 --no-cache`
- `cve --cve-id CVE-2024-0001 --api-url http://u:p@2001:db8::1:18093/base --no-cache`
- `geo --target 8.8.8.8 --geo-api-url http://u:p@2001:db8::1:18090 --no-cache`

For each: assert exit 0, exactly one request, the captured URL contains no
`u:p@` and has a bracketed host (`http://[2001:db8::1]:<port>/...`), and the
command handles the fake response (vendor / CT list / CVE data / country).
Add one unbracketed variant (`http://u:p@::1:<port>...`) per command where
the CLI accepts it; the module-level and manual CLI probes already prove the
behavior, so these tests are regression locks. Verify the real option/argument
names in `ethscan/cli.py` or `--help` before writing; the names above are
from the current CLI.

## Verification for the next agent
- New CLI tests, then `pytest tests/test_cli.py -q` and the focused URL tests
  (`tests/test_target.py tests/test_web.py tests/test_fuzz.py
  tests/test_mac.py tests/test_cert.py tests/test_cve.py tests/test_geo.py
  tests/test_oracle_verify_web.py -q`).
- `mypy --no-incremental ethscan/ tests/`, `mypy --no-incremental --strict ethscan/`,
  `ruff check .`, `check_readme.py`, `bash scripts/verify_oracles.sh`.
- Full suite + branch coverage if the test count changes (expect 100%,
  `COV_EXIT=0`); the current full gate is 78427 passed / 148 skipped / 0 failed
  (513.81s), TOTAL 17677/0/6808/0 = 100%.

## Constraints
- Test-only; no pragmas/exemptions, no `.github/workflows/**` changes, no
  source edits unless a new test fails for a real reason. Controller commits.
- Do not redo the completed dnspython precedence work, the sdist/wheel
  matrices, the ldap/oracle oracle follow-up (already committed in `be12732`),
  or verification-only sessions as progress.

## Already verified (do not redo blindly)
- `ethscan/target.py::strip_userinfo_bracketed` (parse -> bracket IPv6 -> strip
  userinfo), applied inside the try blocks of `_fetch_geo_data`,
  `_fetch_mac_data`, `_fetch_cert_data`, `_fetch_cve_data`, and `fuzz_path`;
  invalid API URLs still return `None` (verified).
- `oracle_verify_web.py::bracket_ipv6` now splits/reattaches userinfo; the old
  oracle returned `None`/ValueError for the same inputs. Oracle sweep 58/58 exit 0.
- Module e2e with local IPv6 servers, userinfo + bracketed/unbracketed IPv6:
  geo/mac/cert/cve 8/8 pass. Manual CLI `mac --api-url` bracketed/unbracketed:
  2/2, exit 0, vendor returned.
- Full gate: 78427 passed, 148 skipped, 0 failed (513.81s);
  TOTAL 17677/0/6808/0 = 100%, `COV_EXIT=0`; oracles exit 0; mypy 441 files
  and strict 60 files clean (mypy 2.5.0); `ruff check .` clean;
  `check_readme.py` 54/54 no drift; `git diff --check` clean.
- Working tree: 13 code files changed (6 source: target/geo/mac/cert/cve/fuzz;
  1 oracle: oracle_verify_web; 6 test files) plus the two handoff docs.
  No commits (controller commits).

## Known-intentional / latent (not defects)
- `oracle`/`postgresql` empty-target in-band exit 0; `cli.py:4318` unreachable
  defensive guard; PBKDF2+NTLM unsupported; `config --validate` missing-base
  ambiguity (documented, not a crash).
- TASK.md's `mac._extract_oui` "8 hex chars" note is stale; the function
  returns 6 (24-bit) and docstring/tests agree.
- The prior ldap/oracle oracle follow-up is already committed in `be12732`;
  do not redo it.