# Next task — none pending; repo fully green (75310 passed, 0 failed)

## State
- Branch `main`; HEAD `abd2760` (== origin/main, up to date). Working tree clean; no code changes since `d443760` (`abd2760` is this session's docs-only sync). No other `ethscan/`, oracle, README, workflow, or test changes outstanding.
- Full gate previously re-verified first-hand at `d443760`: pytest 75310 passed / 151 skipped / 0 failed; mypy clean (435 files); ruff clean; check_readme 54 commands, 0 drift; all 58 oracle_verify_*.py exit 0. Coverage not re-measured (not installed); prior TOTAL 100% (17306 stmts, 6646 branches, 0 missing) logically still holds. This session confirmed the environment is functional (ruff clean; focused pytest subset 490 passed).

## Task
- None pending. No source change required. Resume only if a concrete issue is reported; reproduce it concretely before fixing. Do not repeat verification-only sessions as progress.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts, Python 3.10 minimum guard, BOM CLI ingestion, extended hostile-value formatter probe). Do not re-probe unchanged.
