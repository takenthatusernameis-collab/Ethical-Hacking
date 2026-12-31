# Handoff — regression-hardening for the `--contains` validation contract (COMPLETE; handed-off oracle work already committed)

## State
- HEAD `aaea4eb` (== `origin/main`); working tree clean; nothing uncommitted.
- The prior handoff's described "uncommitted" work (`null` `contains` VALID_CASES + `oracle_check_ip` in `oracle_verify_cli.py`/`tests/test_config_validate_deferred_values.py`) was committed in `4c5a09d`; the `_check_cidr`/`_check_cidrs` oracles it named as the next task were committed in `aaea4eb`. **That next task is already complete.**
- Full suite (with coverage): `python -m coverage run --branch --source=ethscan -m pytest -q` -> **78068 passed, 148 skipped, 0 failed** (642s).
- Coverage: `python -m coverage report` -> **TOTAL 100% (17627 stmts, 6788 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/ oracle_verify_*.py` -> Success, 499 files, 0 issues.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- `bash scripts/verify_oracles.sh` -> **58/58 exit 0**, `SWEEP_DONE`; `oracle_verify_cli.py` reports validators incl. `_check_ip`, `_check_cidr`, `_check_cidrs`, 0 mismatches.

## What changed (already committed; nothing this session)
- `tests/test_config_validate_deferred_values.py`: null `contains` VALID_CASES + null-contains validate/command parity for cidr/radix; invalid radix `--cidr-file` parity case (`10.0.0.0/33`).
- `oracle_verify_cli.py`: `oracle_check_ip` + `oracle_check_cidr`/`oracle_check_cidrs` stdlib-`ipaddress` oracles, generators, `verify_*`, wired into `checks`/`main` and the module docstring; `tests/test_oracle_verify_cli.py` (12 tests); `tests/test_cli.py` CIDR CLI regression cases (scoped IPv6 `--contains`, whitespace/tab/newline).

## Verified edge cases (already committed)
- YAML null `contains:` for cidr/radix: validate exit 0 / command exit 0; empty string and whitespace `contains:` remain invalid (validate exit 1).
- `radix --cidr-file` with `10.0.0.0/33` -> validate exit 1 / command exit 2.
- `_check_cidr`/`_check_cidrs` oracle matrix passes 100%: bare IPs, host-bit CIDRs (accepted), out-of-range prefixes, invalid tokens, mixed IPv4/IPv6 lists, `/128` bare-token rejection shape, scoped IPv6.

## Unresolved / intentionally out of scope
- `config --validate` does not flag a cidr/radix command with no base input when the config omits it (runtime exit 2 unless CLI supplies it). Left as-is per established convention.
- `oracle`/`postgresql` empty-target handling intentionally unchanged (in-band exit 0 contract).
- `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation (do not add coverage pragmas/exemptions).

## Next task
**None pending.** The prior handoff's assigned task (extend `oracle_verify_cli.py` with `_check_cidr`/`_check_cidrs` oracles + rerun the full gate) is already complete and verified green. Resume only if a concrete issue is reported; reproduce it concretely before fixing, apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
