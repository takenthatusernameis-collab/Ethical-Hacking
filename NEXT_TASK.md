# Next task — none pending (3.10 floor now execution-verified); one commit pending

## State
- HEAD `2154f45` (docs-only). Working tree has ONE uncommitted change: `tests/test_file_content_sweep.py` line 78 `PER_INVOCATION_TIMEOUT` 5 → 10 (fixes a reproduced coverage-only 5s-alarm flake). Controller should commit it; do not revert.
- Full 3.14 gate with the change: pytest 75398/148/0; coverage 100% (17424/6694); mypy 497 clean; ruff clean; check_readme 54/54; oracles 58/58.
- Full 3.10 gate (new, execution-verified with uv-provisioned CPython 3.10.22 in `/tmp/venv310`, click 8.1.8 / PyYAML 6.0.3): pytest 75393/153/0; coverage 100% (17424/6694); mypy 497 clean; ruff clean; check_readme 54/54; oracles 58/58; packaging 13 passed. The 5-passed/5-skipped delta vs 3.14 is dependency-version-specific skips (dnspython 2.8.0 is the 3.10 max; coverage 7.16.2), 0 failures.

## Task
- **None pending** for product/source work. No demonstrated defect.
- Precise optional follow-up (only if explicitly requested): widen the tested matrix by provisioning CPython 3.11/3.12/3.13 with uv and running the full gate (or at least pytest+coverage+mypy+ruff+check_readme+oracles) on each. This is cheap (`uv` installs them quickly) and would confirm the declared floor and the 3.14 baseline on intermediate versions. Do not claim a version is verified without running it; if a version fails, record the concrete failure and fix one module at a time (mirroring `oracle_verify_*.py`, adding unit tests) before rerunning the full gate.
- Separate optional packaging observation (out of scope unless requested): pyproject declares `click>=8.1` unbounded; with click 8.5.1, mypy flags `mix_stderr` in two test files (runtime still passes). Consider pinning `click<8.2` or migrating tests off `mix_stderr`, with a full-gate rerun.

## Constraints / out of scope
- Do not modify `.github/workflows/**`; do not commit manually (controller commits) — leave the one-line test fix and docs in the working tree for the controller.
- `oracle`/`postgresql` empty-target handling, `ethscan/cli.py:4318`, and PBKDF2+NTLM/NTLM-pepper behavior are intentional and out of scope unless a task explicitly changes them.
- Preserve safety; smallest reversible change; rerun the full gate after any change.