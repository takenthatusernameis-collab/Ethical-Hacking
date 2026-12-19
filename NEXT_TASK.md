# Next task

## Status: session complete; repository green with automated wheel install/runtime probe (now exercising both entry points with a real `cidr` command; one test file modified; not committed)

The remaining optional follow-up from the prior handoff is now closed: the suite previously built and inspected a wheel but never installed or executed it. Added `test_built_wheel_installs_and_runs_from_outside_repo` to `tests/test_packaging.py`, which builds the wheel with the existing helper, installs it offline into an isolated `pip --target` (`--no-index --no-deps`), and runs the generated console script and `python -m ethscan` from a cwd outside the repo with `PYTHONPATH=<target>`. It asserts both report `ethscan.__version__`, the import resolves inside the install target rather than the source tree, and an offline `cidr` command executes with the expected JSON. Non-vacuity was proven first-hand by temporarily adding a `raise RuntimeError("mutation-probe")` to `ethscan.cidr.run_cidr`: only the new test failed, and restoring the source made it pass. The probe now also runs an offline `cidr` through `python -m ethscan` and asserts its JSON equals the console script's; non-vacuity of that added assertion was proven by temporarily making `ethscan/__main__.py` exit 1 for non-`--version` args, which failed only the new module-cidr assertion.

### Independently re-confirmed baseline and gates

- `python -m pytest -q` -> **71967 passed, 147 skipped, 0 failed** (336.30s).
- Coverage-gated: `python -m coverage run --branch --source=ethscan -m pytest -q` -> **71967 passed, 147 skipped, 0 failed**; `coverage report --fail-under=100` -> **TOTAL 100% (16770 stmts, 6368 branches, 0 missing)**.
- `python -m mypy ethscan/ tests/` -> clean (416 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> all passed.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.
- Focused packaging+cidr: 117 passed. `git diff --check` clean.

## This session

- Implemented the bounded packaging gap: added the install/runtime probe and its docstring paragraph; no `ethscan/` source changes.
- Extended that probe to run a real `cidr` command through `python -m ethscan` and assert its JSON equals the console script's, so the documented two-entry-point claim is true. No `ethscan/` source changes; only `tests/test_packaging.py` (+20/-10).
- Working tree: only `tests/test_packaging.py` code changes plus this handoff/NEXT_TASK update. Not committed (controller commits).

## Next task (for the next agent)

None pending. Repository fully green (71967 passed, 147 skipped, 0 failed; 100% branch coverage) with every `ethscan/` module (excluding `__init__`, `__main__`, and the `main` CLI re-export) covered by an independent `oracle_verify_*.py` script, and the wheel install/runtime path automated for both entry points with a real command. Resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix, rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and 100% branch coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.

## Gap scan (evidence, first-hand)

- `tests/test_packaging.py` builds and installs a real wheel offline and runs the installed console script and `python -m ethscan` from outside the repo with a real `cidr` command, asserting identical JSON, in addition to inspecting the artifact (module completeness, `py.typed`, entry point, METADATA version/core deps, no tests/oracle leakage).
- Every `ethscan/` module (excluding `__init__`, `__main__`, and the `main` CLI re-export) has a matching `tests/test_*.py` file and a matching root `oracle_verify_<module>.py` script; the only unmapped oracle script is the documented `netbios_helpers` shared parser oracle.
- CLI commands and README command bullets are in sync (54 each, both directions empty).
- No `TODO`/`FIXME`/`XXX`/`HACK` markers in `ethscan/`; no reproducible defect found.