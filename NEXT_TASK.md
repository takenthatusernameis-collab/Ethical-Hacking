# Next Task

## Current State
Repository fully green and independently re-verified (Sat Dec 12 2026):
- `pytest -q` (under branch coverage) → 70258 passed, 147 skipped, 0 failed; coverage TOTAL 100% (16515 stmts, 6294 branches)
- `mypy ethscan/ tests/` → Success: no issues in 375 source files
- `ruff check ethscan/ tests/ check_readme.py oracle_verify_{fileio,cert,geo,cve}.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- Working tree: only this session's 8 intended files (+ handoff docs); no TODO/FIXME/XXX/HACK in `ethscan/`; every real module has a matching test file.

## Completed this session
- Executed the assigned fetcher deep-nesting task: the cert/geo/cve `MAX_FETCH_DEPTH = 500` fix was already committed by the prior agent (d19d251 + 1809b8f) but had never passed a full gate — repaired its 3 broken CLI tests (missing `MagicMock` imports), its cve coverage hole (deep tests used bare-list/string bodies that never reach the depth guard; now dict-wrapped real nesting), and a mypy error in `oracle_verify_geo.py`. No fetcher source change.
- Reproduced and fixed the same class in the cache-load path: a planted cache entry nested ~995 deep passed `load_json`'s old 1000 guard and crashed cert/geo/cve/mac JSON formatters with `RecursionError`. `ethscan/fileio.py:load_json` now rejects text nesting deeper than `MAX_JSON_DEPTH = 500` (matching jwt/fetchers), mirrored in `oracle_verify_fileio.py`. +6 regression tests (fileio boundary ×4, cert cache end-to-end, mac deep cache); mutation check (500→1000) confirms non-vacuous. Valid-input behavior unchanged.
- Ruled out with evidence (no change): `config --set` deep values at 600/900/990/2000/20000 → exit 2, file intact; deep YAML flow config (unknown key) at 200/900/5000 → exit 0.

## Next task
Deep-nesting is closed at every `json.loads` site (jwt segment, cert/geo/cve fetchers, `load_json` cache + CLI JSON file inputs, `config --set`). Next agent: run the FULL gate first to confirm this baseline, then probe the last untrusted-text parsers for the same recursion class — reproduce first, fix only on evidence: (1) deeply nested YAML config under a *known/consumed* key (flow-nesting 900/5000; this session's unknown-key probe exited 0, so use e.g. a `commands.scan` value consumed by a real command, and the `config` inspect formatter path); (2) deeply nested Nmap XML (~2000-deep elements) via `nmap --input-file`. If neither crashes, record ruled out with exact commands/outputs and stop rather than manufacturing a fix. If one reproduces: smallest parser-boundary guard for that module only, mirror its `oracle_verify_*.py` in the same change, add unit (+CLI if reachable) tests, rerun focused then the FULL gate (coverage + mypy + ruff) before finishing — the prior fetcher commit landed broken tests/coverage/mypy precisely because the full gate was skipped. One module per change. Direct hand-built deep dicts to formatters remain ruled out (no untrusted-text source); `passwords` non-finite under direct injection remains ruled out (no CLI-reachable source). `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
