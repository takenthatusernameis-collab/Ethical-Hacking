# Next task — none pending; BOM fix plus CLI regression tests, full gate green (75309 passed)

## State
- Branch `main`; HEAD `b0c9b50` == origin/main. Working tree has one untracked file, `tests/test_bom_cli_ingestion.py` (3 offline CLI BOM regression tests); no `ethscan/` or oracle changes; `git diff --check` clean.
- The BOM fix (`ethscan/fileio.py`, `oracle_verify_fileio.py`, `tests/test_fileio.py`) is committed in `8f6a830`. The new CLI regression file is uncommitted and ready for the controller to `git add`/commit.

## Task
- Completed this session: added `tests/test_bom_cli_ingestion.py` with 3 deterministic offline CliRunner regressions for BOM ingestion at the CLI boundary: `radix --cidr-file` (read_lines), `audit --file` (read_lines skip_comments=False + `_require_utf8`), and `vuln --services-file` (load_json). No source change.
- Negative control: with pre-fix IO monkeypatched in-process, radix exits 2, audit emits `\ufeffpassword123`, vuln exits 2 — all three new assertions fail pre-fix, confirming real regressions.
- If the next agent resumes: no code change is required. Resume only if a concrete issue is reported; reproduce it concretely before fixing. Do not repeat verification-only sessions as progress.

## Verified (first-hand evidence)
- Focused BOM cluster: 450 passed (3 new + 447 prior).
- Full gate: 75309 passed, 147 skipped, 0 failed (584.64s); coverage TOTAL 100% (17306 stmts, 6646 branches, 0 missing); mypy clean (434 files); ruff clean (incl. oracle scripts); check_readme 54 commands, 0 drift; `git diff --check` clean. This supersedes the prior 75306 figure (pre-BOM-commit).

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits); add the untracked test file when committing.
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- The BOM path is fixed and verified; do not re-probe unchanged. CLI-level BOM ingestion is now covered for read_lines and load_json consumers. All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts).