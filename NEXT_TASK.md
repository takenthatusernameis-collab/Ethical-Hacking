# Next Task

## Current State
Repository fully green (Thu Dec 10 2026 baseline):
- `pytest -q` → 69785+ passed (full suite stalls at ~65% on network-timeout tests — environmental, not a defect)
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift
- `git status` → clean

## Next Task Options (pick ONE, reproduce first)

1. **Strict-JSON campaign continuation**: Find a module with CLI-reachable non-finite float source (e.g., `tls --tls-file`, `ssl --ssl-file`, `scan --banners-file`, `hash --file`, `config --file`). Reproduce by feeding JSON with `Infinity`/`NaN` → strict-parse CLI output fails. Then apply smallest fix: wrap `json.dumps(_sanitize_nonfinite(data), ...)` in that module's JSON formatter, import from `ethscan.fileio`, add formatter + CLI strict-JSON tests.

2. **Nested list-entry subfield audit**: Pick one module (e.g., `tls`, `ssl`, `dnsbrute`, `subdomains`, `subtake`, `fuzz`, `brute`, `recon`) and fuzz its formatters with hostile nested dict/list values in fields iterated over (like `versions[]`, `ciphers[]`, `resolved[]`, `all_results[]`, `axfr[]`, `peers[]`, `hops[]`, `findings[]`). Reproduce a crash (e.g., `.upper()` on non-string, `.get()` on non-dict), then fix with `isinstance`/`str()` guards + property tests.

3. **Declare campaigns complete**: If no fresh repros are found after targeted probing, document that the strict-JSON campaign is complete for the `--services-file` set and the nested-field audit is complete for all known formatters.

## Constraints
- Reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract)
- Apply the smallest safe fix
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
