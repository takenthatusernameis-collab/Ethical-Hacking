# Next Task

## Current State
Repository fully green:
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70357 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16527 stmts, 6274 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Independently re-verified the editable-install probe committed by the prior agent (HEAD `c5714e4`): from a fresh tree copy in `/tmp`, clean-venv `pip install -e .` in both default (meta-path finder) and compat (`.pth`) modes — script and `python -m ethscan` (`version`, `--help`, `cidr --cidr ...`) exit 0 from outside the repo, imports resolve to the source copy, `find_spec("dns")`/`find_spec("pytest")` are None, `py.typed` present at the resolved path, only click/ethscan/PyYAML installed. Reproduced the documented mypy nuance: default mode -> `import-not-found`/`Any`; compat mode -> `str`/`_TargetGroup` revealed correctly. README guidance accurate; no packaging change.
- Selected and implemented the next bounded task — a Python-floor compatibility guard. `requires-python = ">=3.10"` was unenforced and this env has only Python 3.14, so post-3.10 syntax/APIs could creep in invisibly. New `tests/test_python_version_compat.py` (+3 tests) derives the floor from pyproject, pins it at (3, 10), parses all 420 shipped files (ethscan/, tests/, root scripts) with `ast.parse(feature_version=(3, 10))`, and AST-scans `ethscan/` for curated post-floor stdlib APIs (version-gated rules). Pre-checks found no current violation. Mutation-verified both checks (a `type` statement and a `datetime.UTC` import each fail loudly; restored -> green).
- Probe artifacts in `/tmp` deleted. Repo diff is exactly the new test file (+ handoff files). Not committed (controller commits).

## Next task
- Extras-present install-path probe (the one documented install path not yet evidenced with extras present — every prior probe deliberately excluded them, so `version` reported `"dnspython": "not installed"`): in a clean venv from a copy of the tree, `pip install -r requirements.txt` plus `pip install -e .` (the README dev flow), and/or `pip install .[dns]`; verify `find_spec("dns")` resolves, `ethscan version` reports the installed dnspython version, imports resolve to the intended location, and an offline-capable DNS-path command (`resolve`/`dns` against `localhost`) exits gracefully (in-band result or in-band failure, no traceback) from outside the repo. Fix only on reproduction (smallest packaging change), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges (the `requirements.txt == runtime + dns extra` invariant is already guarded), and re-run the full gate. Do not re-probe the wheel/sdist/editable surfaces unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
