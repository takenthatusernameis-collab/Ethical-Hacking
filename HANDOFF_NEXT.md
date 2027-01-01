# Next task — mypy 1.15 toolchain reconciliation; `load_config` coercion decision closed as no-change

## Current state
- Actual HEAD is `3699aee`, a docs-only commit on top of `3030c09` (config `_set_nested` path-segment guard + tests). Code is at `3030c09`; the prior `36ca6f9`/`3a29078`/`0272da7` references are stale for this clone.
- Working tree: only `HANDOFF_NEXT.md`, `NEXT_TASK.md`, `TASK.md` updated (uncommitted; controller commits). No `ethscan/` or test changes this session.
- The assigned pristine-sdist/interpreter matrix at `3030c09` is complete and green:
  - 3.15.3 pristine sdist: **78099 passed, 148 skipped, 0 failed**; coverage **17657/0/6804/0, 100%**; `PYTEST_EXIT=0`, `COV_EXIT=0`.
  - 3.10.22 pristine sdist (non-root, `--network host`): **78094 passed, 153 skipped, 0 failed/0 errors**; coverage **100%**, `COV_EXIT=0`. The 5-skip delta vs 3.15/3.14 is exactly the five intentional `sys.version_info < (3, 11)` int-to-str digit-limit skips. Do not retry the bridge-netns 3.10 cell (1 environment failure, superseded); an early venv without `setuptools` caused 4 packaging failures (harness prerequisite, fixed by installing setuptools, no code change).
  - 3.14.4 in-repo full gate: **78099 passed, 148 skipped, 0 failed**; coverage **100%**; `PYTEST_EXIT=0`, `COV_EXIT=0`.
- Logs: `/tmp/sdist315_full3.log`, `/tmp/sdist310_full4.log` (clean), `/tmp/full314_after_fix.log`; sdist at `/tmp/sdist_head/dist/ethscan-0.1.0.tar.gz`.

## `load_config` decision — RESOLVED: no code change
- Non-null non-mapping `defaults`/`commands` sections already signal: `ethscan/config.py:274-299` builds `section_errors`, sets `_parse_error`, and returns with the valid sibling section intact; `validate_config` mirrors the same warning; `config --validate` exits 1 and prints it.
  - Reproduced: `defaults: oops` / `defaults: [1,2]` → `_parse_error: "Failed to parse ...: config 'defaults' must be a mapping"`; CLI exit 1 with the warning.
  - Regression tests: `tests/test_config.py:158-181` (non-mapping defaults/commands/both) and `tests/test_config.py:1510+` (`test_config_cli_validate_non_mapping_section`, exit 1).
- Explicit null sections (`defaults:` / `commands:` with no value) are intentionally treated as empty/absent, not coerced errors: YAML null is the spelling of an omitted optional section, carries no data, and the codebase already relies on it (`tests/test_config.py:1317` writes `defaults:\ncommands:\n  scan:...` and expects `defaults == {}`; `:1378` uses the same null header). Reproduced: null config → no `_parse_error`, `defaults == {}`, CLI `--validate` exit 0; non-null string → exit 1.
  - Changing null to an error would be a behavior change for a legitimate empty-section spelling and is not a data-loss fix, so it was deliberately not made.
- `oracle_verify_config.py` does not cover `load_config` (its docstring lists `load_config` as out of scope for the offline oracle); `validate_config` mirrors the non-mapping warning. No oracle change is needed or warranted.

## Quick gates / open observations
- `ruff check .` clean; `check_readme.py` 54/54 no drift.
- **Mypy open discrepancy (now the next task):** with `/tmp/mypy1venv` (mypy 1.15.0 + `types-PyYAML`, but missing click/dnspython/paramiko), `mypy ethscan/ tests/` reports **33 errors in 11 files**; `mypy ethscan/` reports **3 errors in 3 files**. Reproduced first-hand this session.
  - `ethscan/ssh.py:16`, `ethscan/brute.py:14`: `import-untyped` for paramiko — `types-paramiko` is not installed; the earlier combined pip install failed because `types-dnspython` does not exist, so the scratch venv is incomplete.
  - `ethscan/config.py:47`: `yaml = None` in the try/except import is incompatible when `types-PyYAML` is installed (mypy infers `yaml` as `Module` from the successful import). This is a real source typing issue under that stub config.
  - `tests/test_config.py:2717`: `root.value[0][1]` where `root` is `Node | None` — real test union-attr; an `assert root is not None` narrows it.
  - `tests/test_dns.py`, `tests/test_resolve.py`, `tests/test_subdomains.py`: dnspython `attr-defined` (`Resolver`/`DNSException`/`from_address`) — environment/stub gap (dnspython missing or lacking inline types in that venv), not established as repo code.
  - The prior "mypy clean (187/189 files)" claim is not reproducible with this minimal scratch venv; a full-deps venv is required before treating mypy as green.
- Stale note: old TASK.md says `mac._extract_oui` returns 8 hex chars; it returns 6 (docstring/tests agree).
- Known/intentional: `oracle`/`postgresql` empty-target in-band exit 0; `ethscan/cli.py:4318` unreachable defensive guard; PBKDF2+NTLM unsupported; `config --validate` missing-base ambiguity (documented, not a crash).

## What changed
- No `ethscan/` or test changes this session. The assigned `load_config` decision is closed as a documented no-change with the evidence above. Only handoff/TASK.md doc updates (uncommitted; controller commits). The substantive 3030c09 fix remains committed.

## Next task
- Reconcile the mypy 1.15 discrepancy in a full-deps venv: install click/dnspython/paramiko and `types-paramiko` (`types-dnspython` is unavailable on PyPI), then run `/tmp/mypy1venv/bin/mypy ethscan/ tests/` with the repo config. Fix the real, minimal issues: `ethscan/config.py:47` (`yaml = None` under `types-PyYAML`, using a narrow version-robust annotation or an ignore only if it stays stable) and `tests/test_config.py:2717` (`assert root is not None` before `root.value`). Resolve the dnspython `attr-defined` test errors by checking the installed dnspython version/`py.typed` and adding a justified mypy override/stub — not by widening `ignore_missing_imports`. Target: clean `mypy ethscan/` and `mypy ethscan/ tests/` without weakening checks. If any source/test changes are made, rerun focused then full gates (pytest, coverage 100%, ruff, check_readme, oracles) on 3.14 and the affected sdist cells.
- Constraints: no `.github/workflows/**` changes; no manual commits (controller commits); smallest reversible change; preserve 100% branch coverage/safety controls; no coverage pragmas/exemptions; do not weaken validation.
- Before starting the older "formatter hostile-shape" gap (ftp/ntp/oracle/smtp/snmp/memcached/mongodb/mssql/mysql/postgresql/redis wrong-typed list fields), re-probe it: a quick all-scalar probe this session found no crashes, and sessions 118/119 fixed findings/smb, so that report looks stale or partially fixed. Do not re-run the completed sdist matrix or wheel/editable/extras; do not fabricate work or repeat verification-only sessions as progress.