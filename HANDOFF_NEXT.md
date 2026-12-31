# Handoff — regression-hardening for the `--contains` validation contract (COMPLETE)

## State
- HEAD `d125222` (controller commit for the previous handoff docs); implementation changes below are **uncommitted** in the working tree. The controller commits/pushes at session end; do not commit manually.
- Full suite this session (with coverage): `python -m coverage run --branch -m pytest -q` -> **78066 passed, 148 skipped, 0 failed** (657.98s).
- Coverage: `python -m coverage report -m` -> **TOTAL 100% (17627 stmts, 6788 branches, 0 missing)**.
- Focused: `tests/test_config_validate_deferred_values.py` -> **169 passed**.
- `python -m mypy ethscan/ tests/ oracle_verify_*.py` -> Success, 0 issues (499 files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- `bash scripts/verify_oracles.sh` -> **58/58 exit 0**, `SWEEP_DONE`; `oracle_verify_cli.py` now reports **5 validators, 0 mismatches** (includes `_check_ip`).

## What changed (uncommitted)
- `tests/test_config_validate_deferred_values.py`:
  - Added `cidr-contains-null` and `radix-contains-null` to `VALID_CASES` (YAML null `contains:` -> validate exit 0).
  - Added `NULL_CONTAINS_PARITY_CASES` / `test_null_contains_validate_and_command_both_accept`: validate exit 0 and the actual `cidr`/`radix` command exit 0 for null `contains`.
  - Added `10.0.0.0/33` to `RADIX_CIDR_FILE_CONTENT_CASES` (invalid prefix) — the existing test already asserts validate exit 1 and command exit 2 for each case, so this extends the invalid radix `--cidr-file` parity matrix.
- `oracle_verify_cli.py`:
  - Added `oracle_check_ip` (stdlib `ipaddress`, independently builds the quoted `"<value> does not appear to be an IPv4 or IPv6 address"` rejection message).
  - Added `generate_check_ip_inputs` (~160 cases: valid IPv4/IPv6, scoped IPv6 by name/index, IPv4-mapped, padded/tab/newline whitespace, empty/whitespace, invalid forms, CIDR-form, leading zeros, null/DEL/fullwidth, plus 100 random inputs) and `verify_check_ip`; wired `_check_ip` into the sweep checks list and the module docstring.

## Verified edge cases (this session)
- YAML null `contains:` for both `cidr` and `radix`: validate exit 0 and command exit 0.
- Empty string `""` and whitespace `"   "` `contains:` remain invalid (validate exit 1, detail includes the ipaddress message). The prior handoff's "null/blank contains -> exit 0" was imprecise: **blank string is invalid; only YAML null is treated as not supplied**. Existing `cidr-contains-empty` / `radix-contains-empty` expectations were correct and were not changed.
- `radix --cidr-file` with `10.0.0.0/33` -> validate exit 1, command exit 2; mixed IPv4/IPv6 file still exits 1/2.
- Oracle matrix passes 100% with zero mismatches, including scoped IPv6 (`fe80::1%eth0`, `fe80::1%1`), IPv4-mapped IPv6, padded valid values, CIDR-form rejection, and the `/128` bare-token shape is not relevant here (that is `_check_cidr`).

## Unresolved / intentionally out of scope
- `config --validate` does not flag a cidr/radix command with no base input when the config omits it (runtime exit 2 unless CLI supplies it). CLI overrides config, so recoverable; left as-is per the established convention.
- `oracle`/`postgresql` empty-target handling intentionally unchanged.
- Pure helpers (`run_cidr`/`run_radix`) with an invalid `contains` still yield `in_network: false` by design; the CLI/`_check_ip` layer now rejects it before calling them.
- Implementation changes are uncommitted; controller commit/push at session end.

## Next task (one bounded task)
**Extend `oracle_verify_cli.py` with independent oracles for the CIDR CLI wrappers `_check_cidr` / `_check_cidrs`** (the sibling validators of the just-oracled `_check_ip`), then rerun the full gate.
1. Add `oracle_check_cidr` / `oracle_check_cidrs` using stdlib `ipaddress`, a generator, and `verify_*`; wire into `checks` in `main` and the module docstring.
2. Cover: bare IPs (valid and invalid), host-bit CIDRs (accepted), out-of-range prefixes, invalid tokens, mixed IPv4/IPv6 lists, and the exact `/128` bare-token rejection shape.
3. Add CLI-level regression cases for scoped IPv6 `--contains` (`fe80::1%eth0`, `fe80::1%1`) and whitespace/tab/newline if not already covered, asserting exit 0 and JSON `contains.ip` stripped; keep invalid/empty exit 2.
4. Run focused tests, then the full gate: pytest, coverage (must stay 100%), mypy, ruff, check_readme, oracle sweep.

### Evidence for the next agent (do not redo exploration)
- `_check_cidr("notacidr", "--cidr")` -> `"'notacidr/128' does not appear to be an IPv4 or IPv6 network"` (bare invalid tokens get `/128` appended before the error).
- `_check_cidr("10.0.0.0/33", "--cidr")` -> `"'10.0.0.0/33' does not appear to be an IPv4 or IPv6 network"`.
- `_check_cidrs(["10.0.0.0/8", "2001:db8::/32"], "--cidrs")` -> `"Cannot mix IPv4 and IPv6 networks in a single radix tree"`.
- `_check_cidrs(["10.0.0.0/8", "bogus"], "--cidrs")` -> `"'bogus/128' does not appear to be an IPv4 or IPv6 network"`.
- `_check_cidr("10.0.0.1/24", "--cidr")` is **accepted** (host bits normalized), so do not use it as an invalid case.
- `oracle_verify_cidr.py` already covers the pure `normalize_cidr`/`parse_cidrs`; the new oracle should target the Click wrappers and their messages, not duplicate the pure helpers.

### Constraints
- Do not change production behavior for this hardening task; the existing CLI/config contract is correct.
- Do not modify `.github/workflows/**`; do not add coverage pragmas/exemptions; do not commit manually (controller commits).
- Preserve existing oracle/pure-helper design and safety controls.

(End of file - total 75 lines)