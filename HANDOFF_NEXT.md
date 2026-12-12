# Handoff

## This session (Sat Dec 12 2026)
Executed the prior session's assigned next task #1: the FTP single-component (bare-major) version miss. Reproduced first, fixed in one regex quantifier, extended the property oracle generator, added regression tests, mutation-verified, and ran the full gates.

## What changed
- **`ethscan/ftp.py:105` (`_assess_ftp_version`)**: `(\d+(?:\.\d+){1,2})` → `(\d+(?:\.\d+){0,2})` (mirrors `web`). Known-server-name requirement, `\b` after the name, ≤30 non-digit gap, and `major < 3` flagging unchanged. **False-positive tradeoff (accepted, recorded per prior instruction)**: the first digit run within the 30-char non-digit gap after a known server name is now taken as the version, so an unrelated bare number there (e.g. a year/build number) would be reported as a version instead of ignored. This matches the pre-existing dotted behavior (an unrelated dotted number in the gap was already captured) and the `web`/`ldap`/`memcached` precedents; no-name, no-boundary, IPv4-only, and no-version banners still return `[]` (verified below).
- **`tests/test_ftp_target_version_property.py`**: `_rand_version` now emits `bare` / `major.minor` / `major.minor.patch` with equal choice (previously never bare, despite the docstring at line ~147 already saying `major[.minor[.patch]]`); the forward model needed no change (`split(".")[0]` handles bare). Added 4 curated bare cases (`vsFTPd 2` flagged, `ProFTPD 1 Server` flagged, `vsFTPd 3` reported-only, `Microsoft FTP 7` reported-only).
- **`tests/test_ftp.py` (+3 tests after `test_assess_ftp_version_case_insensitive`)**: `test_assess_ftp_version_bare_major_old` (exact findings for `vsFTPd 2`; `ProFTPD 1` flagged), `test_assess_ftp_version_bare_major_modern` (`vsFTPd 3` → `["FTP server version: 3"]` only), `test_assess_ftp_version_bare_major_no_boundary` (`vsFTPd2` → `[]`).
- Handoff docs (`HANDOFF_NEXT.md`, `NEXT_TASK.md`) rewritten; no other files touched.

## What was actually verified (evidence)
- Repro before fix: `"220 (vsFTPd 2)"`, `"220 ProFTPD 1 Server"`, `"220 vsFTPd 3"`, `"220 vsFTPd 0"`, `"220 Microsoft FTP 7"` → all `[]`; `"220 (vsFTPd 2.0.0)"` → reported + flagged.
- After fix: `"vsFTPd 2"` → reported + flagged (`version 2`); `"ProFTPD 1 Server"` → reported + flagged; `"vsFTPd 3"`/`"Microsoft FTP 7"` → reported only; `"vsFTPd 0"` → flagged; dotted cases unchanged; `"220 ftp.example.com FTP server ready"`, `"220 192.168.1.1 FTP server ready"`, `"vsFTPd3.0.3"`, `"vsFTPd2"`, `""`, `None` → `[]`.
- Mutation check: temporarily reverting to `{1,2}` failed exactly 7 tests (2 standalone bare tests + 4 curated bare cases + the generated property test); no-boundary test still passed under mutation as expected. Fix restored; `git diff ethscan/ftp.py` shows only the intended 1-line change.
- Focused: `pytest tests/test_ftp.py tests/test_ftp_target_version_property.py tests/test_ftp_hostile_sweep.py tests/test_ftp_normalize_findings_property.py tests/test_all_assessors_hostile_contract.py -q` → 580 passed.
- `pytest -q` (full) → **70158 passed, 147 skipped, 0 failed** (baseline 70151; +7 new tests).
- `mypy ethscan/ tests/` → Success, 374 source files. `ruff check ethscan/ tests/ check_readme.py` → All checks passed. `check_readme.py` → 54 commands, no drift. `git diff --check` clean.
- Coverage subset via `coverage run --branch --source=ethscan.ftp` over the 5 FTP test files above → `ethscan/ftp.py` 181 stmts / 62 branches, **100%** (`pytest-cov` not installed; use `coverage.py` directly).

## Blockers
- None.

## Approaches already tried / ruled out (cumulative)
- Oracle verification campaign complete for offline-verifiable pure helpers; mixed-type-key, hostile-sweep, CLI-input, test-isolation, and per-key formatter campaigns closed with regression tests (see prior handoffs).
- Assessor bare-major version matching: fixed in mongodb, mysql, memcached, ldap (prior sessions) and now ftp (this session). Closed/correct in prior sessions: redis, postgresql, mongodb, mssql, ntp, ssh, mysql, web — do not re-probe speculatively.
- **This session probed `smtp` and `snmp` to refine the next task (evidence below)**:
  - `smtp` (`ethscan/smtp.py:212`, `_SMTP_VERSION_RE`, same `[^\d]{0,30}` gap as ftp, per-server `min_major` thresholds): `"Postfix 2"` → `[]` vs `"Postfix 2.3.2"` flagged; `"Postfix 3"` → `[]`; `"Sendmail 8"` → `[]` vs `"Sendmail 8.15.2"` flagged. **No `requires_dotted` test exists for smtp** — the FTP-style fix applies cleanly.
  - `snmp` (`ethscan/snmp.py:548`, `.{0,80}?` lazy DOTALL gap): bare shapes are **intentionally rejected** by an explicit contract test, `tests/test_snmp.py:1593 test_assess_snmp_version_requires_dotted_version` (`"Windows Server 2016 Standard"`, `"Android 9"`, `"Linux 5"` → `[]`; confirmed still `[]` this session, along with `"Windows 11 Pro"`, `"FreeBSD 13"`, `"VMware ESXi 8"`, `"Net-SNMP 5"`). Do **not** relax snmp by analogy to ftp: its 80-char any-char gap makes a bare capture far more false-positive-prone (first digit run within 80 chars after e.g. `Linux`), and overturning it requires deliberately revisiting that test/contract, not a quantifier tweak. Treat as closed unless a future session produces evidence-based redesign justification.
- Probing assessors with guessed wrong shapes produces misleading misses/raises — always confirm the signature/caller shape first.
- Fabricating work or repeating verification-only sessions as progress: avoided per reliability rules 6/8.

## Next task
1. **SMTP single-component version miss (reproduced this session, not yet fixed; the one precise next task)** — `ethscan/smtp.py:210-214` `_SMTP_VERSION_RE` uses `(\d+(?:\.\d+){1,2})`, so `"220 mail.example.com ESMTP Postfix 2"` → `[]` while `"Postfix 2.3.2"` is reported + flagged (Postfix `min_major=3` in `_SMTP_SERVER_VERSIONS`); `"Postfix 3"` and `"Sendmail 8"` also missed. Smallest fix mirrors ftp/web: `{1,2}` → `{0,2}` in that one regex. Notes: thresholds are per-server (`_assess_smtp_version` looks up `min_major` by matched name), so test at least one below-threshold bare case (`Postfix 2` flagged), one at/above (`Postfix 3` reported only, since `major < min_major` is strict), and one different-threshold server (e.g. `Sendmail 8` flagged vs `Exim 4` reported-only). There is no smtp version property-oracle file (only `test_smtp.py` assessor tests at lines 212-273 plus hostile/branch-gap suites) — check whether the generated/branch-gap suites assume dotted-only before changing; keep curated no-version (`"220 mail.example.com ESMTP"`), IPv4 (`"220 192.168.1.1 ESMTP"`), and unknown-server cases at `[]`. Judge/record the same 30-char-gap bare-number false-positive tradeoff as ftp. Add regression tests in `tests/test_smtp.py` after `test_assess_ftp_version_case_insensitive`'s smtp analogue `test_assess_smtp_version_case_insensitive`, mutation-check (revert to `{1,2}` → bare cases fail), then focused (smtp suites) + full gates.
2. **Do not batch snmp with smtp** — see ruled-out evidence above; snmp bare majors are an explicit contract decision, not a reproduced bug.
3. Otherwise: README-vs-code drift audit of non-threshold descriptive claims (per-command "detects X / flags Y" clauses), verifying each against its assessor code/tests before editing; do not fabricate findings.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.
- Do not modify `.github/workflows/**`; do not commit manually.
