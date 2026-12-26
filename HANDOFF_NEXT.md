# Handoff — symlinked `--out`/file destinations now written through, not replaced

- Branch `main`; HEAD `e000e89`. Working tree clean apart from the change below (not committed — controller commits). No source/test changes were reverted.

## What changed (this session)

- `ethscan/fileio.py` `_atomic_write`: a symlinked destination is now resolved to its target and the target is replaced atomically, preserving the link. Previously `os.replace` replaced the symlink itself, detaching it from its target and leaving the original file unchanged (and a dangling symlink was replaced by a regular file). Added a symlink resolution step before parent creation; a symlink to a directory is still rejected up front with `IsADirectoryError` naming the link. Updated the `Raises` docstring.
- `tests/test_fileio.py`: three regression tests (write_text + write_json through a symlink, symlink-to-directory EISDIR naming the link, dangling-symlink creates target) plus the existing directory suite.
- `tests/test_cli.py`: `test_out_symlink_updates_target_and_preserves_link` (CLI `--out` through a symlink).
- `tests/test_config.py`: `test_config_set_follows_symlinked_config` (config `--set` through a symlinked config).

## What was actually verified (first-hand evidence)

- `python -m pytest -q` -> 75285 passed, 159 skipped, 0 failed (~8m39s), exit 0.
- `python -m mypy ethscan/` -> Success: no issues found in 60 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions, exit 0.
- Manual repro: `write_text` through a symlink now updates the target and keeps the link; `--out <symlink>` and `config --set --config <symlink>` do the same; `--out <existing-dir>` still exit 2 naming the destination.
- `git diff --check` clean.

## Remaining / known limitations (intentionally out of scope)

- `oracle`/`postgresql` empty-target handling (exit 0, in-band) per documented contract.
- `ethscan/cli.py:4318` unreachable defensive guard (documented).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Next task

None pending. Repository fully green with no demonstrated gap after this fix. Resume only with a concrete issue; reproduce it concretely before fixing (per reliability rules). Candidate, if needed: completion `--install` writing through a symlinked rc/script path (currently non-atomic `Path.write_text`/append), but only with a concrete failing repro.

## Approaches already tried / ruled out

- All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep nesting, cyclic YAML, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, `_path_of` oracle, config `--set` invalid values, directory `--out` EISDIR, symlinked `--out`/config destinations).
- Leaving writes replacing symlinks: rejected — a symlinked config/output destination must be updated in place, otherwise the link is silently detached and the original file stays stale.