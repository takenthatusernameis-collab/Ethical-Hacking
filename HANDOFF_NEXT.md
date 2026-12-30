# Handoff — Python 3.10 floor executed green; no pending task

## State
- HEAD: `9f7344b` (working tree has only the uncommitted handoff/doc edits below; no `ethscan/` or test changes). Controller commits; do not commit manually.
- 3.14 baseline (verified first-hand by the prior session at `7b3ae6b`; `9f7344b` is docs-only, so no code/test delta): `pytest -q` → 77888 passed, 148 skipped, 0 failed (~7m20s); coverage TOTAL 100% (17424 stmts, 6694 branches, 0 missing); mypy/ruff/check_readme clean; all 58 oracles exit 0.
- This session executed the declared `requires-python >=3.10` floor under a real CPython 3.10 interpreter (the one optional task left by the prior handoff). It passed; no source change was warranted.

## Python 3.10 floor — evidence
- Environment: CPython 3.10.22 (uv python-build-standalone), venv with pytest 9.2.0, dnspython 2.8.0, click 8.5.1, pyyaml 6.0.5, setuptools 84.2.1, pip 26.3.1.
- Full suite from the repo source under 3.10: **77883 passed, 153 skipped, 0 failed** (10m26s). The 5 extra skips vs 3.14 are the documented `sys.version_info < (3, 11)` int-to-str digit-limit guards (5 sites in `test_config.py`, `test_jwt.py`, `test_cli.py`).
- Full suite from the built sdist tree under 3.10: **77879 passed, 157 skipped, 0 failed** (10m20s). 4 extra skips vs the source run are expected in an sdist (no `.git`/root dev files). The run used `check_readme.py` copied into the extracted tree, as the prior full-suite-from-sdist probe documented; the sdist intentionally does not ship that dev script (no `MANIFEST.in` change, prior decision).
- `tests/test_packaging.py` under 3.10: **13/13 passed** — wheel/sdist build with the declared `setuptools.build_meta`, clean-install probes, console scripts, editable/extras, `py.typed`, offline installs. (The first run showed 3 failures only because the throwaway uv venv lacked `setuptools`/`pip`; after installing them in that venv, all green. Not a project defect.)
- Clean-wheel smoke on a separate 3.10 venv: built wheel installs and `ethscan version`, `cidr`, `hash`, `config --init`/`--validate`, and `jwt` all run correctly.
- Static floor guard: all 498 shipped Python files (`ethscan/`, `tests/`, root scripts) parse under `ast.parse(..., feature_version=(3, 10))` with 0 syntax errors; `tests/test_python_version_compat.py` enforces the floor and its API blacklist.
- No 3.10 runtime incompatibility was found; the `>=3.10` promise is now execution-verified, not just statically guarded.

## Change this session
- None to `ethscan/` or `tests/`. The floor was already correctly implemented; execution confirmed it, so no fix was fabricated. Only this handoff and `NEXT_TASK.md` were updated (uncommitted, per the controller-commits rule).

## Remaining / intentional (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) — intentionally out of scope.
- `ethscan/cli.py:4318` unreachable defensive guard — documented known limitation; do not game coverage or remove validation.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).
- sdist intentionally omits `check_readme.py` (dev script); a pristine-sdist full-suite probe adds it (prior decision, no `MANIFEST.in` change).

## Constraints
- Do not modify `.github/workflows/**`; do not commit manually (controller commits).
- Preserve architecture and safety controls; smallest reversible change; rerun the full gate after any change.
- Do not claim a version is verified without running it; do not count control-marker-only commits as project progress.
- If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety.

## Next task
- **None pending.** The repository is fully green on 3.14 and now execution-verified on 3.10. Optional forward work, only if explicitly requested: (a) run the full suite with branch coverage under 3.10 for gate parity on the floor; (b) incremental migration toward `disallow_untyped_defs` for `tests/` (~4108 errors / 81 files, batched by module, never global). Resume only if a concrete issue is reported.