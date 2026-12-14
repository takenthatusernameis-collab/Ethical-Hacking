# Next Task

## Current State
Applied hostile-type `max_workers` coercion (`int()` with the function's own default as fallback, then the existing `[1, 512]` clamp) to the 10 remaining `ThreadPoolExecutor` sites that crashed on None/str/list: `ethscan/scanner.py` (x3, fallback 100), `ethscan/service.py` (50), `ethscan/stale.py` (50), `ethscan/s3.py` (20), `ethscan/dnsbrute.py` (50), `ethscan/subdomains.py` (50), `ethscan/subtake.py` (50), `ethscan/tls.py` (10). HEAD (`cd16570`) had already done fuzz/dns the same way. Working tree has changes uncommitted (controller commits): those 8 source files plus new `tests/test_max_workers_hostile_siblings.py` (no `.github/workflows/**` touched).
Full gate verified as current-session evidence:
- `coverage run --branch --source=ethscan -m pytest -q` -> 70624 passed, 147 skipped, 0 failed (HEAD baseline 70463; +161 tests)
- TOTAL 100% coverage (16589 stmts, 6276 branches, 0 missing); `.coverage` deleted
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 380 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions
- `git diff --check` clean; oracles for touched modules pass (scanner, service, tls, stale, dnsbrute)

## Completed this session
- Verified HEAD already contained the prior handoff's fuzz/dns hostile-workers fix (166 passed in the max-workers/property/osdetect suites) but had not updated the handoff; extended the pattern instead of repeating it.
- Reproduced pre-fix with mocked per-item workers (no network): all 10 sibling sites crashed `TypeError` on None/"abc"/list `max_workers`; post-fix probe: all OK. `run_osdetect` (degrades to stub probes) and `run_urlcheck` (reports raw value, executor safe via `run_fuzz`) confirmed non-crashing and deliberately left alone.
- Tests: recorder-based parametrized hostile + oracle-clamp + seeded tests for all 10 entry points in `tests/test_max_workers_hostile_siblings.py`. Mutation (tls fallback -> 999) -> clamp test failed; restored by re-editing (never `git checkout` on uncommitted files; clear `ethscan/__pycache__` after same-second restores) -> 161 passed.

## Next task
- Reported-vs-effective `workers` consistency (reproduce first): `run_urlcheck` stores the raw `workers` (10**6, None, "abc", 0, -5 all reported verbatim) while `run_fuzz` coerces/clamps to `[1, 512]`; `run_s3`'s empty-candidates early return likewise reports raw `max_workers` before the clamp site. Probe both offline, then normalize at the reporting boundary (fallback = each function's own default: urlcheck 10, s3 `DEFAULT_MAX_WORKERS`), CLI unchanged, with tests pinning the reported value for passthrough/clamp/hostile cases; for s3 ensure the empty-candidates branch is covered. Separate optional follow-on only if trivial and evidenced: `run_osdetect` hostile-type degradation to stub probes vs siblings' fallback-and-probe (preserve its executor-failure stub branch) — decide explicitly, do not batch silently.
- Then re-run focused checks, touched oracles, and the full gate (`coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py`, `python3 check_readme.py`, `git diff --check`; baseline to hold or grow: 70624 passed / 147 skipped, TOTAL 100% 16589/6276, mypy 380 files, 54 README commands). Delete transient `.coverage` afterwards. Do not repeat unchanged the probes ruled out in HANDOFF_NEXT.md. Do not modify `.github/workflows/**`, do not commit manually (controller commits), and leave `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard out of scope unless a task explicitly asks. Do not speculate or weaken safety controls.
