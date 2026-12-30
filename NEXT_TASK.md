# Next task — none pending (typing-gate extension COMPLETE)

## State
- HEAD `9a7d040`; working tree dirty with uncommitted typing-gate edits (see HANDOFF_NEXT.md). Do not commit manually.
- `--disallow-any-generics` is now enforced across `ethscan/`, `tests/`, and `oracle_verify_*.py`: **0 errors in 496 source files**.
- Full gate verified green: 75387 passed / 147 skipped / 0 failed; coverage TOTAL 100%; mypy/ruff/check_readme/verify_oracles all clean.

## Task
- **Completed:** Extended `disallow_any_generics` enforcement to `tests/` and `oracle_verify_*.py` in three annotation-only batches. No residual errors remain. No further action required on this line.

## Optional follow-up (only if explicitly requested)
- `--disallow-subclassing-any`: 1 error (`ethscan/config.py:678` `_PreservationDumper(yaml.Dumper)`; PyYAML exposes `Dumper` as `Any`). Fix only with a justified typed cast/ignore; otherwise leave it.

## Constraints / out of scope
- Do not modify `.github/workflows/**`; do not commit manually (controller commits); leave changes in the working tree.
- `oracle`/`postgresql` empty-target handling, `ethscan/cli.py:4318`, and PBKDF2+NTLM/NTLM-pepper behavior are intentional and out of scope unless a task explicitly changes them.
- Pre-existing `tests/test_ping.py` env failures (Python 3.14 `socket.timeout`) are unrelated to this typing work.
