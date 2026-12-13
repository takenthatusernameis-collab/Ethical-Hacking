# Next Task

## Current State
Repository fully green and independently re-verified first-hand this session (Sun Dec 13 2026):
- `python -m coverage run --branch --source=ethscan -m pytest -q` → 70263 passed, 147 skipped, 0 failed; coverage TOTAL 100% (16539 stmts, 6308 branches, 0 missing)
- `python -m mypy ethscan/ tests/` → Success: no issues in 375 source files
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `python3 check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Reproduced a crash the deep-nesting probes could not reach: a **cyclic** YAML config (`defaults: &a` with `timeout: *a`) parses fine, then `config --format json` recursed in `ethscan/fileio.py:_sanitize_nonfinite` until `RecursionError` (exit 1, traceback). YAML anchors/aliases are the only text source that can build a cyclic structure (`ethscan/config.py` is the sole `yaml.safe_load` site).
- Fixed at the parse boundary (the `load_json` depth-guard precedent): new iterative `_has_circular_reference` in `ethscan/config.py` (ancestor-id tracking, so shared/DAG aliases are not false positives) checked in `load_config` over the retained `defaults`/`commands`; a cyclic config now returns the existing in-band `parse_error` (`config contains a circular reference`) and `--set` refuses to overwrite it (exit 2, file intact — same as any unparsable config).
- Tests (+5): cyclic defaults, cyclic list under `commands.scan`, shared-alias DAG still loads, direct helper cases (`tests/test_config.py`); CLI JSON `parse_error` with no traceback (`tests/test_cli.py`). Mutation check (guard disabled → 3 new tests fail with `RecursionError`) done and restored.
- No oracle mirror needed: `oracle_verify_config.py` explicitly excludes `load_config` (file I/O/PyYAML) and still passes (7355 checks); formatters unchanged.

## Next task
None pending. The cyclic-structure shape is closed at the YAML config boundary; the deep-nesting and cyclic classes are both exhausted at every untrusted-text parser. Hand-built cyclic/deep dicts passed directly to formatters remain the ruled-out direct-injection class — do not harden `fileio._sanitize_nonfinite` for them. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror its `oracle_verify_*.py` in the same change, add unit (+CLI if reachable) tests, rerun focused then the full gate. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`; do not commit manually.
