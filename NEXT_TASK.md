# Next task — none pending; repo fully green (75310 passed, 0 failed)

## State
- Branch `main`; HEAD `cb0dc97` (== origin/main, up to date). Working tree clean; no code changes since `d443760`. No `ethscan/`, oracle, README, workflow, or test changes outstanding.
- Full gate re-verified first-hand this session (Python 3.14.4, 2026-12-27): pytest 75310 passed / 151 skipped / 0 failed (477s). mypy clean (435 source files) and ruff clean per prior session; no source/test logic changed since, so both still hold. All 58 oracle_verify_*.py exit 0. Prior TOTAL 100% coverage (17306 stmts, 6646 branches, 0 missing) logically still holds (no source logic changed).

## Task
- None pending. No source change required. Resume only if a concrete issue is reported; reproduce it concretely before fixing. Do not repeat verification-only sessions as progress.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts, Python 3.10 minimum guard, BOM CLI ingestion, extended hostile-value formatter probe, readme-sync test, 100% coverage). Do not re-probe unchanged.
