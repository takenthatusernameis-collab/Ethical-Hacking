# Handoff — README/CLI contract guard added; repo fully green

- Branch `main`; working tree has exactly one new file, `tests/test_cli_docs_contract.py` (untracked; controller commits). No `ethscan/`, oracle, README, or workflow changes outstanding. HEAD unchanged (controller commits).
- This session added 5 deterministic, offline tests closing a real gap: `check_readme.py` only checks command drift, not option drift.
  - `test_readme_commands_match_cli` — README command bullets == CLI commands.
  - `test_readme_flags_exist_on_cli` (forward) — every README-documented flag exists on that command (or is global).
  - `test_cli_flags_documented_in_readme` (reverse) — every per-command CLI flag is documented.
  - `test_global_flags_documented_somewhere` — global flags (except `--help`/`--version`) are documented.
  - `test_package_source_matches_declared_minimum_python` — scans the installed `ethscan` package: parses every module with `ast.parse(feature_version=(3, 10))` and rejects 3.11+ APIs (`tomllib`, `datetime.UTC`, `typing.Self`/`override`, `asyncio.TaskGroup`).
  - README tests skip if `README.md` is absent (e.g. bare wheel install); the Python test runs against the installed source.
- Negative controls (all reverted): injected `--bogus-flag` into the cidr README → forward test fails; replaced `--ports` with `--protocols` → forward+reverse fail; appended `import tomllib` to `ethscan/version.py` → Python guard fails. All restored; `git status` shows only the new test file.
- Full gate re-verified first-hand: `pytest -q` → 75310 passed, 151 skipped, 0 failed (8m01s); `mypy ethscan/ tests/` → clean (435 files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → clean; `check_readme.py` → 54 commands, 0 drift, exit 0. Coverage NOT re-measured: no `ethscan/` source changed and the addition is test-only, so the prior 100% (17306 stmts / 6646 branches / 0 missing) logically still holds (a test cannot reduce coverage).

## Remaining / known limitations (unchanged, intentionally out of scope)

- `oracle`/`postgresql` empty-target handling (exit 0, in-band) per documented contract.
- `ethscan/cli.py:4318` unreachable defensive guard (documented).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Next task

- None pending. Repository fully green with a bidirectional README↔CLI contract guard and a Python 3.10 minimum guard. Resume only if a concrete issue is reported; reproduce it concretely before fixing, apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not re-probe the BOM path or the README/CLI surface unchanged (now covered in both directions).

## Approaches already tried / ruled out

- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts).
- New this session: README flag drift guard (forward+reverse+global) and Python 3.10 minimum guard, each with a negative control. Do not re-probe unchanged.