# Next task

## Precise next task
None blocking. Repository is fully green (verified at HEAD `02cd550`, working tree clean except the new untracked test file):
- `pytest -q` -> 50275 passed, 147 skipped, 0 failed (baseline 50267; +8 new ssh-parser property tests).
- `python -m mypy ethscan/ tests/` -> Success: no issues found in 317 source files.
- `python -m ruff check ethscan/ tests/ check_readme.py` -> All checks passed.
- `python3 check_readme.py` -> 54 commands, 0 drift both directions; exit 0.
- `coverage run --branch --source=ethscan -m pytest -q` -> TOTAL 100% (16313 stmts, 6184 branches, 0 missing).

## Current verified state
- This session added `tests/test_ssh_parser_property.py` (test-only, no production change): property tests for `ssh._parse_ssh_banner`, `ssh._parse_kexinit`, `ssh._analyze_algorithms` against independent local oracles. Differential-fuzzed clean first (0 mismatches / 140k cases), mutation-checked (3 mutations each caught), full gate green.
- Working tree: only `tests/test_ssh_parser_property.py` untracked + handoff docs. Not committed (controller commits).

## Constraints
- Do not modify `.github/workflows/**` or commit manually.
- Do not alter the intentional in-band empty-target behavior of `oracle`/`postgresql` (out of scope per their documented contract).
- Do not add duplicate oracle/property files for already-covered helpers or repeat exhausted hostile-formatter sweeps (the `*_property.py` track is exhausted at 21 files; a NEW property file for a genuinely uncovered helper is the accepted way to add durable progress).
- `ethscan/cli.py` unreachable defensive guard remains intentionally out of scope.
- `ssl`/`tls` key_size/signature_algorithm are always None on Python 3.14 (stdlib limitation) — documented, out of scope.

## Approaches already tried / ruled out (this session)
- `ssh._parse_ssh_banner`/`_parse_kexinit`/`_analyze_algorithms` differential fuzz: correct, not a defect; now property-tested. `brute.py`/`cve.py`/`service._parse_banner_*`: clean/heuristic. No approach failed.

## Next task
None blocking. Repository fully green. If future work is needed, pick one bounded, high-value, verifiable improvement and reproduce it first — do not speculate or weaken safety controls. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error).