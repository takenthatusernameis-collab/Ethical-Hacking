# Next task — none pending; repo green at HEAD `36ca6f9` (all interpreter/sdist cells current)

## Status
- Prior candidate resolved: `load_config` silently coerced a present non-mapping `defaults`/`commands` section to `{}` (dropping the scalar). It now emits `_parse_error` (`... config 'defaults'/'commands' must be a mapping`), preserves the other valid section, and appends any duplicate-key error. `config --validate` exits 1 with the warning; `config --set` refuses (exit 2) without truncating.
- Repro before: `defaults: "oops"` + `commands: {}` -> `--validate` exit 0 and empty `{}` output. After: exit 1 with `parse_error`/warning.
- Changes are committed at HEAD `36ca6f9` (single squashed commit in this checkout; `git status` clean, `git diff --check` clean). Code diff: `ethscan/config.py` (`load_config` validation + docstring), `tests/test_config.py` (3 load-time regression tests, 1 CLI `--validate` test, 1 direct `save_config` no-truncation/coverage test; updated one old CLI assertion).
- The handoff's referenced commits `3a29078`/`0272da7` do not exist in this clone; the fix is present in `36ca6f9` and verified first-hand.

## Verified this session (first-hand, working tree)
- Full suite with branch coverage: **78078 passed, 148 skipped in 510.25s**; coverage **100% (17652/0/6800/0)**, `COV_EXIT=0`.
- Quick gates clean: `ruff check .`; `check_readme.py` 54/54 no drift; `git diff --check` clean; `scripts/verify_oracles.sh` exit 0 (58/58). `mypy` under mypy 2.5.0 shows one pre-existing unused-ignore at `ethscan/resolve.py:19` (no edits there; prior green used a different mypy version).
- Targeted `tests/test_config.py` alone: 208 passed (206 on 3.10, 2 skipped); `ethscan/config.py` 100% (0 miss/0 partial), so all new branches including duplicate+section are covered.
- Manual before/after reproduction and JSON report showing `parse_error`/warnings.
- Interpreter matrix re-run at the new code: in-repo full suite green on **3.11, 3.12, 3.13, 3.14, 3.15** (78078 passed, 148 skipped each; ~512-555s) and **3.10** (78057 passed, 169 skipped, exit 0; 169 skips vs 148 because the snap interpreter lacks dnspython). The 3.10 run needed two environment-only fixes: upgrade snap setuptools 59.6.0 -> >=61 (59.x ignores the pyproject `[project]` table, causing 4 packaging failures) and expose click/yaml to the fuzz test's isolated-HOME subprocess via `PYTHONPATH=.../python3.10/site-packages` (the test overrides HOME; with that path fuzz passes).
- Pristine sdist cells: **3.15** built from the working tree in a clean venv -> **78066 passed, 160 skipped** (first run needed `setuptools` in the venv for the sdist build; second run green). **3.10** built with snap and tested from the extracted sdist in a clean 3.10 env -> 78055 passed, 169 skipped; the only 2 failures are the same isolated-HOME/click harness artifact, and `tests/test_cli_fuzz.py` passes 2/2 with PYTHONPATH. The 3.10 sdist ships `check_readme.py` and carries version `0.1.0`.

## Unresolved / intentionally out of scope
- No functional gap. Intentional/known: `config --validate` missing-base ambiguity; `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported.
- The old TASK.md note that `mac._extract_oui` returns 8 hex chars is stale (it returns 6; docstring/tests agree).
- Environment note: snap `python3.10` has no venv/ensurepip and ships setuptools 59.6.0; the two 3.10 fuzz failures are an isolated-HOME/user-site artifact, not code.

## Next task
- **None pending.** Interpreter/sdist matrix is complete at HEAD `36ca6f9`: in-repo green on 3.10-3.15 (3.10 with the two documented harness fixes), pristine sdist green on 3.15 and effectively green on 3.10 (2 known isolated-HOME/click harness failures, both passing with PYTHONPATH). Resume only on a concrete reproducible issue.
- Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); smallest reversible change; preserve 100% branch coverage and safety controls; mirror affected oracles; no coverage pragmas/exemptions; do not fabricate work or repeat verification-only sessions.