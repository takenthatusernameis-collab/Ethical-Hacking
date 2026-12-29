# Handoff — fixed empty-input structured-output contract (2026-12-29)

## State
- HEAD at session start: `490137b` on `main`. Working tree now has UNCOMMITTED changes (the controller commits at the end of the session): `ethscan/cli.py`, `tests/test_cli.py`, new `tests/test_cli_empty_input_format.py`. Use `git rev-parse HEAD` rather than trusting a hash quoted in a doc.
- Dev toolchain installed: pytest, ruff, mypy, coverage, dnspython.

## What changed this session
- **Real bug fixed (contract violation, found by a 2160-case CLI sweep).** `audit` and `hash` with no input and an *explicitly requested* structured format (`--output-format json|markdown|csv`, or an explicit deprecated `--format`) exited 0 but printed the plain-text line `No passwords provided.` to stdout instead of a JSON/Markdown/CSV report. Reproduced:
  - `python3 -m ethscan audit --output-format json </dev/null` → `No passwords provided.` (exit 0, not JSON)
  - `python3 -m ethscan hash --output-format json </dev/null` → same
  - The sweep found 7 such cases (5 audit, 2 hash); after the fix: 0.
- `ethscan/cli.py`:
  - Added `_explicit_output_format(ctx, output_fmt, fmt)`: returns the format when `--output-format` is set, or when the deprecated `--format` was actually supplied (via `ParameterSource`, mirroring the existing `completion`/config pattern); returns `None` for the omitted default.
  - Added `_empty_audit_report` / `_empty_hash_report`, which render the normal empty report through the existing formatters (JSON/Markdown/CSV, including `--check` for hash). No new serialization logic.
  - `audit` and `hash_cmd` now accept `ctx` (`@click.pass_context`) and, with no input: keep the old text and exit 0 when no format flag was given (backward compatibility), or emit the empty structured report when one was explicitly requested. `--out` with no input still exits 2 (existing contract/tests preserved).
- `tests/test_cli.py`: updated `test_hash_no_passwords` to assert the new JSON contract (`passwords_hashed == 0`, `results == []`) instead of the old text.
- `tests/test_cli_empty_input_format.py` (new, 15 tests): covers audit/hash JSON/MD/CSV empty input via stdin and `--file`, `--check` JSON/MD/CSV, the deprecated `--format` alias, default-no-flag text, `--out` + no input exit 2 (with and without explicit JSON), and non-empty input still producing valid JSON. Covers every new helper branch.

## What was actually verified (first-hand, final tree)
- Full suite under coverage: `python3 -m coverage run --branch -m pytest -q` → **75382 passed, 147 skipped, 0 failed**; `coverage report` → **TOTAL 100%** (17393 statements, 6682 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → Success: no issues in 437 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, no drift, exit 0.
- Contract sweep re-run (`/tmp/sweep3.py`, 2160 seeded multi-option cases across all 54 commands with `--output-format json`) → **0 problems** (was 7). Also `/tmp/sweep2.py` (2160 combos, no tracebacks/timeouts) → 0.
- `oracle_verify_cli.py`, `oracle_verify_hash.py`, `oracle_verify_passwords.py` → exit 0.
- `git diff --check` clean; new test file is 15 passed in 0.25s.

## Blockers
- None.

## Next task
- No known defect. If continuing, one bounded task: encode the fast full-CLI hostile sweep (all 54 commands, seeded 2-3 option combos, ~5-20s) as a permanent regression test asserting exit codes, no tracebacks/timeouts, and valid JSON on exit 0 — the ad-hoc sweep is currently only in `/tmp` and the committed `test_cli_fuzz.py` covers just 6 of 54 commands. Then rerun the full gate.
- Residual design decision (not a bug, intentionally unchanged): `--out` with no input still exits 2 even when `--output-format json` is explicit, while stdout emits an empty report. If the next agent wants consistency, decide and document whether `--out` should write the empty structured report, then update `test_out_with_no_input_is_usage_error` and the full gate. Do not change it speculatively.
- Known intentional limitations, unchanged and out of scope: `oracle`/`postgresql` empty-target handling (exit 0, in-band error per the documented README contract); `PBKDF2+NTLM` unsupported; `ethscan/cli.py:4318`-era defensive guard out of scope (line numbers shift).
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits); leave changes in the working tree.