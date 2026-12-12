# Next Task

## Current State
Repository fully green (Sat Dec 12 2026):
- `pytest -q` → 70158 passed, 147 skipped, 0 failed
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean; changed files this session: `ethscan/ftp.py`, `tests/test_ftp.py`, `tests/test_ftp_target_version_property.py`, handoff docs
- Coverage: branch-coverage subset (5 FTP test files) shows `ethscan/ftp.py` at 100% (181 stmts, 62 branches). Note: `pytest-cov` is not installed — use `python3 -m coverage run --branch --source=ethscan.ftp -m pytest ...` + `coverage report`.

## Completed this session (do not re-probe speculatively)
- **FTP bare-major fix** (`ethscan/ftp.py:105`): `_assess_ftp_version` regex `{1,2}` → `{0,2}` (mirrors `web`). `"220 (vsFTPd 2)"`/`"ProFTPD 1 Server"` now reported + flagged; `"vsFTPd 3"`/`"Microsoft FTP 7"` reported only; no-name/IPv4/no-boundary/no-version/`None` stay `[]`. Accepted tradeoff (recorded in HANDOFF_NEXT.md): a bare number within the 30-char gap after a known server name is taken as the version. Property oracle `_rand_version` extended to emit bare majors; +3 standalone tests in `tests/test_ftp.py`, +4 curated in the property file; mutation-verified (dotted-only regex fails exactly the 7 bare-major tests).
- **SMTP/SNMP probes** (evidence in HANDOFF_NEXT.md): `smtp` misses bare majors with no dotted-requirement contract (next task). `snmp` bare rejection is intentional (`tests/test_snmp.py:1593 test_assess_snmp_version_requires_dotted_version`) with an 80-char lazy gap — closed, do not relax by analogy.

## Next Task
1. **SMTP single-component version miss (reproduced, small; the one precise next task)** — `ethscan/smtp.py:210-214` `_SMTP_VERSION_RE`: `{1,2}` → `{0,2}` (mirrors ftp). Evidence: `"Postfix 2"` → `[]` vs `"Postfix 2.3.2"` flagged; `"Postfix 3"`, `"Sendmail 8"` also missed. Thresholds are per-server (`major < min_major`, strict), so cover below/at-or-above bare cases for ≥2 servers with different thresholds (e.g. `Postfix 2` flagged / `Postfix 3` reported-only; `Sendmail 8` flagged / `Exim 4` reported-only). No smtp version property-oracle file exists — add regression tests in `tests/test_smtp.py` near the existing `_assess_smtp_version` tests (lines 212-273), check hostile/branch-gap suites for dotted-only assumptions, keep no-version/IPv4/unknown-server cases at `[]`, mutation-check, record the 30-char-gap tradeoff, then focused + full gates.
2. **Do not batch snmp** — explicit `requires_dotted_version` contract + 80-char gap; only revisit with evidence-based redesign justification, never a bare quantifier change.
3. Otherwise: README-vs-code drift audit of non-threshold descriptive claims, verifying each against assessor code/tests before editing. Do not fabricate findings.

## Constraints
- Reproduce a concrete gap first (done for item 1 — evidence in HANDOFF_NEXT.md)
- Apply the smallest safe fix; one module at a time
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md history); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
