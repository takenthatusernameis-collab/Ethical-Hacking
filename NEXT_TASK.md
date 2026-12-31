# Next task — global-defaults deferred validation parity (`defaults.ports`) — COMPLETE

The `defaults.ports` deferred-validation parity task is implemented, committed (`45abc0e`), and verified (see `HANDOFF_NEXT.md`).

- `defaults.ports: notaport` + scan target -> `config --validate` exit 1 / `scan` exit 2 (was false-negative exit 0).
- Valid defaults `common`/`all` -> validate exit 0 / scan exit 0.
- Focused: 152 passed in `tests/test_config_validate_deferred_values.py`. Full session gate green: 77925 passed, 148 skipped, 0 failed; coverage 100%; mypy clean; ruff clean; check_readme 0 drift; oracles 58/58 exit 0.

## Suggested next task (from `HANDOFF_NEXT.md`)
- None pending. Consider extending the same deferred-defaults treatment to remaining deferred keys (`cidr`/`diff`, enumerators, endpoints), using the same union semantics, only if a concrete false-negative is demonstrated. Do not flag empty `radix.cidrs_option` unconditionally. If no such false-negative exists, the repo is green and no further action is required.
