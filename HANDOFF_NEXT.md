# Handoff — empty `--check` fixed; coverage-gate regression from 9353a5e repaired; full gate green

- HEAD `8e9ae9c` (controller commit: hash --check empty fix, Protocol-stub pragma repair, handoff reconciliation). Working tree clean.
- Changes this session: None (verification/gap-probing). Reconciled handoff docs to true HEAD.
- Audited (ruled out): explicit-empty `--salt`/`--pepper` in `hash` (empty treated as absent per oracle contract; honoring empty would break 224 `oracle_verify_hash.py` cases). Empty `--check` remains the only explicit-empty option that enables a mode."
- Verified first-hand (2026-12-27, Python 3.14.4):
  - `python -m coverage run --branch --source=ethscan -m pytest -q` + `coverage report` -> 75321 passed, 147 skipped, 0 failed (~9m21s); TOTAL 17326 stmts, 6648 branches, 0 missing, 100%, EXIT:0.
  - `python -m mypy ethscan/ tests/ oracle_verify_*.py` -> Success, no issues in 493 files.
  - `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
  - `python3 check_readme.py` -> 54 commands, no drift, exit 0.
  - `bash scripts/verify_oracles.sh` -> all 58 oracles exit 0, SWEEP_DONE.
  - Focused: `pytest tests/test_cli.py -k hash_check` -> 21 passed; `mypy`/`ruff` on changed files clean; `git diff --check` clean.
- Remaining / known limitations (unchanged, intentionally out of scope): `oracle`/`postgresql` empty-target in-band exit 0 per contract; `ethscan/cli.py:4318` unreachable defensive guard. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Next task: None pending; repo fully green with the full gate restored. Optional forward work (only if a concrete issue is reported): one test file at a time toward `disallow_untyped_defs` (4360 errors / 145 files) — low value, never enable globally; or continue explicit-empty-option auditing (only `hash` was found; `radix`/`cidr`/`validate`/`--file`/`--out` error or behave defensibly, and `dns --server=` falling back to the default resolver is a defensible interpretation of an explicitly empty optional value). Resume only on a concrete reported issue; reproduce it before fixing, smallest reversible change, mirror oracle coverage, rerun the full gate.
- Approaches already tried / ruled out: verification-only repetition on a green repo avoided beyond the one full re-verification needed after the coverage regression; re-probing closed paths unchanged rejected. The empty `--check` bug and the Protocol-stub coverage regression were real, not false positives.