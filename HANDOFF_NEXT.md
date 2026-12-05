# Handoff

## Prior session (Sat Dec 05 2026 — oracle-verify version pure helpers)

### What changed
- Added `oracle_verify_version.py` (standalone regression script for `ethscan.version` pure helpers):
  - `_as_dict` — hostile dict/non-dict coercion
  - `format_version_report_json` — JSON report serialization (`json.dumps(..., default=str)`)
  - `format_version_report_markdown` — Markdown report (Dependencies/Configuration/optional Git sections)
  - `format_version_report_csv` — CSV report (sanitizing cells for CWE-1236 formula injection via an independent `oracle_sanitize_csv_cell`)
- The oracle re-implements the same specification using only stdlib (`json`, `csv`, `io`, `random`), including an independent `sanitize_csv_cell`, then compares outputs exactly over a hostile matrix. Exception *parity* is checked by comparing error strings (identical `TypeError` from `json.dumps` on a tuple key is a match, not a mismatch). No source or test changes.
- Scope note: only the pure helpers are verified. `_get_git_info` / `_collect_version_data` / `get_version_data` do subprocess / importlib / platform I/O and are intentionally out of scope for an offline oracle.

### What was actually verified (evidence, this session)
- `python oracle_verify_version.py` → **0 mismatches** over hostile matrix (**10,308 checks**: `_as_dict` dict/non-dict values + 3 formatters × hostile report dicts including non-dict top-level data, per-field hostile scalars, hostile `dependencies`/`git` shapes (non-dict, non-string keys, tuple key, formula-injection cells), combined dependencies×git, minimal/partial dicts, and 3000 randomized reports). Non-vacuous: all code paths exercised.
- Non-vacuous proof (mutation, fully reverted via `git checkout -- ethscan/version.py`):
  - JSON `indent=2`→`4` ⇒ **3240 mismatches**, oracle exit 1.
  - Markdown Git section disabled (`if False and git_info`) ⇒ **1383 mismatches**, oracle exit 1.
  - Source restored clean (`git status --porcelain ethscan/version.py` empty); oracle green again (10308 checks).
- `python -m pytest tests/test_version.py -q` → 24 passed.
- `python -m mypy oracle_verify_version.py` → Success: no issues.
- `python -m ruff check oracle_verify_version.py` → All checks passed.
- Full gate: `python -m pytest -q` → **62572 passed, 147 skipped, 0 failed** (unchanged from baseline; the new file is a root-level oracle not collected by pytest).
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → **TOTAL 100% (16318 stmts, 6190 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide, includes the new oracle).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except new `oracle_verify_version.py`.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules with no oracle script but requiring network I/O (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`) are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- (See prior HANDOFF_NEXT entries — formatter crash hunts, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track all exhausted.)
- `stale` formatter hostile sweep: complete, 0 mismatches; no further hardening needed on this module.
- `version` formatter hostile sweep: complete, 0 mismatches (10,308 checks); no further hardening needed on this module.

### This session (Sat Dec 05 2026 — oracle-verify recon pure helpers)
- Completed `oracle_verify_recon.py`: independent stdlib oracle for `ethscan.recon` pure helpers (`_normalize_domain`, `_markdown_escape`, `_as_dict`, `_as_list`, `format_recon_report_json`, `format_recon_report_markdown`, `format_recon_report_csv`) over a hostile matrix.
- Fixed unused `collections.abc.Callable` import (ruff F401) in `oracle_verify_recon.py:30`.
- Non-vacuous proof (mutation, reverted via `git checkout -- ethscan/recon.py`):
  - JSON `indent=2`→`4` ⇒ **3003 mismatches**, oracle exit 1; source restored clean; oracle green again.
- Full gate: `pytest -q` → **62572 passed, 147 skipped, 0 failed** (unchanged from baseline); coverage **TOTAL 100% (16318 stmts, 6190 branches, 0 missing)**; `mypy ethscan/ tests/` → Success (364 source files); `ruff check .` → All checks passed; `python3 check_readme.py` → 54 commands, 0 drift; `git status` clean (only `oracle_verify_recon.py` present, including the import fix).

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules with no oracle script but requiring network I/O (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`) are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- (See prior HANDOFF_NEXT entries — formatter crash hunts, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track all exhausted.)
- `stale` formatter hostile sweep: complete, 0 mismatches; no further hardening needed on this module.
- `version` formatter hostile sweep: complete, 0 mismatches (10,308 checks); no further hardening needed on this module.
- `recon` formatter hostile sweep: complete, 0 mismatches (oracle_verify_recon.py); no further hardening needed on this module.

### Precise next task
- **One precise next task:** write `oracle_verify_fileio.py` — an independent stdlib oracle for `ethscan.fileio` pure helpers over a hostile matrix, mirroring `oracle_verify_version.py`:
  - `sanitize_csv_cell` (CWE-1236 formula-injection sanitizer — security-relevant), and optionally `read_text`/`read_lines`/`load_json`/`is_utf8` (use tmp files for the file-reading ones).
  - Evidence it is a valid, unclaimed target: `ethscan/fileio.py` has these pure defs; there is **no** `oracle_verify_fileio.py`; `fileio` is not in the excluded network-I/O list.
  - Then rerun the focused check (`python oracle_verify_fileio.py`) plus the full gate (pytest / coverage / `mypy ethscan/ tests/` / `ruff check .` / `check_readme.py`). Prove non-vacuous with a reverted source mutation. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. Do not commit manually.
  - Otherwise reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral-vs-documented contract mismatch with an actual measurement), apply the smallest safe fix, and verify.

(End of file)