# Handoff

## This session (Sun Dec 13 2026)
Executed the queued editable-install probe, then the next bounded task it left open: closing the last packaging surface was already committed by the prior agent (HEAD `c5714e4`: README compat-mode note + test_packaging docstring), so I independently re-verified it from a fresh copy, then selected and implemented a Python-floor compatibility guard (the one contract in pyproject with no enforcement and no interpreter here to check against).

## What changed
- New `tests/test_python_version_compat.py` (+3 tests): derives the floor from `requires-python` (`>=3.10`) via tomllib/tomli, asserts the floor is exactly `(3, 10)`, parses every shipped file (`ethscan/` 60 + `tests/` 316 + root 44) with `ast.parse(feature_version=floor)`, and AST-scans `ethscan/` for curated post-floor stdlib APIs (from-imports like `datetime.UTC`/`enum.StrEnum`/`typing.Self`; module `tomllib`; distinctive attributes `full_match`/`from_uri`/`StrEnum`; precise receivers `itertools.batched`, `copy.replace`, `os.process_cpu_count`). Rules are version-gated against the floor, so raising the floor narrows them automatically.
- No `ethscan/`, pyproject, README, or MANIFEST.in change. Working tree diff is exactly the one new test file (+ the handoff files). Not committed (controller commits).

## Editable probe re-verification (evidence)
- Fresh copy of the tree in `/tmp/ethscan-editprobe2/src`, clean venv, `pip install -e .` (default mode): pip list = click 8.5.1, ethscan 0.1.0 (editable), PyYAML 6.0.4 only. From outside the repo: `ethscan version`/`--help`, `python -m ethscan version`, `ethscan cidr --cidr 192.168.1.0/24` all exit 0; `ethscan.__file__` resolves into the source copy via the meta-path finder (`__editable__...finder.py` + `.pth`); `find_spec("dns")`/`find_spec("pytest")` are None; `py.typed` present at the resolved package path. Repo tree untouched (install ran from the copy; `git status` clean).
- Compat mode (`--config-settings editable_mode=compat`): `.pth` contains the source path; imports resolve identically; `ethscan version` exit 0.
- mypy nuance reproduced with system mypy 2.4.1 (`--python-executable <venv python>`, `reveal_type` probe outside the repo): default mode -> `import-not-found`, `__version__` revealed as `Any`; compat mode -> `str` and `ethscan.cli._TargetGroup`. The README's compat-mode guidance (committed in `c5714e4`) is accurate; no packaging change belongs here (`editable_mode` is an installer-side setting, not pinnable in pyproject).

## Python-floor guard (evidence)
- Pre-checks found no current violation: all 420 shipped files parse at grammar (3,10); grep/AST scan found no post-3.10 APIs in `ethscan/`; no `sys.version_info` branching in `ethscan/`. Only Python 3.14 exists in this env (`/usr/bin/python3.14` is the sole interpreter), so a real 3.10 run is impossible here — hence the deterministic guard, same pattern as the packaging/coverage gates.
- Mutation 1 (grammar): appended `type _FloorProbe = int` to `ethscan/version.py` -> `test_all_shipped_files_parse_at_the_python_floor` fails ("Type statement is only supported in Python 3.12 and greater"); restored.
- Mutation 2 (API): appended `from datetime import UTC` -> `test_ethscan_uses_no_stdlib_apis_added_after_the_floor` fails with file:line; restored. `git status` after restore: only the new test file.
- Focused: `pytest tests/test_python_version_compat.py -q` -> 3 passed; ruff clean; mypy clean on the new file.

## What was actually verified (evidence)
- Full gate green:
  - `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70357 passed, 147 skipped, 0 failed (baseline 70354; +3)
  - `python3 -m coverage report` -> TOTAL 100% (16527 stmts, 6274 branches, 0 missing; unchanged — test-only change)
  - `python3 -m mypy ethscan/ tests/` -> Success: no issues found in 377 source files
  - `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
  - `python3 check_readme.py` -> 54 commands, 0 drift both directions
  - `git diff --check` clean
- Probe artifacts (`/tmp/ethscan-editprobe2`, plus the prior agent's leftover `ethscan-editprobe`/`ethscan-packprobe`) deleted.

## Blockers
- None.

## Approaches already tried / ruled out
- Wheel, sdist (incl. install-from-sdist), and editable (default + compat) probes: all evidenced, no defect — do not re-probe unchanged.
- Running the suite under a real Python 3.10 interpreter: impossible here (only 3.14 installed); the `feature_version` grammar parse + curated AST API scan is the deterministic offline equivalent.
- Bare-name API scanning (`ExceptionGroup` as a bare `Name`): rejected — false-positives on locally defined names; the guard uses from-imports, module imports, distinctive attributes, and precise receiver spellings only.
- API-scanning `tests/` too: rejected — tests legitimately import post-floor names behind fallbacks (`tomllib`/`tomli` in `test_packaging.py`); tests get the grammar check only.
- All prior closed angles stand (YAML alias-expansion fix, formatter hostile sweeps, deep nesting, CLI numeric bounds, broken pipe, Nmap XML entities, README/coverage guards, empty-target except intentional `oracle`/`postgresql`, `ethscan/cli.py` unreachable guard out of scope).

## Next task
- Extras-present install-path probe (the one documented install path not yet evidenced with extras present — every prior probe deliberately excluded them, so `version` reported `"dnspython": "not installed"`): in a clean venv from a copy of the tree, `pip install -r requirements.txt` plus `pip install -e .` (the README dev flow), and/or `pip install .[dns]`; verify `find_spec("dns")` resolves, `ethscan version` reports the installed dnspython version, imports resolve to the intended location, and an offline-capable DNS-path command (`resolve`/`dns` against `localhost`) exits gracefully (in-band result or in-band failure, no traceback) from outside the repo. Fix only on reproduction (smallest packaging change), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges (the `requirements.txt == runtime + dns extra` invariant is already guarded), and re-run the full gate. Do not re-probe the wheel/sdist/editable surfaces unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
