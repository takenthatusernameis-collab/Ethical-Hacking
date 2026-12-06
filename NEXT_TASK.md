# Next task

## This session (Sun Dec 06 2026 — no code change; no demonstrable gap)

### What changed
- No source/test changes (a change would be fabrication; fast gates green first-hand). Only these handoff notes were updated.

### Verified first-hand (evidence, this session)
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files
- `python3 check_readme.py` → 54 CLI commands, 0 drift both directions, exit 0
- `python -m pytest -q` (focused) → 539 passed in 2.01s (tls, netbios, ping, mysql, mongodb, s3, trace property/helper tests)
- Full suite (62572 passed, 100% coverage) documented by prior handoff; NOT re-run this session.

### Leads cleared (do not repeat)
- Modules lacking `oracle_verify_*` (`ping`/`mongodb`/`mysql`/`s3`/`trace`/`tls`/`resolve`/`subdomains`/`dns`): all offline-verifiable pure helpers already covered by property tests; `tls` helpers correct; `probe_version` raw-alias echo is pinned intentional (`test_tls.py:111-112`).

### Precise next task
- **None pending.** Repo green, no demonstrated gap. Do NOT re-run verification as progress; do NOT re-explore `tls`, `netbios`, or the no-oracle module list.
- Only act on a CONCRETE, reproduced gap (focused failing check, fresh-install failure, or behavioral evidence vs README/docstring) with a minimal deterministic repro; then smallest safe fix, rerun focused check then fast gates (ruff/mypy/check_readme) and full gate (pytest/coverage). Preserve safety. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate work or make control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.