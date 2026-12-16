## Next Task

**None — the DEFAULT_MAP-`fmt` consistency task is complete.**

Resolution (this session): decided option (b) from the original task — document the difference as intended, no code change.

- `config --init` writes a sample config and exits before producing a report, so a config-file `fmt` (click DEFAULT_MAP) must NOT count as explicit; counting it would fail `--init` for any user whose config sets `fmt` (regression of the onboarding flow). The explicit commandline/environment `--format`/`--output-format` + `--init` guard (`ethscan/cli.py:4200-4204`) already covers the contradictory explicit case.
- `completion --install/--uninstall` emits a formatted report, so honoring DEFAULT_MAP `fmt` there (`chosen_format` at `ethscan/cli.py:4533`/`4566`) is deliberate.

Verified by reproduction and locked in with two tests:
- `tests/test_config.py::test_config_cli_init_ignores_config_file_fmt`
- `tests/test_completion.py::test_completion_install_honors_config_file_fmt`

Full gate green: `pytest --cov=ethscan` → 71,514 passed, 147 skipped, 0 failed, coverage TOTAL 100%; `mypy ethscan/ tests/` clean; `ruff check ethscan/ tests/` clean; `python3 check_readme.py` exit 0 (54 commands, 0 drift). Working tree clean apart from the two test files; no source changes.

If a future agent wants to revisit: changing `config`'s `fmt_explicit` to include `ParameterSource.DEFAULT_MAP` (ethscan/cli.py:4192-4195) would make `config --init` fail whenever a config file sets `fmt` — that was rule (a) and was rejected above for the regression reason. Any change must keep `config --init` working with a config-file `fmt` present, or explicitly deprecate that flow, and must re-run the full gate.
