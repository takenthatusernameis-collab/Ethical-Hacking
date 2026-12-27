# Next task — none pending; repo fully green (75310 passed, 0 failed)

## State
- Branch `main`; HEAD unchanged (controller commits). Working tree contains one new file, `tests/test_cli_docs_contract.py` (untracked). No `ethscan/` or oracle changes outstanding.
- This session added 5 offline contract guards:
  - README command set == CLI command set.
  - README flags exist on their CLI command (forward, incl. global options).
  - Every per-command CLI flag is documented in the README (reverse).
  - Global flags (except `--help`/`--version`) are documented somewhere.
  - `ethscan/` source parses under Python 3.10 and avoids 3.11+ APIs (tomllib, datetime.UTC, typing.Self/override, asyncio.TaskGroup); scans the installed package.
- README guards skip if `README.md` is absent (bare wheel install); the Python guard still runs against installed source.

## Verified (first-hand evidence, this session)
- `python -m pytest tests/test_cli_docs_contract.py -q` → 5 passed.
- Negative controls (reverted): bogus README flag → forward fails; removed real flag → forward+reverse fail; `import tomllib` in `ethscan/version.py` → Python guard fails. `git status` back to only the new test file.
- `python -m pytest -q` → 75310 passed, 151 skipped, 0 failed (~8m01s).
- `python -m mypy ethscan/ tests/` → clean (435 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → clean.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0.
- Coverage not re-measured; no `ethscan/` source changed and the addition is test-only, so the prior 100% (17306 stmts / 6646 branches / 0 missing) still holds.

## Task
- None pending. No source change required. Resume only if a concrete issue is reported; reproduce it concretely before fixing. Do not repeat verification-only sessions as progress, and do not re-probe the BOM path or the README/CLI surface unchanged (now covered bidirectionally).

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts).
- New this session: README flag drift guard (forward+reverse+global) and Python 3.10 minimum guard, both with negative controls. Do not re-probe unchanged.