## Next Task

**Test the existing completion `--uninstall` feature to restore the lint/coverage gate (pre-existing breakage at HEAD, commit `a3db1f2`).** Production code should not change unless a new test first demonstrates a defect.

Evidence (verified first-hand last session):
- Coverage TOTAL 99% (`fail_under=100` fails): `ethscan/completion.py` missing lines 385-432 (`uninstall_completion` body, 29 stmts, 82% file coverage); `ethscan/cli.py` missing 4472 (`--install`+`--uninstall` conflict) and 4511-4538 (CLI `--uninstall` branch).
- Ruff: 7 F401 unused imports in `tests/test_completion.py:22-31` (`format_install_report_*`, `format_uninstall_report_*`, `uninstall_completion`) — imported but never called by any test.
- No test in `tests/test_completion_hostile_sweep.py` / sweeps references uninstall either.

Do: add tests in `tests/test_completion.py` mirroring the existing install tests — script removed, RC source line removed (other lines preserved), `already_uninstalled` when absent, `script_removed: false` when no script, both shell-detection branches, unsupported shell → exit 2, `--install --uninstall` together → exit 2, JSON/markdown/CSV + default human message, `--out`. Optionally extend `tests/test_completion_hostile_sweep.py` per its `INSTALL_REPORT_FIELDS` pattern. Do not lower `fail_under`, do not add `pragma: no cover`.

Verify: `ruff check ethscan/ tests/` clean, full branch-coverage run TOTAL 100%, `mypy` clean (380 files), `check_readme.py` 54/54, `oracle_verify_completion.py` passes, full suite 0 failures (last session baseline: 71475 passed, 147 skipped — expect that plus the new uninstall tests).

Last change (prior session): `config --init PATH` now refuses to overwrite an existing file/directory/broken symlink (exit 2, `--init` hint, via `os.path.lexists` in `ethscan/cli.py`), with +3 tests in `tests/test_config.py` and a README note; previously it silently destroyed the existing config. Verified: focused config+CLI 1308 passed, oracle_verify_config 7355 checks, mutation check on the guard fails all 3 new tests. `oracle`/`postgresql` empty-target handling and the `cli.py` unreachable guard remain out of scope; do not re-probe closed angles (see HANDOFF_NEXT.md).
