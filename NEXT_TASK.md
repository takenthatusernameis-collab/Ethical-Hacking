# Next task — oracle coverage for the `_check_cidr` / `_check_cidrs` CLI wrappers (repo otherwise fully green)

## State
- HEAD `d125222`; this session's implementation changes are uncommitted in `oracle_verify_cli.py` and `tests/test_config_validate_deferred_values.py` (controller commits/pushes).
- Baseline after the completed `--contains` hardening: full pytest **78066 passed, 148 skipped, 0 failed**; coverage **100%** (17627 stmts / 6788 branches / 0 missing); mypy 499 files clean; ruff clean; check_readme 54/54; oracle sweep 58/58 (`oracle_verify_cli.py`: 5 validators, 0 mismatches).
- Completed this session: null `contains` VALID_CASES + null-contains validate/command parity for cidr/radix, an invalid radix `--cidr-file` parity case (`10.0.0.0/33`), and an independent `_check_ip` stdlib-`ipaddress` oracle with a ~160-case matrix.
- Important correction: YAML null `contains:` is valid (validate 0 / command 0), but empty string and whitespace `contains:` are **invalid** (validate 1). Keep that distinction.

## Next task (bounded)
1. In `oracle_verify_cli.py`: add `oracle_check_cidr` / `oracle_check_cidrs` (stdlib `ipaddress`), generators, `verify_*`, and wire them into `checks` in `main` plus the module docstring. Cover bare IPs, host-bit CIDRs (accepted), out-of-range prefixes, invalid tokens, mixed-family lists, and the exact `/128` bare-token rejection shape.
2. Add CLI-level regression cases for scoped IPv6 `--contains` (`fe80::1%eth0`, `fe80::1%1`) and whitespace/tab/newline if not already covered: exit 0, JSON `contains.ip` stripped; invalid/empty remains exit 2.
3. Run focused tests, then the full gate: pytest, coverage (must stay 100%), mypy, ruff, check_readme, oracle sweep.

## Evidence for the next agent (do not redo exploration)
- `_check_cidr("notacidr", "--cidr")` -> `"'notacidr/128' does not appear to be an IPv4 or IPv6 network"`.
- `_check_cidr("10.0.0.0/33", "--cidr")` -> `"'10.0.0.0/33' does not appear to be an IPv4 or IPv6 network"`.
- `_check_cidrs(["10.0.0.0/8", "2001:db8::/32"], "--cidrs")` -> `"Cannot mix IPv4 and IPv6 networks in a single radix tree"`.
- `_check_cidrs(["10.0.0.0/8", "bogus"], "--cidrs")` -> `"'bogus/128' does not appear to be an IPv4 or IPv6 network"`.
- `_check_cidr("10.0.0.1/24", "--cidr")` is **accepted** (host bits normalized).
- `oracle_verify_cidr.py` already covers pure `normalize_cidr`/`parse_cidrs`; target the Click wrappers/messages, not duplicate the pure helpers.

## Constraints
- Do not change production behavior; the existing CLI/config contract is correct.
- Do not modify `.github/workflows/**`; do not add coverage pragmas/exemptions; do not commit manually (controller commits).
- Preserve existing oracle/pure-helper design and safety controls.