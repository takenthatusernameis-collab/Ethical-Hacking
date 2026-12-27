# Handoff — BOM CLI ingestion regression added; full gate green (75309 passed)

- Branch `main`; HEAD `b0c9b50` == origin/main. Working tree has one untracked file, `tests/test_bom_cli_ingestion.py` (3 offline CLI BOM regression tests); no `ethscan/` or oracle changes. `git diff --check` clean.
- Added end-to-end BOM coverage at the CLI boundary for the helpers the BOM fix touched: `radix --cidr-file` (read_lines), `audit --file` (read_lines skip_comments=False + `_require_utf8`), and `vuln --services-file` (load_json). All pass; focused BOM cluster (`test_bom_cli_ingestion.py test_fileio.py test_oracle_verify_fileio.py test_target.py`) → 450 passed.
- Negative control (in-process monkeypatch of pre-fix IO, repo untouched): radix exits 2 (BOM CIDR rejected), audit exits 0 but emits `\ufeffpassword123`, vuln exits 2 ("Unexpected UTF-8 BOM") — all three new assertions fail pre-fix, so they are real regressions.
- Full gate with the new test file (the only later changes are these handoff docs, non-code): `coverage run --branch --source=ethscan -m pytest -q` → 75309 passed, 147 skipped, 0 failed (584.64s); coverage TOTAL 100% (17306 stmts, 6646 branches, 0 missing); `mypy ethscan/ tests/` → clean (434 source files); `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → All checks passed; `python3 check_readme.py` → 54 commands, 0 drift, exit 0.
- The full gate supersedes the prior 75306 figure (measured at `9e57929`, before the BOM commit and the new tests).

## Remaining / known limitations (unchanged, intentionally out of scope)

- `oracle`/`postgresql` empty-target handling (exit 0, in-band) per documented contract.
- `ethscan/cli.py:4318` unreachable defensive guard (documented).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits): the new test file is untracked — controller should `git add tests/test_bom_cli_ingestion.py` before committing.

## Next task

- None pending. Repository fully green with the BOM fix plus CLI-level regression coverage. Resume only with a concrete issue; reproduce it concretely before fixing. Do not re-probe the BOM path unchanged (now covered at unit, oracle, and CLI levels).

## Approaches already tried / ruled out

- The BOM path is fixed and verified; do not re-apply or re-probe unchanged. CLI-level BOM ingestion is now covered for the read_lines and load_json consumers. All prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep/cyclic nesting, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, empty-target except intentional oracle/postgresql, ruff gate extended to oracle scripts).