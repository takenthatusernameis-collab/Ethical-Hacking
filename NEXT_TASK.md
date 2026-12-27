# Next task — none pending; full gate green after empty `--check` fix and coverage repair

## State
- HEAD `9353a5e` == origin/main; working tree modifies 4 files, uncommitted (controller commits): `ethscan/cli.py`, `ethscan/smtp.py`, `ethscan/ssh.py`, `tests/test_cli.py`.
- Fixed `hash --check=` (empty digest) silently hashing by switching to `check_digest is not None`; added 2 regression tests in `tests/test_cli.py` (both fail pre-fix).
- Repaired the coverage-gate regression introduced by 9353a5e: its `_SocketLike` Protocol stubs left 8 uncovered statements (TOTAL 99%, failing `fail_under=100`). Added `# pragma: no cover` to those 8 type-only stub lines; no behavior change.
- Verified first-hand: full coverage suite 75321 passed / 147 skipped / 0 failed (~9m21s); coverage TOTAL 17326 stmts, 6648 branches, 0 missing, 100%; mypy clean (493 files); ruff clean; check_readme 54 commands, no drift; all 58 oracles exit 0; `git diff --check` clean.

## Task
- None pending. Optional next (only on a concrete reported issue): one test file at a time toward `disallow_untyped_defs` (4360 errors / 145 files) — low value, never enable globally — or reproduce and fix a reported CLI edge case. Do not re-probe unchanged paths.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
- Do not fabricate work or repeat verification-only sessions as progress.

## Approaches already tried / ruled out
- Verification-only repetition on a green repo avoided beyond the single full re-verification after the coverage regression; re-probing closed paths unchanged rejected. The empty `--check` and coverage regressions were real and fixed.