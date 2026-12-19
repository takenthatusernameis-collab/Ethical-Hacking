# Next task

## Status: session complete; repository green with `main.py` direct-script entry-point fix

Reproduced a genuine defect (not fabricated): `python ethscan/main.py` crashed with
`ModuleNotFoundError: No module named 'ethscan'` (and, once importable, an `AttributeError`
from `ethscan/ssl.py` shadowing stdlib `ssl` via `ftplib`), despite `main.py` shipping a shebang
and `__name__ == "__main__"` guard marking it an entry point. This matches the handoff's own
resume criterion ("newly reproduced defect / behavioral evidence vs documented contract").

Fix (`ethscan/main.py`): on direct-script invocation, drop the script directory from `sys.path`
(prevents stdlib shadowing, e.g. `ssl`) and insert the repo root (makes the `ethscan` package
importable) before `from ethscan.cli import cli`. `python -m ethscan` and normal imports are
unaffected. Branch-free `sys.path` filter keeps 100% branch coverage with no new branch points.

Added regression test `tests/test_main.py::test_ethscan_main_direct_script_runs` (subprocess runs
`python ethscan/main.py --version`, asserts exit 0 and `ethscan.__version__`).

Working tree: only `ethscan/main.py` and `tests/test_main.py` modified. Not committed (controller commits).

### Independently re-confirmed baseline and gates

- `python -m pytest -q` -> **71968 passed, 147 skipped, 0 failed** (~333s; +1 vs baseline is the new direct-script test).
- Coverage-gated: `python -m coverage run --branch --source=ethscan -m pytest -q` -> **71968 passed, 147 skipped, 0 failed**; `coverage report --fail-under=100` -> **TOTAL 100% (16775 stmts, 6368 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` -> clean (416 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> all passed.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- `git diff --check` clean.

## Next task (for the next agent)

None pending. Repository fully green (71968 passed, 147 skipped, 0 failed; 100% branch coverage)
with every `ethscan/` module covered by an independent `oracle_verify_*.py` script (`main` is a
CLI entry point re-export). Resume only with a newly reproduced defect (focused failing check,
fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix,
rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and
100% branch coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target
contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits).
Preserve 100% branch coverage and the smallest reversible change.
