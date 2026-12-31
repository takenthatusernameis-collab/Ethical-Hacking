# Next task — global-defaults deferred validation parity (starts with `defaults.ports`)

See `HANDOFF_NEXT.md` for the full state, what changed, verified evidence, intentional residuals, and constraints.

## Reproduction (currently broken)
```
defaults:
  ports: notaport
commands:
  scan:
    target: 127.0.0.1
```
- `python -m ethscan config --config cfg --validate` -> exit 0 (incorrect; reports valid).
- `python -m ethscan --config cfg scan --format json` -> exit 2 with `Invalid value for '--ports': Invalid port number 'notaport'`.

## Task
- Extend the `defaults` loop in `_config_value_warnings` (`ethscan/cli.py:941-967`) so global defaults also get `_deferred_config_value_detail` checks, using the same union semantics as the existing default checks: warn only if every command that has the parameter rejects the value; do not warn when at least one accepts. This preserves the documented no-false-positive union rule while catching values no command accepts.
- Add regression tests for the false negative (`defaults.ports: notaport` + scan target -> validate 1 / scan exit 2) and valid defaults (`common`, `all` -> validate 0 and not a usage error). Keep the union tradeoff explicit; do not add a rule that flags values some commands accept.
- After `ports` is green and branch coverage is 100%, consider the same treatment for other deferred keys (cidr/diff, enumerators, endpoints), but do not bundle them into the first change.
- Preserve 100% branch coverage: cover new branches in the defaults-deferred helper/tests.
- Rerun focused then the full gate: `pytest tests/` with coverage (expect 100%), full `mypy ethscan/ tests/ oracle_verify_*.py`, full `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py`, `python3 check_readme.py`, and `bash scripts/verify_oracles.sh`.

## Constraints
- Do not flag empty `radix.cidrs_option` unconditionally (false positives for valid `--cidr-file` configs).
- Do not change the permissive `--set` contract; `--validate` remains the gate.
- Do not reopen intentional residuals (`validate` command `--ports`/`--contains`, `oracle`/`postgresql` empty targets, unreachable guards).
- Do not modify `.github/workflows/**`, do not commit manually (controller commits), and do not add coverage pragmas/exemptions to force 100%.
- Prefer the smallest change that fixes the demonstrated `defaults.ports` case; do not fabricate defects on a green repo.