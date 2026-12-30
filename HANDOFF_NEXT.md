# Handoff — Python 3.10 floor execution-verified; one-line test timeout fix pending controller commit

## State
- HEAD: `2154f45` (docs-only on `0b7724c` → `90ed411` → `249f4eb`, which fixed the `tests/test_ping.py` Python 3.14 `socket.timeout` read-only-descriptor blocker via `self.timeout` → `self._timeout`). Branch `main` up to date with `origin/main` at `2154f45`.
- Working tree: ONE uncommitted change, `tests/test_file_content_sweep.py` line 78, `PER_INVOCATION_TIMEOUT` 5 → 10 (see "Pending commit" below). No other source/test/oracle/README/workflow changes; `git status` shows only that file modified.
- Full 3.14 gate re-verified WITH the one-line change on this tree: `pytest -q` → 75398 passed, 148 skipped, 0 failed; `coverage run --branch --source=ethscan -m pytest -q` → exit 0, 75398/148/0; `coverage report -m` → TOTAL 100% (17424 stmts, 6694 branches, 0 missing), report exit 0. (Same counts as the prior handoff; the change is test-only and does not alter coverage.)
- Full 3.10 gate (new this session, execution-verified): see "CPython 3.10 verification" below.

## CPython 3.10 verification (new this session)
The prior handoff claimed the 3.10 floor could not be provisioned (no uv/conda/pyenv/python3.10/deadsnakes). That was false: network was available and uv installed quickly.
- Provisioned: `~/.local/bin/uv python install 3.10` → CPython 3.10.22; venv at `/tmp/venv310` (outside the repo).
- Installed: project editable with `[dev]` + `cryptography`; aligned to the 3.14 gate where possible: `click==8.1.8`, `PyYAML==6.0.3`. (Python 3.10 maxes out at dnspython 2.8.0 and coverage 7.16.2; 2.9.x/7.18.x require 3.11.) Added `pip` to the venv because `tests/test_packaging.py` builds/installs with pip.
- Commands/results (all with `/tmp/venv310/bin/python`, repo cwd):
  - `pytest -q` → 75393 passed, 153 skipped, 0 failed (exit 0). (5 fewer passed / 5 more skipped than 3.14: dependency-version-specific skips, 0 failures.)
  - `coverage run --branch --source=ethscan -m pytest -q` → exit 0, 75393/153/0; `coverage report -m` → TOTAL 100% (17424 stmts, 6694 branches, 0 missing), report exit 0.
  - `mypy ethscan/ tests/ oracle_verify_*.py` → Success, no issues in 497 files (with click==8.1.8; see note).
  - `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed.
  - `python check_readme.py` → 54 commands, 0 drift, exit 0.
  - `pytest tests/test_packaging.py -q` → 13 passed (after adding pip to the venv).
  - `bash scripts/verify_oracles.sh` with `/tmp/venv310/bin` first on PATH → 58/58 exit 0.
- Note: with unaligned click 8.5.1, 3.10 mypy reported 2 errors (`mix_stderr` not a `CliRunner` kwarg) in `tests/test_cli.py` and `tests/test_bom_cli_ingestion.py`; aligning to `click==8.1.8` (matching the 3.14 gate) made mypy clean. Latent observation, not changed: pyproject declares `click>=8.1` with no upper bound; newer click makes mypy flag that kwarg (the 3.10 full pytest still passed with 8.5.1). Out of scope unless a task asks; consider pinning or migrating off `mix_stderr` separately.

## Reproduce
```
~/.local/bin/uv python install 3.10
~/.local/bin/uv venv --python 3.10 /tmp/venv310
~/.local/bin/uv pip install --python /tmp/venv310/bin/python -e "<repo>[dev]" cryptography
~/.local/bin/uv pip install --python /tmp/venv310/bin/python "click==8.1.8" "PyYAML==6.0.3" pip
cd <repo>
/tmp/venv310/bin/python -m pytest -q
/tmp/venv310/bin/python -m coverage run --branch --source=ethscan -m pytest -q
/tmp/venv310/bin/python -m coverage report -m
/tmp/venv310/bin/python -m mypy ethscan/ tests/ oracle_verify_*.py
/tmp/venv310/bin/python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py
/tmp/venv310/bin/python check_readme.py
PATH=/tmp/venv310/bin:$PATH bash scripts/verify_oracles.sh
```

## This session (chronological)
1. Read the prior handoff (claimed fully green, 3.10 not execution-verified, provisioning impossible) and the task docs.
2. Installed uv, provisioned CPython 3.10.22, built `/tmp/venv310`, installed the project + dev deps + cryptography, added pip, aligned click/PyYAML to the 3.14 gate.
3. Full 3.10 pytest (first pass, unaligned deps): 75393 passed, 153 skipped, 0 failed.
4. Full 3.10 coverage (first pass): TOTAL 100%, but 1 failure: `tests/test_file_content_sweep.py::test_every_input_file_survives_hostile_content[config]` — under coverage the config invocation took 5.62s, exceeding the test's 5s SIGALRM. Isolated reproduction under coverage: 5.71s, fail; without coverage: ~2.3s, pass. Confirmed a coverage-only timing flake, not a product bug.
5. Minimal fix: raised `PER_INVOCATION_TIMEOUT` 5 → 10 in that test file (test-only, still a strict per-invocation cap). Focused test now passes under 3.10 coverage (5.62s) and 3.14 coverage (1.48s).
6. Full 3.10 coverage with the fix: exit 0, 75393/153/0, TOTAL 100%, report exit 0. mypy/ruff/check_readme/oracles/packaging all clean under 3.10.
7. Full 3.14 pytest + coverage with the fix: 75398/148/0 and TOTAL 100%, both exit 0.

## Pending commit (controller)
- Uncommitted: `tests/test_file_content_sweep.py` `PER_INVOCATION_TIMEOUT` 5 → 10 (one line). `git diff` shows exactly this. Do not revert; the controller should commit it so the 3.10 coverage gate stays green. (Repo convention: no manual commits; controller commits.)

## Remaining
- No demonstrated product/source defect. The 3.10 floor is now execution-verified, closing the only known unverified declared floor.
- Known intentional limitations (unchanged): `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract); `ethscan/cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported and `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).
- Latent, not changed: unbounded `click>=8.1` + newer click mypy `mix_stderr` observation (above).

## Approaches already tried / why not repeated
- Trusting the prior "no pending task" handoff without independent verification: replaced by first-hand re-verification of every gate at 3.14 and a new 3.10 execution gate.
- Retrying the flaky coverage test unchanged: would fail again (reproduced 5.71s > 5s); instead fixed the threshold with the minimal test-only change and reran the full gate.

## Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually (controller commits); leave the one-line test change and handoff/docs in the working tree.
- Preserve the existing architecture and safety controls; smallest reversible change.
- Do not fabricate work or repeat verification-only sessions as progress. Resume only on a concrete report: reproduce it, fix one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, then rerun the full gate (pytest/coverage/mypy/ruff/check_readme/oracles), preserving safety.
- Do not count control-marker-only commits as project progress.