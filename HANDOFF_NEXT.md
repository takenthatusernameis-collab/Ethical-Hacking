# Handoff — directory `--out` bug fixed; repository fully green (independently re-verified)

- Branch `main`; HEAD `0689172`. Working tree clean apart from the change below (not committed — controller commits). No source/test changes were reverted.

## What changed (this session)

- `ethscan/fileio.py` `_atomic_write`: an existing-directory destination is now rejected up front with `IsADirectoryError` naming the destination, before any temporary file is created. Previously `os.replace` failed mid-write naming a random temp file (and, in a non-writable parent, surfaced as `EACCES` instead of `EISDIR`). Added `import errno`; updated the `_atomic_write` docstring Raises section.
- `tests/test_fileio.py`: parametrized regression test (`write_text` + `write_json`) asserting `errno == EISDIR`, `exc.filename == str(destination)`, and no leftover temp files.
- `tests/test_cli.py`: `test_cidr_out_directory_error_names_the_destination` asserting exit 2, message names the destination, no `.tmp`/`Traceback` in output.
- `HANDOFF_NEXT.md` / `NEXT_TASK.md`: recorded this change and the verified state.

## What was actually verified (evidence, first-hand — handoff claims not trusted)

- Reproduced the defect before fixing: without the fix, the new tests fail naming a temp file (`.../adir.<hash>.tmp`) instead of the destination.
- `python -m pytest -q` -> 75278 passed, 159 skipped, 0 failed (exit 0), ~8m08s.
- `python -m coverage run -m pytest -q` + `coverage report` -> TOTAL 17305 statements, 0 missing; 6644 branches, 0 missing; 100% (branch).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 433 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `bash scripts/verify_oracles.sh` -> 58/58 `oracle_verify_*.py` exit 0, `SWEEP_DONE`, exit 0.
- Manual repro of `--out <existing-dir>` (e.g. `version --out /tmp/outdir2`) -> exit 2, `Error: Invalid value for '--out': [Errno 21] Is a directory: '/tmp/outdir2'`, no traceback.
- `git diff --check` clean; `git status` clean apart from the 3 files above.

## Remaining / known limitations (intentionally out of scope)

- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per their documented/intentional contract).
- `ethscan/cli.py:4318` unreachable defensive guard (documented).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Next task

None pending. Repository fully green with no demonstrated gap after this fix. Resume only with a concrete issue; reproduce it concretely before fixing (per reliability rules).

## Approaches already tried / ruled out

- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep nesting, cyclic YAML, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, `_path_of` oracle, config `--set` invalid values).
- Leaving the temp-file-named EISDIR/behavior: rejected — the `_atomic_write` docstring promises the original error is preserved, and a directory destination must name the destination, not a random temp file.
