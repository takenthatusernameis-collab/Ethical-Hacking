# Next task — none pending; BOM ingestion fix completed and verified

## State
- Branch `main`; HEAD `9e57929` == origin/main. Working tree: 3 modified files (uncommitted; controller commits): `ethscan/fileio.py`, `oracle_verify_fileio.py`, `tests/test_fileio.py`. Clean otherwise; `git diff --check` clean.
- The previous agent's "none pending" handoff was accurate at HEAD, but a fresh probe found a real gap: UTF-8-BOM-prefixed JSON was rejected by `load_json`, and BOM-prefixed wordlists leaked U+FEFF into the first entry via `read_lines`.

## Task
- Completed this session (no further code task pending): fixed BOM ingestion in `ethscan/fileio.py` (`read_text` gained an `encoding` keyword defaulting to `"utf-8"`; `read_lines`/`load_json` use `"utf-8-sig"`), mirrored it in `oracle_verify_fileio.py` with two new hostile cases, and added 4 regression tests in `tests/test_fileio.py`. Config `--set` BOM preservation is intentionally unchanged and still passes.
- If the next agent resumes: the remaining work is only the controller commit/push of these three files plus this handoff; no code change is required. Resume only if a concrete issue is reported; reproduce it concretely before fixing.

## Verified (first-hand evidence)
- Focused: 62 passed (fileio + fileio oracle); config BOM test 2 passed; broader focused 550 passed.
- End-to-end: `ethscan hash --file <BOM wordlist>` hashes `admin` (not `\ufeffadmin`).
- `python oracle_verify_fileio.py` → 193 checks, 0 mismatches, exit 0.
- Full gate: 75306 passed, 147 skipped, 0 failed (9m33s); coverage TOTAL 100% (17306 stmts, 6646 branches, 0 missing); mypy clean (433 files); ruff clean (incl. oracle scripts); check_readme 54 commands, 0 drift; git diff --check clean.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- The BOM path is fixed and verified; do not re-probe unchanged. All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts).