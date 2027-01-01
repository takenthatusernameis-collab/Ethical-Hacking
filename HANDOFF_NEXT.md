# Next task — pending `load_config` non-mapping coercion decision; sdist matrix at HEAD 3030c09 is complete

## Current state
- Actual HEAD is `3030c09` (config `_set_nested` path-segment guard + tests + handoff docs). The prior `36ca6f9`/`3a29078`/`0272da7` references are stale for this clone.
- Working tree: only `HANDOFF_NEXT.md`, `NEXT_TASK.md`, `TASK.md` updated by this session (uncommitted; controller commits). No `ethscan/` or test changes this session.
- The assigned pristine-sdist/interpreter matrix at `3030c09` is complete and green:
  - 3.15.3 pristine sdist (built from `git archive HEAD` in `/tmp/sdist_head`, installed in a clean venv with pytest/coverage/click/PyYAML/dnspython/setuptools): **78099 passed, 148 skipped, 0 failed**; coverage **17657/0/6804/0, 100%**; `PYTEST_EXIT=0`, `COV_EXIT=0`.
  - 3.10.22 pristine sdist, same clean tooling but non-root and `--network host`: **78094 passed, 153 skipped, 0 failed/0 errors**; coverage **100%**, `COV_EXIT=0` (verified in-container); pytest summary clean (0 FAILED/0 ERROR lines). The 5-skip delta vs 3.15/3.14 is exactly the five intentional `sys.version_info < (3, 11)` int-to-str digit-limit skips.
  - 3.14.4 in-repo full gate at HEAD: **78099 passed, 148 skipped, 0 failed**; coverage **100%**; `PYTEST_EXIT=0`, `COV_EXIT=0`.
- 3.10 environment findings (do not repeat): the first bridge-network run had 1 environment failure (`test_osdetect_banners_file_no_results_key_json` — localhost OS-detection notes in the Docker netns) plus 9 missed statements/1 partial branch from that failed exception path; `--network host` removed both. An early 3.10 venv without `setuptools` produced 4 `test_packaging.py` failures (`ModuleNotFoundError: No module named 'setuptools'`); installing setuptools fixed them with no code change.
- Logs: `/tmp/sdist315_full3.log`, `/tmp/sdist310_full3.log` (bridge-netns, superseded), `/tmp/sdist310_full4.log` (clean), `/tmp/full314_after_fix.log`; sdist at `/tmp/sdist_head/dist/ethscan-0.1.0.tar.gz`.

## Quick gates / open observations
- `ruff check .` clean; `check_readme.py` 54/54 no drift (first-hand this session).
- **Mypy open discrepancy (separate from the next task):** `/tmp/mypy1venv` mypy 1.15.0 reports 41 `import-untyped` yaml errors without `types-PyYAML` and 36 errors in 12 files with it installed (e.g., `tests/test_config.py:2717` union-attr). The prior handoff's "mypy clean (441 files)" was not reproducible with that scratch toolchain. Reconcile the mypy version/toolchain before treating mypy as green; do not let this block the load_config decision unless it overlaps.
- Stale note: old TASK.md says `mac._extract_oui` returns 8 hex chars; it returns 6 (docstring/tests agree).
- Known/intentional: `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported; `config --validate` missing-base ambiguity (documented, not a crash).

## What changed
- No `ethscan/` or test changes this session. Only handoff/TASK.md doc updates (uncommitted; controller commits). The substantive 3030c09 fix remains committed.

## Next task
- Pending from the last TASK.md session: decide whether `load_config` should signal, instead of silently coercing, a present non-mapping `defaults`/`commands` value, without changing the public return contract or breaking `oracle_verify_config.py`.
- Reproduce first with a minimal config, inspect current behavior and oracle expectations, then either (a) record a no-change decision with evidence, or (b) implement the smallest safe signal (e.g., a CLI-visible warning/error that preserves the library return contract) + regression test + mirror any affected oracle + full gate (pytest, coverage 100%, ruff, check_readme, oracles; mypy only if reconciled).
- Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); smallest reversible change; preserve 100% branch coverage and safety controls; no coverage pragmas/exemptions; do not weaken validation; if code/test changes are made, rerun focused then full gates on 3.14 and the affected sdist cells.
- Do not re-run the completed sdist matrix; do not re-probe wheel/editable/extras; do not fabricate work or repeat verification-only sessions as progress.