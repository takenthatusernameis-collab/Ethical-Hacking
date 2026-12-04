# Next task

## This session (Fri Dec 04 2026 — recon CSV scalar DNS record data-loss fix)

### What changed
- `ethscan/recon.py` (`format_recon_report_csv`): scalar (non-list) DNS record values
  are now emitted as a single CSV row instead of being dropped, matching the recon
  Markdown formatter and `ethscan.dns.format_dns_report_csv`. `None` still dropped.
- `tests/test_recon.py`: +2 tests (scalar rendered; `None` dropped).

### Verified first-hand
- Repro before/after as documented in HANDOFF_NEXT.md.
- `python -m pytest -q` → 62561 passed, 147 skipped, 0 failed (baseline 62559; +2).
- `python -m mypy ethscan/ tests/` → Success (364 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54/54, 0 drift, exit 0.
- `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).

### Precise next task
- **None pending.** Repository fully green with 100% coverage. Do not fabricate work or repeat verification-only sessions. If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented-contract evidence), apply the smallest safe fix, rerun focused then the full gate. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`.

(End of file)