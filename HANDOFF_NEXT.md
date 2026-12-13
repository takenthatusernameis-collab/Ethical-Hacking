# Handoff

## This session (Sun Dec 13 2026)
Executed the queued extras-present install-path probe — the one documented install path not yet evidenced with extras present (every prior probe deliberately excluded them, so `version` reported `"dnspython": "not installed"`). Both documented flows pass with no defect; the only repo change is durable docstring evidence in `tests/test_packaging.py` (+17 lines, no new test).

## What changed
- `tests/test_packaging.py` module docstring: new extras-present probe paragraph (mirroring the editable-probe paragraph above it). No `ethscan/`, pyproject, README, MANIFEST.in, or requirements.txt change. Working tree diff is exactly that docstring (+ the handoff files). Not committed (controller commits).

## Extras-present probe (evidence)
Fresh copy of the tree in `/tmp/ethscan-extrasprobe/src` (tar copy excluding `.git`/caches; repo untouched, `git status` clean throughout), all runs from `/tmp/ethscan-extrasprobe/outside`:
- venv1 — README dev flow: `pip install -r requirements.txt` then `pip install -e .` -> pip list = click 8.5.1, dnspython 2.9.2, ethscan 0.1.0 (editable, copy path), PyYAML 6.0.4, pip. `find_spec("dns")` resolves in-venv; `find_spec("pytest")` is None; `ethscan.__file__` = copy's `ethscan/__init__.py` with `py.typed` present; `dns.__version__` == `importlib.metadata.version("dnspython")` == `2.9.2`.
- venv2 — `pip install .[dns]` (non-editable): same 4 packages; `ethscan.__file__` under venv site-packages, `py.typed` present there; pytest absent.
- Both venvs: `ethscan version` and `python -m ethscan version` exit 0 and report `"dnspython": "2.9.2"` (not `"not installed"`).
- Both venvs, no traceback anywhere: `resolve --target localhost --timeout 2` -> A 127.0.0.1 / AAAA ::1, `"dnspython_available": true`; `resolve --target 127.0.0.1 --timeout 2` -> PTR `["localhost."]` (the dnspython-backed path in `ethscan/resolve.py`, taken when dnspython is available); `dns --target localhost --types MX,NS --timeout 2` -> in-band empty lists; `dns ... --types MX --server 192.0.2.1` (unreachable resolver) -> in-band empty result, exit 0. Note the honest split: A/AAAA go through stdlib sockets (`resolve_a_records`/`resolve_aaaa_records`), while PTR/CNAME/custom-type queries exercise dnspython.
- Probe artifacts (`/tmp/ethscan-extrasprobe`, both venvs + tree copy) deleted after evidence capture.

## What was actually verified (evidence)
- Full gate green, unchanged counts (docstring-only change):
  - `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70357 passed, 147 skipped, 0 failed
  - `python3 -m coverage report` -> TOTAL 100% (16527 stmts, 6274 branches, 0 missing)
  - `python3 -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
  - `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
  - `python3 check_readme.py` -> 54 commands, 0 drift both directions
  - `git diff --check` clean; focused `pytest tests/test_packaging.py tests/test_python_version_compat.py -q` -> 13 passed

## Blockers
- None.

## Approaches already tried / ruled out
- Wheel, sdist (incl. install-from-sdist runtime smoke), editable (default + compat), and now extras-present (requirements+editable and `.[dns]`) probes: all evidenced, no defect — do not re-probe unchanged.
- A new deterministic test for extras-present installs: rejected — the offline metadata invariants are already guarded (`requirements.txt == runtime + dns extra`, runtime == click+pyyaml only, `dns` extra provides dnspython); the probe's value is live-install evidence, recorded in the docstring.
- Real Python 3.10 run: impossible here (only 3.14); the floor guard from the prior session stands.
- All prior closed angles stand (YAML alias fix, formatter hostile sweeps, deep nesting, CLI numeric bounds, broken pipe, Nmap XML entities, README/coverage guards, empty-target except intentional `oracle`/`postgresql`, `ethscan/cli.py` unreachable guard out of scope). Ancillary check this session: `ruff check oracle_verify_*.py check_readme.py` is clean on all 43 oracle scripts (the gate lints only `oracle_verify_oracle.py` by convention; no defect, no change).
- Post-fix sdist verification so far is a 12-test spot check only (from the sdist-fix session) — a full-suite run from the extracted sdist has NOT been evidenced.

## Next task
- Full test suite from the extracted sdist (distinct from the runtime install-from-sdist smoke already evidenced, and from the prior 12-test spot check — the sdist's shipped test tree has never run standalone at scale, and the one defect class already found there was test-tree completeness): build the sdist from a `/tmp` copy via the declared `setuptools.build_meta` backend (`python -m build` is absent here; use a throwaway venv with `build`, building outside the repo tree), extract to a fresh `/tmp` dir, and in a clean venv (pytest/coverage + click/PyYAML/dnspython installed; ethscan resolving to the extracted tree via its `pythonpath=["."]` or an editable install of the extracted copy) run the FULL suite from the extracted tree. Classify any failure that is a shipped-file gap (missing fixture/file, oracle discovery, FileNotFoundError) vs. an environment artifact (no `.git` — version git-info is graceful by design; `check_readme.py` deliberately not shipped and not read by tests). Fix only on reproduction (smallest `MANIFEST.in` change), extend `tests/test_packaging.py` only if a deterministic offline invariant emerges (pattern: `test_manifest_in_ships_the_root_files_the_tests_read`), and re-run the in-repo full gate. Do not re-run the runtime install-from-sdist smoke or re-probe wheel/editable/extras unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
