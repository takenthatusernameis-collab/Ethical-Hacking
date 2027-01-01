# Next task — none pending (full matrix and sdist matrix current at HEAD 5d07c72; code 0272da7)

## Status
- True HEAD `5d07c72` (docs-only on `0272da7`). Full in-repo matrix 3.10–3.15 at `0272da7` green with 100% branch coverage (17642/6796/0) and 0 failures; pristine 3.10 sdist closed (78068/153/0); pristine 3.15 sdist now closed at `5d07c72` (78073/148/0, 605.65s, 100% coverage).
- Quick gates clean: mypy 499 files, ruff all checks, `check_readme.py` 54/54 no drift, `git diff --check` clean; oracle sweep 58/58 under 3.14/3.15.
- No `ethscan/` or test changes this session; only handoff/docs edits (uncommitted; controller commits).

## Remaining out of scope / optional
- No optional evidence gap remains. Documented intentional limitations: `config --validate` missing-base ambiguity, `oracle`/`postgresql` empty-target in-band exit 0, `ethscan/cli.py:4318`, PBKDF2+NTLM unsupported.

## If future work is needed
- Pick a single bounded, high-value, reproducible improvement; reproduce it first; apply the smallest reversible change; mirror affected `oracle_verify_*.py`; add unit (+CLI if reachable) tests; rerun focused then full gate on affected interpreters. Do not fabricate work, repeat verification-only sessions, or weaken safety controls. Do not commit manually (controller commits); leave handoff/docs edits uncommitted. Do not modify `.github/workflows/**`; do not add coverage pragmas/exemptions to force 100%.
