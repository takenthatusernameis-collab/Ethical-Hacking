# Next Task

## Current State
Repository fully green (Sat Dec 12 2026):
- `pytest -q` → 70161 passed, 147 skipped, 0 failed
- `mypy ethscan/ tests/` → Success: no issues in 374 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- `git diff --check` clean; changed files this session: `ethscan/smtp.py`, `tests/test_smtp.py`, `tests/test_smtp_response_property.py`, handoff docs
- Coverage: branch-coverage subset (5 smtp test files) shows `ethscan/smtp.py` at 100% (305 stmts, 130 branches). Note: `pytest-cov` is not installed — use `python3 -m coverage run --branch --source=ethscan.smtp -m pytest ...` + `coverage report`.

## Completed this session (do not re-probe speculatively)
- **SMTP bare-major fix** (`ethscan/smtp.py:212`): `_SMTP_VERSION_RE` `{1,2}` → `{0,2}` (mirrors ftp). `"Postfix 2"`/`"Sendmail 8"` now reported + flagged; `"Postfix 3"`/`"Exim 4"` reported only (strict `major < min_major`); no-version/IPv4/unknown-server/`None` stay `[]`. Accepted tradeoff (recorded in HANDOFF_NEXT.md): a bare number within the 30-char gap after a known server name is taken as the version. +2 standalone tests in `tests/test_smtp.py`; property oracle in `tests/test_smtp_response_property.py` updated in 3 places (oracle regex, `Postfix 3` vector → reported-only, +`Sendmail 8` flagged vector, generated shape now emits bare 1/3 of the time) — **correction: this oracle file exists** (prior handoff said it did not); mutation-verified (revert to `{1,2}` fails exactly 5 bare tests).
- **Remaining dotted-required sweep**: only `snmp` (`ethscan/snmp.py:548`, 80-char lazy gap) still requires a dotted version — explicit contract test, closed; do not relax by analogy (see HANDOFF_NEXT.md).
- **README spot-check**: smtp (line 49) and ftp (line 50) descriptive claims verified against code this session; no drift, no edit.

## Next Task
1. **README-vs-code descriptive-claim drift audit (the one precise next task)** — audit the per-command "detects X / parses Y / flags Z" descriptive clauses in `README.md` for the commands other than smtp/ftp (already verified above) and other than machine-checked command/flag presence (`check_readme.py` covers that). For each clause verify against assessor/formatter code + tests before editing; fix only verified drift (wrong server list, wrong threshold, claimed-but-absent or absent-but-present flagging), one command section at a time, then focused + full gates. Do not fabricate findings; record sections that check out.
2. **Do not batch snmp** — explicit `requires_dotted_version` contract + 80-char gap; only revisit with evidence-based redesign justification, never a bare quantifier change.
3. Otherwise: only start a new assessor-semantics change with a reproduced concrete gap first (see closed list in HANDOFF_NEXT.md); do not re-probe closed assessors speculatively.

## Constraints
- Reproduce a concrete gap first for any code-semantics change; README audit claims must be verified against code before editing
- Apply the smallest safe fix; one module/section at a time
- Rerun focused then broader gates (pytest/mypy/ruff/check_readme)
- Preserve safety controls
- Do not modify `.github/workflows/**`
- Do not fabricate work or repeat verification-only sessions as progress
- Do not repeat the pop-`sys.modules`-keys restore pattern (see HANDOFF_NEXT.md history); restore original module objects, and reload any module reloaded against a stub back against the real modules in `finally`
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope
- Do not commit manually
