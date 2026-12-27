# Next task — none pending; BOM ingestion fix committed and verified

## State
- Branch `main`; HEAD `8f6a830` == origin/main. Working tree clean (the BOM fix in `ethscan/fileio.py`, `oracle_verify_fileio.py`, `tests/test_fileio.py` is committed in `8f6a830`; no other changes; `git diff --check` clean).
- Independently re-verified the baseline rather than trusting the prior claim: `mypy ethscan/ tests/` → clean (433 source files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed; `python3 check_readme.py` → 54 commands, 0 drift, exit 0; `pytest tests/test_fileio.py tests/test_oracle_verify_fileio.py tests/test_target.py -q` → 447 passed.
- Prior full gate (at `9e57929`): `coverage run --branch --source=ethscan -m pytest -q` → 75306 passed, 147 skipped, 0 failed (9m33s); coverage TOTAL 100% (17306 stmts, 6646 branches, 0 missing); mypy clean (433 files); ruff clean (incl. oracle scripts); check_readme 54 commands, 0 drift.

## Task
- Completed (no further code task pending): fixed BOM ingestion in `ethscan/fileio.py` (`read_text` gained an `encoding` keyword defaulting to `"utf-8"`; `read_lines`/`load_json` use `"utf-8-sig"`), mirrored it in `oracle_verify_fileio.py` with two new hostile cases, and added 4 regression tests in `tests/test_fileio.py`. Config `--set` BOM preservation is intentionally unchanged and still passes. Committed in `8f6a830`.
- If the next agent resumes: no code change is required. Resume only if a concrete issue is reported; reproduce it concretely before fixing. Do not repeat verification-only sessions as progress.

## Verified (first-hand evidence)
- Focused: 447 passed (fileio + fileio oracle + target).
- Full gate: 75306 passed, 147 skipped, 0 failed (9m33s); coverage TOTAL 100% (17306 stmts, 6646 branches, 0 missing); mypy clean (433 files); ruff clean (incl. oracle scripts); check_readme 54 commands, 0 drift; git diff --check clean.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- The BOM path is fixed and verified; do not re-probe unchanged. All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts).