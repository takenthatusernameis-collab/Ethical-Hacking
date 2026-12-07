# Next task

## This session (Mon Dec 07 2026 — non-positive max_workers crash fix, scan/service path)

### What changed
- `ethscan/scanner.py`: `scan_ports`, `scan_udp_ports`, `scan_ports_with_service`
  each passed `max_workers` straight to `ThreadPoolExecutor`, which raises
  `ValueError: max_workers must be greater than 0` for any value `<= 0`. Added a
  branchless clamp `max_workers = max(1, max_workers)` before each executor so a
  non-positive value runs serially (one worker) instead of crashing. Valid input
  is byte-identical.
- `ethscan/service.py` (`run_service`): same unguarded `ThreadPoolExecutor`
  (service.py:246); same one-line clamp added.
- `tests/test_max_workers_nonpositive.py` (new, 12 tests): monkeypatches the
  per-item worker (`scan_port`/`scan_udp_port`/`grab_banner`) so the tests are
  offline and deterministic, then asserts `max_workers in {0, -1, -100}` returns
  correct results without raising for all four functions.
- No other source changes. Fully reversible. Controller commits (not committed here).

### What was actually verified (evidence, this session, first-hand)
- Pre-fix repro (all four): `scan_ports`/`scan_udp_ports`/
  `scan_ports_with_service`/`run_service` with `max_workers=0` (and `-5`) ->
  `ValueError: max_workers must be greater than 0`. After fix: all return
  (`list`/`dict`) cleanly.
- Mutation check: `git stash` the two source files -> all 12 new tests FAIL with
  the original `ValueError`; `git stash pop` -> 12 pass. Proves the tests catch
  the defect.
- Focused: `pytest tests/test_scanner.py tests/test_service.py
  tests/test_max_workers_nonpositive.py` -> 149 passed, 1 skipped.
- Fast gates: `python -m ruff check ethscan/ tests/ check_readme.py` -> All
  checks passed; `python -m mypy ethscan/ tests/` -> Success (370 source files);
  `python3 check_readme.py` -> 54 commands, 0 drift both directions.
- Coverage: `service.py` 100%; the new clamp lines in `scanner.py`
  (90/121/189) are NOT in the missing set (covered). The subset run shows 87%
  for scanner only because the full suite (not runnable here — network tests
  hang) exercises the remaining lines; no new gap introduced (clamp is a
  branchless statement already executed by existing scanner tests).
- `git status` -> only `ethscan/scanner.py`, `ethscan/service.py` modified +
  new `tests/test_max_workers_nonpositive.py` (untracked).

### Why this task (and not verification-only)
- The inherited handoff said "None pending; repo green; only act on a CONCRETE
  reproduced gap." This is a concrete, reproduced crash on the public library
  API, of the same hostile-input class the repo has been hardening, with an
  established convention: `ethscan.fuzz.run_fuzz` runs serially for
  `workers <= 1` and `ethscan.osdetect.run_osdetect` degrades (reports
  NO-RESPONSE) instead of raising on `max_workers=0`
  (tests/test_osdetect.py::test_run_osdetect_invalid_max_workers_reports_probes).
  The scan/service path was the unguarded outlier. Not in the exhausted list.

### Precise next task (for the next agent)
- **Apply the identical one-line clamp to the 7 remaining sibling functions**
  that still pass `max_workers` unguarded to `ThreadPoolExecutor` and crash on
  `<= 0` (all reproduced or code-evident; exact sites):
  - `ethscan/brute.py:223` `run_brute` (reproduced: ValueError)
  - `ethscan/stale.py:180` `run_stale` (reproduced: ValueError)
  - `ethscan/dnsbrute.py:590` `run_dnsbrute`
  - `ethscan/s3.py:432` `run_s3`
  - `ethscan/subdomains.py:169` `run_subdomains`
  - `ethscan/subtake.py:539` `run_subtake`
  - `ethscan/tls.py:374` `enumerate_tls` (the `tls.py:453` caller forwards
    `max_workers` into it, so fixing 374 covers both)
  - Fix: insert `max_workers = max(1, max_workers)` immediately before each
    `with ThreadPoolExecutor(max_workers=max_workers) as executor:`. Branchless,
    so coverage stays 100% (existing tests already execute those lines).
  - Add focused offline tests mirroring `tests/test_max_workers_nonpositive.py`
    (monkeypatch each module's per-item worker: `_attempt_ftp`/`_attempt_ssh`
    for brute, `resolve_domain_all` for stale, `_resolve_label` for dnsbrute,
    the HTTP probe for s3, the resolver worker for subdomains/subtake, the
    per-version/cipher probe for tls). For functions that do network I/O before
    the executor (dnsbrute/s3/subdomains/subtake/tls), monkeypatch that
    pre-executor network too, or assert only "does not raise ValueError".
  - Then rerun focused tests + fast gates (ruff/mypy/check_readme). Do NOT
    modify `.github/workflows/**`. Do NOT commit manually.
- Do NOT touch `ethscan/osdetect.py` (intentionally degrades, tested) or
  `ethscan/fuzz.py` (already serial for `workers <= 1`).
- Do NOT re-run verification as progress; do NOT re-explore cleared leads
  (broad formatter crash fuzz, mixed-key dicts, config hostile-YAML, smb CSV
  SMB2 omission, README black-box CLI audit, per-formatter top-level field
  sweep, run_resolve/run_dns/run_fuzz/run_web_checks record_types/wordlist).
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable
  guard remain intentionally out of scope.

(End of file - total 31 lines)