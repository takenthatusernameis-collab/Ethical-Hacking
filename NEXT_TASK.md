# Next task — `load_config` non-mapping coercion contract decision (sdist matrix at HEAD 3030c09 complete)

## Status
- HEAD `3030c09` includes the config path-segment guard. The assigned pristine-sdist matrix is complete and green: 3.15.3 sdist 78099/148/0, 100%; 3.10.22 sdist 78094/153/0, 100% (non-root, `--network host`; the bridge-netns attempt had 1 environment failure, do not retry); 3.14 in-repo 78099/148/0, 100%. Coverage exits 0; the 3.10 pytest exit is inferred from the clean 0-failure/0-error summary (`COV_EXIT=0` verified separately).
- No `ethscan/` or test changes this session; only docs/TASK.md (uncommitted; controller commits).

## Next task
- Decide whether `load_config` should signal instead of silently coercing a present non-mapping `defaults`/`commands` value to `{}`. Reproduce first with a minimal config; inspect the public contract and `oracle_verify_config.py`. Then either record a no-change decision with evidence or implement the smallest safe signal (CLI-visible warning/error preserving the library return contract) + regression test + oracle mirror if affected + full gate (pytest, coverage 100%, ruff, check_readme, oracles; mypy only if reconciled).
- Constraints: no `.github/workflows/**` changes; no manual commits (controller commits); smallest reversible change; preserve 100% branch coverage/safety controls; no coverage pragmas/exemptions; do not weaken validation; rerun focused then full gates on 3.14 and affected sdist cells after any code/test change.
- Open separate observation: mypy 1.15 in `/tmp/mypy1venv` reports 41 `import-untyped` yaml errors without `types-PyYAML` and 36 errors in 12 files with it installed; the prior clean claim was not reproduced with that toolchain. Reconcile separately; do not block on it unless it overlaps.
- Do not re-run the completed matrix or wheel/editable/extras; do not fabricate work or repeat verification-only sessions as progress.