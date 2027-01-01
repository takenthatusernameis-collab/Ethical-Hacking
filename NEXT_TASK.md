# Next task — pristine sdist/interpreter matrix at the new HEAD after the config path-segment fix

## Status
- Prior candidate (non-mapping `defaults`/`commands` in `load_config`) is committed at actual HEAD `b0c5b5b` with the `resolve.py` mypy `cast`; the prior `36ca6f9`/`3a29078`/`0272da7` references are stale for this clone.
- Working tree has one additional uncommitted fix: `ethscan/config.py:_set_nested` now rejects empty or whitespace-padded path segments before mutation. Previously `config --set 'commands..ports=80'` exited 0 and wrote an invalid empty command name (and similarly `" timeout"` options); now it exits 2 with a clear error and leaves the file byte-identical.
- Regression tests added: parametrized direct `_set_nested` and CLI `--set` tests, 8 hostile keys each (empty segments, trailing/leading dots, whitespace-padded segments).

## Verified this session (first-hand)
- Repro before/after as described; focused `tests/test_config.py` 229 passed; CLI config set/validate 26 passed; new path-segment tests 16 passed.
- Mutation check: guard disabled -> 16/16 new tests fail; restored -> 16/16 pass.
- Full suite with branch coverage: **78099 passed, 148 skipped in 471.69s**; TOTAL **17657/0/6804/0, 100%**; `COV_EXIT=0`.
- Quick gates clean: `ruff check .`; `mypy ethscan/ tests/` (441 files); `check_readme.py` 54/54; `scripts/verify_oracles.sh` exit 0 (58/58); `git diff --check` clean.
- `ethscan/config.py` 100% (630 stmts/332 branches) with `tests/test_config.py`.
- Working-tree sdist built with 3.15.3 and extracted; `tests/test_config.py` 229 passed under 3.15.3 (spot check, not the full sdist suite).

## Unresolved / intentionally out of scope
- Pristine sdist full suites at the new committed HEAD on 3.15.3/3.10.22 are not yet run; the prior matrix predates this fix.
- Intentional/known: `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported.
- Old TASK.md `mac._extract_oui` 8-hex note is stale (returns 6; docstring/tests agree).
- `config --validate` missing-base ambiguity remains a documented/known ambiguity.

## Next task
- After the controller commits the fix, build pristine sdists from the new HEAD and run the FULL branch-covered suites in clean venvs on **3.15.3** and **3.10.22**; classify failures as shipped-file gaps (minimal `MANIFEST.in`) vs environment artifacts; fix only on reproduction; re-run the in-repo full gate on 3.14 and the new config tests on 3.10/3.15 if not covered by the sdist runs.
- Build outside the repo via the declared `setuptools.build_meta` backend in a `/tmp` copy; install from the extracted sdist into clean venvs with pytest/coverage/click/PyYAML/dnspython; require 100% branch coverage.
- Do not re-probe wheel/editable/extras unchanged; do not modify `.github/workflows/**`; do not commit manually; smallest reversible change; preserve 100% branch coverage and safety controls; no coverage pragmas/exemptions; no oracle mirror expected (formatter output unchanged); do not fabricate work or repeat verification-only sessions.