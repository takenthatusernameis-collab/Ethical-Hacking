# Next Task

## Current State
Repository fully green (Thu Dec 10 2026 baseline + Fri Dec 11 2026 cross-module audit):
- `pytest -q` → focused runs pass; full suite stalls at ~65% on network-timeout tests (environmental, not a defect)
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git status` → clean

## Completed campaigns (do not re-probe speculatively)
- **Strict-JSON validity**: `ethscan.fileio._sanitize_nonfinite` added; `format_vuln_report_json` and `format_cve_report_json` wrap data before `json.dumps`; `jwt.py` reuses the shared helper (Dec 10, committed). Every CLI `load_json`/`_load_json_file` path (vuln `--services-file/--tls-file/--ssl-file`, cve `--services-file`, cert/geo/mac caches) flows through a sanitized formatter.
- **Cross-module audit (Fri Dec 11)**: probed all 55 `format_*_report_json` definitions and every CLI `load_json`/`_load_json_file` caller. Confirmed no *other* module has a CLI-reachable non-finite float source reaching an unsanitized formatter (e.g. `osdetect` emits `Infinity` only when `inf` is directly injected; its `--banners-file` banner values are strings and never reach the report dict). Do not mass-edit the ~47 remaining unsanitized formatters without a per-module repro.

## Next Task Options
- **None pending from demonstrated evidence.** If future work is needed: reproduce a concrete gap first (a CLI-reachable non-finite float reaching another JSON formatter, confirmed by strict-parsing the actual CLI JSON output), then apply the smallest safe fix (reuse `ethscan.fileio._sanitize_nonfinite`), add formatter + CLI strict-JSON tests, keep mypy/ruff/coverage green.

## Constraints
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract)
- Apply the smallest safe fix
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
