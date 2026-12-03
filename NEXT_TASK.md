# Next task

## This session (Thu Dec 03 2026, verification-only — repo fully green at HEAD `81a55d2`)

### What changed
- No source or test changes. Verified existing state only.
- Confirmed 100% branch coverage (16315 stmts, 6186 branches, 0 missing).
- All quality gates pass:
  - `python -m pytest tests/test_dnsbrute_format_records_table_property.py tests/test_vuln_finding_property.py tests/test_nmap_parse_host_property.py -q` → 50 passed.
  - `python -m pytest tests/test_dnsbrute*.py tests/test_vuln*.py tests/test_nmap*.py -q` → 869 passed.
  - `python -m mypy ethscan/ tests/` → Success: no issues in 363 source files.
  - `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
  - `python3 check_readme.py` → 54 commands, 0 drift both directions; exit 0.
- `git status` → clean working tree. HEAD `81a55d2` (three commits ahead of prior handoff base `15d4c47`).

### What was verified first-hand (evidence)
- Coverage report: TOTAL 100% (16315 stmts, 6186 branches, 0 missing).
- All new property tests (dnsbrute._format_records_table, vuln._finding, nmap._parse_host) pass.
- No regressions in related test modules.

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Do not add duplicate property/oracle files for already-covered helpers.

### Precise next task
None pending. Repo fully green with 100% coverage (first-hand re-verified this session; HEAD `81a55d2`). Do NOT fabricate work or repeat a verification-only session as progress. If future work is needed, FIRST re-run the full gate (`python -m coverage run --branch --source=ethscan -m pytest -q`, then mypy/ruff/check_readme) and do not trust a stale "green" claim. To find a real gap, run an AST audit of every `ethscan/*.py` top-level `def`, count `\b<name>\b` references across `tests/*.py` + `oracle_verify_*.py`, match property coverage by module PREFIX (`test_<mod>..._property.py`). Pick a pure helper with a real contract, only indirect coverage, and no property file for it; reproduce a concrete gap, apply the smallest safe fix (often a new property test, no source change), rerun focused then the full gate. Remaining zero-ref pure helpers (re-verify each with a direct `grep` first): `fileio.csv_writer` (trivial one-line factory — low value). Avoid `ssh._ssh_connect` (network/subprocess, impure). Modules with NO `*_property.py` (excluding out-of-scope cli/main): `fileio`/`geo`/`headers`/`memcached`/`recon`/`resolve`/`service`/`ssl`/`stale`/`subdomains`/`tls`/`version`.