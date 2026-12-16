# Next task

No code change pending. The queued completion prog-name contract was already implemented and is verified; this session fixed a real Click 8.5.1 test-compatibility defect in `tests/test_cli.py` (two `--validate` JSON tests now parse `result.stdout` instead of `result.output`, because Click 8.5 folds stderr into `.output`). The fix is uncommitted; the controller should commit `tests/test_cli.py`.

Current state: full repo suite 71611 passed / 147 skipped / 0 failed under click 8.1.8; rebuilt-sdist clean-venv full suite 71611 / 147 / 0 under click 8.5.1 with coverage 100% (16757 stmts, 6358 branches, 0 missing); mypy clean (383 files); ruff clean; check_readme 54/54; all 43 oracle scripts pass.

Next task: re-run the clean-venv sdist full suite with coverage after any source/test change, and keep any future CLI JSON test on `result.stdout`. Do not add speculative source/test/oracle changes; if a concrete gap is reproduced, fix minimally and rerun the full gate. Do not modify `.github/workflows/**`; do not commit manually.