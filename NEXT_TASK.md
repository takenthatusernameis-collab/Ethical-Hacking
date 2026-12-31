# Next task — --contains IP validation on cidr/radix + config --validate parity

## State
- HEAD `8ff798f` == `origin/main`; working tree has uncommitted changes (this task; do not commit manually — controller commits).
- Baseline: pytest 78061 passed / 148 skipped / 0 failed; mypy 0 issues (499 files); ruff clean; check_readme 54/54 no drift; coverage TOTAL 100%.

## What changed
- `ethscan/cli.py`: `_check_ip` helper; `cidr` and `radix` validate `--contains` as an IP (CLI exit 2 on invalid); `_deferred_config_value_detail` mirrors the check for `config --validate`.
- Pure helpers (`ethscan/cidr.py`, `ethscan/radix.py`) and oracles intentionally unchanged (invalid contains -> `in_network: false`).
- `tests/test_cli.py` / `tests/test_config_validate_deferred_values.py`: old `is_not_a_usage_error` test flipped to expect exit 2; + CLI unit tests; + deferred-config invalid/valid/parity cases.

## Next task
- Commit the changes (controller commits) and verify persistence (`git status` clean, CI green). Repo is fully green; no further bounded feature task.
- Constraint: do not modify `.github/workflows/**`.