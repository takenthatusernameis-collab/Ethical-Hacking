# Next task — fix empty-input structured output (2026-12-29)

## State
- HEAD at session start: `490137b` on `main`; working tree now has uncommitted changes (`ethscan/cli.py`, `tests/test_cli.py`, new `tests/test_cli_empty_input_format.py`) for the controller to commit. Use `git rev-parse HEAD` rather than trusting a hash quoted in a doc.
- Strict typing enforced: `python -m mypy ethscan/ tests/` → clean (437 source files, `warn_unused_ignores` set).
- Coverage TOTAL 100% (17393 statements, 6682 branches, 0 missing).

## Verification (first-hand, final tree)
- Full suite under coverage → **75382 passed, 147 skipped, 0 failed**; `coverage report` → **100%**.
- `python -m mypy ethscan/ tests/` → clean (437 files).
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0.
- 2160-case CLI contract sweep → 0 problems (7 before the fix). Oracles for cli/hash/passwords pass.

## What was fixed
- `audit`/`hash` with no input and an explicit structured format (`--output-format` or explicit `--format`) now emit the normal empty JSON/Markdown/CSV report instead of plain text with exit 0. The omitted default still prints `No passwords provided.` (backward compatible). `--out` + no input still exits 2. See `HANDOFF_NEXT.md` for the diff and evidence.

## Next task
- No known defect; the gate is green.
  If future work is needed: encode the fast full-CLI hostile sweep as a permanent regression test (all 54 commands, seeded 2-3 option combos, <20s, assert exit codes/no tracebacks/valid JSON on exit 0), then rerun the full gate. The ad-hoc sweep lives in `/tmp` and `test_cli_fuzz.py` covers only 6 of 54 commands.
  Optional design follow-up (do not do speculatively): decide whether `--out` + no input + explicit `--output-format json` should write the empty report instead of exiting 2; if changed, update the two `--out`-no-input tests and rerun the gate.
- Known intentional limitations, unchanged: `oracle`/`postgresql` empty-target handling (exit 0, in-band error per the documented README contract); `PBKDF2+NTLM` unsupported.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits); the working tree is intentionally dirty with the fix for the controller to commit.