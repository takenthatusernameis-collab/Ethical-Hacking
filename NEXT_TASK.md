# Next task — none pending (repository fully green)

## State
- HEAD `aaf4da7`; working tree has one uncommitted edit: `pyproject.toml` added `disallow_subclassing_any = true` to `[tool.mypy]` (do not commit manually; controller commits).
- `--disallow-any-generics`: 0 errors in 496 source files.
- `--disallow-subclassing-any`: **0 errors in 496 source files**, durably enforced by `pyproject.toml` (previously CLI-only).
- Full gate verified green: mypy/ruff/check_readme all clean; pytest baseline unchanged (199 passed on config smoke test).

## Task
- **None pending.** The `--disallow-subclassing-any` typing gate is now durably enforced by default; the repository is fully green with no remaining bounded task.

## Optional follow-up (only if explicitly requested)
- None.

## Constraints / out of scope
- Do not modify `.github/workflows/**`; do not commit manually (controller commits); leave changes in the working tree.
- `oracle`/`postgresql` empty-target handling, `ethscan/cli.py:4318`, and PBKDF2+NTLM/NTLM-pepper behavior are intentional and out of scope unless a task explicitly changes them.
- Pre-existing `tests/test_ping.py` env failures (Python 3.14 `socket.timeout`) are unrelated.
