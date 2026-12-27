# Next task — none pending; repo fully green (75310 passed, 0 failed)

## State
- Branch `main`; HEAD `a440263` (== origin/main, up to date). Working tree clean. No `ethscan/` or oracle changes outstanding. No untracked test files; all referenced test files are committed (controller commits).
- This session confirmed the true baseline first-hand rather than trusting stale handoff HEADs (`8f6a830`/`fc9bde0`/`9e57929` in older docs were stale; actual HEAD is `a440263`). The green claim itself was accurate.

## Verified (first-hand evidence, this session)
- `python -m pytest -q` -> 75310 passed, 151 skipped, 0 failed (~8m07s).
- `python -m mypy ethscan/ tests/` -> clean (435 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> clean.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- Coverage not re-measured (not installed); no `ethscan/` source changed since last measurement, so prior TOTAL 100% (17306 stmts / 6646 branches / 0 missing) logically still holds.

## Task
- None pending. No source change required. Resume only if a concrete issue is reported; reproduce it concretely before fixing. Do not repeat verification-only sessions as progress.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts, Python 3.10 minimum guard, BOM CLI ingestion). Do not re-probe unchanged.
