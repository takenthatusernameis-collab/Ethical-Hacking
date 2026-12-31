# Next task — regression-harden the --contains validation contract (repo otherwise fully green)

## State
- HEAD `c9784e1` == `origin/main`; tree clean before handoff update (controller commits/pushes).
- Baseline this session: full pytest **78061 passed, 148 skipped, 0 failed**; focused 1378 passed; mypy 499 files clean; ruff clean; check_readme 54/54; oracles 58/58.
- The --contains CLI/config parity task is implemented and committed: `ethscan/cli.py` `_check_ip` + cidr/radix checks + deferred config validation; tests in `tests/test_cli.py` and `tests/test_config_validate_deferred_values.py`.

## Next task (bounded)
1. In `tests/test_config_validate_deferred_values.py`: add valid null/blank `contains` cases for cidr/radix (expect validate exit 0) and an invalid radix `--cidr-file` parity case (validate exit 1, command exit 2).
2. In `oracle_verify_cli.py`: add a `_check_ip` oracle using stdlib `ipaddress` (valid IPv4/IPv6 incl. scoped IPv6, whitespace, invalid/empty/CIDR-form; compare stripped result or rejection).
3. Run focused tests, then full gate: pytest, coverage 100%, mypy, ruff, check_readme, oracle sweep.

## Constraints
- Do not change production behavior for this hardening task; the existing CLI/config contract is correct.
- Do not modify `.github/workflows/**`; do not add coverage pragmas/exemptions; do not commit manually (controller commits).
- Preserve all safety controls and the existing oracle/pure-helper design (invalid contains at helper level remains `in_network: false`).