# Next Task

## Current State
Fixed a CSV formula-injection bypass in the shared sanitizer funnel and updated all 11 oracle mirrors. Working tree has the changes uncommitted (controller commits): `ethscan/fileio.py`, `tests/test_fileio.py`, `tests/test_sanitize_csv_cell_property.py`, `oracle_verify_{brute,completion,config,fileio,geo,headers,recon,report,stale,tls,version}.py` (no `.github/workflows/**` touched).
Full gate verified as current-session evidence:
- `coverage run --branch --source=ethscan -m pytest -q` -> 70403 passed, 147 skipped, 0 failed (baseline 70401; +2 new tests; an initial run failed only the headers oracle mirror — 56 mismatches on `\x00`-leading corpus values — fixed by updating mirrors)
- TOTAL 100% coverage (16535 stmts, 6276 branches, 0 missing); `.coverage` deleted
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 377 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed (also clean on the 11 changed oracle files)
- `python3 check_readme.py` -> 54 CLI commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Reproduced pre-fix: 11/11 bypass shapes (`" =HYPERLINK(...)"`, `"  =1+1"`, `" \t=1+1"`, `" -cmd|..."`, `"\n=1+1"`, `"\nfoo"`, `"\x00=1+1"`, full-width `＝＋－＠` starts) passed `sanitize_csv_cell` verbatim and parsed back formula-ready from `format_dns_report_csv`.
- Fixed `ethscan/fileio.py:sanitize_csv_cell`: new `_FORMULA_TRIGGERS` adds LF, NUL, and full-width `＝＋－＠` to `(=, +, -, @, TAB, CR)`; leading ASCII spaces are looked past (`lstrip(" ")` only — TAB/CR/LF stay triggers) before the check; purely-numeric exemption (`float()` oracle) preserved.
- Tests: extended trigger/numeric assertions and property oracles in `tests/test_fileio.py`; new leading-space tests in both `tests/test_fileio.py` and `tests/test_sanitize_csv_cell_property.py`. Mutation (lstrip removed) → 2 focused failures; restored → 46 passed. (Caution: same-second same-size mutation restore can leave a stale `.pyc` — clear `ethscan/__pycache__/fileio*.pyc`.)
- Mirrors: updated `_sanitize_csv_cell` in 11 `oracle_verify_*.py` files; all 11 plus `oracle_verify_oracle.py` pass individually.
- Deliberately NOT added (probed, no authoritative basis): `|`/`%`-leading cells, non-ASCII-space whitespace before a trigger. Bytes cells are already safe.

## Next task
- Reproduce first, then decide: `--workers` clamping is inconsistent (code-spotted this session, not yet reproduced). Nine modules clamp library-side to 512 (brute, dnsbrute, s3, scanner, service, stale, subdomains, subtake, tls) and `scan`/`report` CLI cap at 512, but other CLI `--workers` options are `IntRange(min=1)` unbounded and `ethscan/fuzz.py:169`, `ethscan/dns.py:183`, `ethscan/osdetect.py:444` pass the value straight to `ThreadPoolExecutor`. Probe by patching `ThreadPoolExecutor` (record requested `max_workers`; do NOT spawn real huge pools) via `run_*`/CLI with `workers=10**9`, and assess reachability given each command's task count (small for dns/osdetect, wordlist-sized for fuzz). If reachable unbounded, apply the established per-module clamp one module at a time with unit + CLI tests; if bounded everywhere by task count, record as ruled out with that evidence — do not change speculatively.
- Then re-run focused checks and the full gate (`coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, `mypy ethscan/ tests/`, `ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py`, `python3 check_readme.py`, `git diff --check`; baseline to hold or grow: 70403 passed / 147 skipped, TOTAL 100% 16535/6276, mypy 377 files, 54 README commands). Delete transient `.coverage` afterwards. Do not repeat unchanged the probes ruled out in HANDOFF_NEXT.md (incl. this session's `|`/`%`/non-ASCII-space CSV shapes). Do not modify `.github/workflows/**`, do not commit manually (controller commits), and leave `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard out of scope unless a task explicitly asks. Do not speculate or weaken safety controls.
