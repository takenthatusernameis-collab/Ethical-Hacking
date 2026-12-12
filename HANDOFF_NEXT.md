# Handoff

## This session (Sat Dec 12 2026)
Executed the pending next task (deep-nesting in the network JSON fetchers). The fetcher half was already committed by the prior agent (d19d251 cert/geo/cve `MAX_FETCH_DEPTH = 500` guards + oracles + tests; 1809b8f RecursionError in cert/geo parse sites) but had never passed a full gate: first full run showed 3 CLI tests failing (`NameError: MagicMock`, missing imports), cve.py lines 47/143 uncovered (cve deep tests used bare-list bodies rejected by the dict check before the depth guard; its "499-deep accepted" test nested brackets inside a string), and a mypy error in oracle_verify_geo.py:449. Repaired all three test/oracle defects (no fetcher source change). Then reproduced the remaining same-class gap in the cache-load path: a cache entry nested ~995 deep passes `fileio.load_json`'s 1000 guard, is served by cert/geo/cve/mac `_load_cache`, and crashes the JSON formatter (`RecursionError`; cert at 995, geo/mac/cve at 996–998). Fixed centrally: `ethscan/fileio.py:load_json` guard 1000 → `MAX_JSON_DEPTH = 500`, mirrored in `oracle_verify_fileio.py`.

## What changed
- `ethscan/fileio.py`: `MAX_JSON_DEPTH = 500`; `load_json` rejects text nesting deeper than 500 as `ValueError` ("nests too deeply"), with comment explaining the formatter-recursion margin. Covers all 4 cache loads + CLI JSON file inputs (services/banners/tls/ssl) + cve services file.
- `oracle_verify_fileio.py`: mirrored 500; added boundary hostile files (500 accepted, 501 and 995 rejected). `oracle_verify_geo.py`: `deep_lists` typed `list` (mypy fix from prior commit).
- Tests (+6 new, 3 repaired + 2 corrected): `tests/test_fileio_hostile_sweep.py` at-limit/past-limit/crash-window/brackets-in-string (4); `tests/test_cert.py` planted 995-deep cache end-to-end renders failure (1); `tests/test_mac.py` deep cache entry → empty cache (1); `tests/test_cve.py` deep + at-limit bodies dict-wrapped for real nesting; `tests/test_cli.py` `MagicMock` imports ×3 (geo/cert/cve deep-body tests, previously NameError) + dict-wrapped cve body.
- Handoff docs: `TASK.md` (session appended), `HANDOFF_NEXT.md`, `NEXT_TASK.md`. Nothing committed (controller commits).

## What was actually verified (evidence)
- Pre-fix repro: planted cache entries crash `format_*_report_json` (cert 995; geo/mac/cve 996–998, all ≤1000 text depth). Post-fix: cert renders in-band "Failed to fetch" error, mac loads empty cache, all formatters render.
- Mutation (`MAX_JSON_DEPTH` 500→1000, restored): 4 new tests fail (501/995 DID NOT RAISE, cert cache served deep entry, mac deep-cache assertion); restored → pass.
- Focused: fileio+cert+mac+geo+cve → 354 passed. Oracles: cert/geo/cve/fileio → ALL VERIFICATIONS PASSED (fileio 183 checks).
- Full gate: `python3 -m coverage run --branch --source=ethscan -m pytest -q` → 70258 passed, 147 skipped, 0 failed; TOTAL 100% (16515 stmts, 6294 branches). (First run this session: 70255 passed, 3 failed — the prior commit's broken CLI tests; repaired, rerun clean.)
- `mypy ethscan/ tests/` → Success (375 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_{fileio,cert,geo,cve}.py` → clean; `check_readme.py` → 54/54; `git diff --check` clean; working tree only the 8 intended files (+ docs).
- Extra probes (no change): `config --set` deep values 600/900/990/2000/20000 → exit 2, file intact all depths; deep YAML flow config 200/900/5000 via `config` inspect → exit 0 all depths.

## Blockers
- None.

## Approaches already tried / ruled out (cumulative)
- Strict-JSON sanitization at parse/load time: rejected (changes library data); formatter-boundary only.
- `passwords.format_audit_report_json` emits bare non-finite tokens under direct inf injection, but no CLI-reachable source exists (values computed from password strings) — left per Dec 11 osdetect no-source precedent; do not fix speculatively. Same for unsanitized osdetect JSON.
- When formatter/parser behavior intentionally changes, update its `oracle_verify_*.py` mirror in the same change or the differential test fails.
- Closed sweeps, do not repeat unchanged: formatter top-level/nested hostile (55,980 calls, 0 crashes), numeric format-spec/timestamp-overflow, strict-JSON via `json.load` sources and the YAML config source, mixed-key `sorted()`, per-key hostile batches, int-digit-limit `ValueError` at config/JWT parsers, JWT deep-nesting at the parser, cert/geo/cve fetcher deep-nesting, cache-load deep-nesting via `load_json` (this session), `config --set` deep nesting at 600–20000 (exit 2, file intact, this session).
- Text-scan (fileio-style) depth guard for JWT: rejected — post-parse structural depth is simpler and string-safe; a 1000 limit would still admit CLI-crashing ~990-deep tokens, hence 500. load_json's guard IS a text scan but string-aware (brackets in strings don't count, tested).
- Formatter-layer `RecursionError` catches: not added anywhere — parsers/fetchers/loaders now guarantee renderable structures from untrusted text. Hand-built deep dicts passed directly to any module's JSON formatter (shared `_sanitize_nonfinite`) remain the ruled-out direct-injection class; fix reachable sources at their parsers/fetchers/loaders instead.
- Per-module cache-entry depth filtering: rejected in favour of the central `load_json` guard (one change; also covers CLI JSON file inputs and the `_save_cache` path, whose sources are now bounded ≤500 at every entry point).
- Other `json.loads` huge-int sites ruled out with evidence: `fileio.load_json` (ValueError → CLI usage error exit 2), cert/geo/cve fetchers (already catch `ValueError`), nmap `_parse_port` (already catches `ValueError`).
- `netbios._derive_assessment` unguarded `flags.get` — private, parser-fed only; left unchanged.
- snmp bare-major relaxation: ruled out (explicit dotted-only contract). Bare-major assessor revert: ruled out (intentional, pinned).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard: intentionally out of scope.
- Lesson from the prior fetcher commit: it landed with broken CLI tests (missing import), a coverage hole (wrong body shape), and a mypy error in an oracle — always run the FULL gate (coverage + mypy + ruff) in the same session before finishing.
- Do not modify `.github/workflows/**`; do not commit manually; do not fabricate work or repeat verification-only sessions as progress.

## Next task
No demonstrated crash remains in the deep-nesting class (closed at every `json.loads` site: jwt 500, cert/geo/cve fetchers 500, `load_json` cache/file inputs 500, `config --set` exit 2 at 600–20000 probed this session). Next agent: run the FULL gate first to confirm the baseline, then probe the last untrusted-text parsers for the same recursion class with evidence-first reproduction: (1) deeply nested YAML config under a *known* key (e.g. a flow-nested `commands.scan` value at depth 900/5000 through `ethscan config` inspect and through a command that consumes defaults — note this session's probe used an unknown `defaults.x` key and exited 0 at 200/900/5000, so use a consumed key); (2) deeply nested Nmap XML via `nmap --input-file` (~2000-deep elements). If neither reproduces a crash, record both ruled out with exact commands/outputs and stop — do not manufacture a fix. If one reproduces, apply the smallest parser-boundary guard for that module only, mirror its `oracle_verify_*.py` in the same change, add unit (+CLI if reachable) tests, and rerun focused then the FULL gate. One module per change. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain out of scope.
