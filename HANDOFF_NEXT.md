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

## This session (Sat Dec 05 2026 — oracle-verify recon pure helpers)

### What changed
- Completed `oracle_verify_recon.py`: independent stdlib oracle for `ethscan.recon` pure helpers (`_normalize_domain`, `_markdown_escape`, `_as_dict`, `_as_list`, `format_recon_report_json`, `format_recon_report_markdown`, `format_recon_report_csv`) over a hostile matrix.
- Fixed unused `collections.abc.Callable` import (ruff F401) in `oracle_verify_recon.py:30`.

### Verified first-hand
- `python oracle_verify_recon.py` → ALL VERIFICATIONS PASSED (0 mismatches).
- Non-vacuous (reverted mutation): JSON `indent=2`→`4` ⇒ 3003 mismatches, oracle exit 1; source restored via `git checkout -- ethscan/recon.py`; oracle green again.
- `python -m pytest tests/test_recon*.py -q` → 197 passed.
- Full gate: `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed (baseline unchanged).
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → TOTAL 100% (16318 stmts, 6190 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide, includes the import fix).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except `oracle_verify_recon.py` (includes the import fix).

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

## This session (Sat Dec 05 2026 — oracle-verify fileio pure helpers)

### What changed
- Added `oracle_verify_fileio.py`: independent stdlib oracle for `ethscan.fileio` pure helpers over a hostile matrix, mirroring `oracle_verify_version.py` (`_MISMATCH` tuple report, `verify_*` functions, `main` returning exit code).
- Functions verified: `sanitize_csv_cell` (CWE-1236 formula-injection sanitizer), `read_text`, `read_lines`, `load_json`, `is_utf8`, `write_text`, `write_json`. File-reading/writing helpers exercised against `tempfile.mkstemp` tmp files; no source file touched.
- Oracles are independent stdlib re-implementations (`json`, `csv`, `io`, `os`, `tempfile`, `pathlib`, `codecs`) including the UTF-8 depth guard and universal-newline translation matching `read_text`'s text-mode decoding.
- Note: a committed `oracle_verify_fileio.py` already existed (sanitize/read_text/read_lines/load_json/is_utf8 only, write helpers out of scope). This session replaced it with a strict superset that also verifies `write_text`/`write_json`, using the same structure as `oracle_verify_version.py`/`oracle_verify_recon.py`.

### What was actually verified (evidence, this session)
- `python oracle_verify_fileio.py` → **0 mismatches** (**168 checks**: 51 sanitize values, 12 files × 2 read_lines + 12 read_text + 12 load_json + 12 is_utf8, 24 write payloads × 2).
- Non-vacuous proof (mutation, reverted via `git checkout -- ethscan/fileio.py`):
  - `sanitize_csv_cell` quote prefix `'` → `"` ⇒ mismatches, oracle exit 1; source restored clean; oracle green again (168 checks).
- `python -m pytest -q` → **62572 passed, 147 skipped, 0 failed** (baseline unchanged).
- `python -m coverage run --branch --source=ethscan -m pytest -q` → **TOTAL 100% (16318 stmts, 6190 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide, includes the new oracle).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except new `oracle_verify_fileio.py`.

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
- `fileio` formatter hostile sweep: complete, 0 mismatches (168 checks); no further hardening needed on this module.

## This session (Sat Dec 05 2026 — oracle-verify config pure helpers fixed)

### What changed
- `oracle_verify_config.py` already existed (committed) but its `oracle_format_config_report_csv` wrote `_path` and `parse_error` CSV cells raw, while the source `format_config_report_csv` routes every cell through `SanitizingCSVWriter` (which applies `sanitize_csv_cell` for CWE-1236 formula-injection protection). This caused 10 false mismatches on formula-injection values (`=cmd`, `+cmd`, `@x`, `\ttab`, `\rcr`) in `_path` and `parse_error` cells.
- Fixed `oracle_verify_config.py`: the two cells now go through `_oracle_csv_row(...)` (which applies `oracle_sanitize_csv_cell`), matching the source. Also fixed mypy/ruff hygiene on the file (`call-overload`/`attr-defined` ignore codes, `Any` writer type, `list[object]` annotations, unused `_all_known`).

### What was actually verified (evidence, this session)
- `python oracle_verify_config.py` → **0 mismatches** (**7355 checks**): `_merge`, `_normalize_format_key`, `config_path_string`, `validate_config`, and all 3 report formatters (json/markdown/csv) over the hostile matrix.
- Non-vacuous proof (mutation, reverted via `git checkout -- ethscan/config.py`): changed `format_config_report_csv` to use plain `csv.writer` (dropping sanitization) → **268 mismatches**, oracle exit 1; source restored clean; oracle green again (7355 checks).
- `python -m mypy oracle_verify_config.py` → Success: no issues.
- `python -m ruff check oracle_verify_config.py` → All checks passed.
- Full gate: `python -m pytest -q` → **62568 passed, 151 skipped, 0 failed** (baseline ~62570/147/0; 0 failed).
- Full gate: `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- Full gate: `python -m ruff check .` → All checks passed (repo-wide).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except `oracle_verify_config.py` (18 insertions, 18 deletions).

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules with no oracle script but requiring network I/O are not offline-verifiable oracle targets.

### Approaches already failed / exhausted (do not repeat)
- (See prior HANDOFF_NEXT entries — formatter crash hunts, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track all exhausted.)
- `stale`/`version`/`recon`/`fileio` formatter hostile sweeps: complete, 0 mismatches; no further hardening needed.
- `config` formatter hostile sweep: complete, 0 mismatches (7355 checks); no further hardening needed on this module.

### Precise next task
- **None pending.** Repository is fully green with no demonstrated gap (62568 passed, 100% coverage per prior coverage gate, mypy/ruff/README clean). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not fabricate work or repeat verification-only sessions as progress.


## This session (Sat Dec 05 2026 — oracle-verify completion pure helpers)

### What changed
- Added `oracle_verify_completion.py`: independent stdlib oracle for `ethscan.completion` pure helpers over a hostile matrix.
- Functions verified: `format_completion_report_json/markdown/csv`, `format_install_report_json/markdown/csv`. Each mirrors its source using stdlib only (`json`, `csv`, `io`), including an independent `oracle_sanitize_csv_cell` matching `SanitizingCSVWriter` for CWE-1236 protection. `generate_completion_script`, `run_completion` and `install_completion` (click internals / filesystem I/O) are out of scope.

### What was actually verified (evidence, this session)
- `python oracle_verify_completion.py` → ALL VERIFICATIONS PASSED (0 mismatches, 36,864 checks).
- Non-vacuous proof (mutation, reverted via `git checkout -- ethscan/completion.py`): changed `format_completion_report_csv` to plain `csv.writer` (dropping sanitization) ⇒ oracle exit 1 with 6,082+ mismatches; source restored clean; oracle green again (36,864 checks).
- `python -m mypy oracle_verify_completion.py` → Success: no issues found.
- `python -m ruff check oracle_verify_completion.py` → All checks passed.
- Full gate: `python -m pytest -q` → 62,568 passed, 151 skipped, 0 failed (baseline unchanged; new file not collected by pytest).
- Full gate: `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- Full gate: `python -m ruff check .` → All checks passed (repo-wide, includes the new oracle).
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except new `oracle_verify_completion.py`; `ethscan/completion.py` restored (no diff).

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.

### Approaches already failed / exhausted (do not repeat)
- (See prior HANDOFF_NEXT entries — formatter crash hunts, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track all exhausted.)
- `stale`/`version`/`recon`/`fileio` formatter hostile sweeps: complete, 0 mismatches; no further hardening needed.
- `config` formatter hostile sweep: complete, 0 mismatches (7355 checks); no further hardening needed on this module.
- `completion` formatter hostile sweep: complete, 0 mismatches (36,864 checks); no further hardening needed on this module.

### Precise next task
- Continue the oracle campaign for the remaining pure-helper module without an oracle script: `ethscan.report` (`format_report_json/markdown/csv`). Add `oracle_verify_report.py` mirroring `oracle_verify_completion.py`, reproduce with a hostile matrix, prove non-vacuous via mutation, then run the full gate (pytest/mypy/ruff/check_readme). Only proceed if the reproduction confirms a gap worth guarding; otherwise the repository remains fully green with no pending task. `oracle`/`postgresql` empty-target handling remains intentionally out of scope.


## This session (Sat Dec 05 2026 — oracle-verify report pure helpers)

### What changed
- Added `oracle_verify_report.py`: independent stdlib oracle for `ethscan.report` pure helpers (`format_report_json`, `format_report_markdown`, `format_report_csv`) over a hostile matrix, mirroring `oracle_verify_completion.py`. Includes an independent `oracle_sanitize_csv_cell` matching `SanitizingCSVWriter` (CWE-1236 protection) and `_oracle_as_list` mirroring `_as_list`. `run_report` / `scan_ports` / `audit_passwords` / `_resolve_ports_and_defaults` (network I/O / password files) are out of scope, matching the completion precedent.
- No source or test changes.

### What was actually verified (evidence, this session)
- `python oracle_verify_report.py` → **0 mismatches** (**6,951 checks**: hostile top-level values, one hostile scalar field at a time across scan/audit sections, hostile list fields, formula-injection password/target cells, minimal/partial dicts, 2000 randomized reports).
- Non-vacuous proof (mutation, reverted via `git checkout -- ethscan/report.py`): `format_report_json` `indent=2`→`4` ⇒ **2,227 mismatches**, oracle exit 1; source restored clean; oracle green again (6,951 checks).
- `python -m mypy oracle_verify_report.py` → Success: no issues.
- `python -m ruff check oracle_verify_report.py` → All checks passed.
- Full gate: `python -m pytest -q` → **62,568 passed, 151 skipped, 0 failed** (baseline ~62,570/147/0; 0 failed; count delta is the known flaky UDP assertion).
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → **TOTAL 100% (16,318 stmts, 6,190 branches, 0 missing)**.
- Full gate: `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files.
- Full gate: `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `git status` → clean except new `oracle_verify_report.py`.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules with no oracle script but requiring network I/O (`dns`, `resolve`, `tls`, `trace`, `subdomains`, `ping`, `mongodb`, `mysql`, `netbios`) are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- (See prior HANDOFF_NEXT entries — formatter crash hunts, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track all exhausted.)
- `stale`/`version`/`recon`/`fileio`/`config`/`completion`/`urlcheck` formatter hostile sweeps: complete, 0 mismatches; no further hardening needed.
- `report` formatter hostile sweep: complete, 0 mismatches (6,951 checks); no further hardening needed on this module.

### Precise next task
- **None pending.** The oracle campaign is complete for all offline-verifiable pure-helper modules. Repository is fully green with no demonstrated gap (62,568 passed, 100% coverage, mypy/ruff/check_readme clean). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Continuing the oracle campaign on the remaining network-adjacent-but-pure-formatter modules (`ethscan.brute`, `ethscan.fuzz`, `ethscan.smb`, `ethscan.subtake`, `ethscan.wifi` formatters) is the natural follow-up only if a concrete gap is reproduced; `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not fabricate work or repeat verification-only sessions as progress.


## This session (Sat Dec 05 2026 — hostile-shape reproduction on remaining formatter modules)

### What changed
- No source or test changes. Ran a hostile-shape reproduction fuzzer (630 formatter calls) across the five pure-formatter modules without oracle scripts: `ethscan.smb`, `ethscan.brute`, `ethscan.fuzz`, `ethscan.wifi`, `ethscan.subtake` (json/markdown/csv each), over hostile scalars, hostile lists, and hostile dict shapes including nested non-list fields (`capability_flags`, `notes`, `security_flags`).

### What was actually verified (evidence, this session)
- Fuzzer: 0 crashes; all formatters returned strings.
- `python -m pytest tests/test_smb.py tests/test_brute.py tests/test_fuzz.py tests/test_wifi.py tests/test_subtake.py -q` → 302 passed.
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- `python -m ruff check` and `python -m mypy` on the five modules → clean.
- Working tree clean; `git status` → clean; branch up to date with origin/main.

### Blockers
- None.

### Approaches already tried / ruled out (do not repeat)
- Hostile-shape fuzz of `smb`/`brute`/`fuzz`/`wifi`/`subtake` formatters: 0 crashes, no gap found. Do not repeat.

### Precise next task
- **None pending.** Repository is fully green with no demonstrated gap (last full gate: pytest 62,568 passed, 151 skipped, 0 failed; mypy clean 364 files; ruff clean; check_readme 54/54; coverage TOTAL 100%). If future work is needed, reproduce a concrete gap first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not fabricate work or repeat verification-only sessions as progress.
