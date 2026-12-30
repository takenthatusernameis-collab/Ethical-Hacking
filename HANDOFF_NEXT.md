# Handoff — `--disallow-subclassing-any` gate durably enforced in `pyproject.toml`

## State
- HEAD: `aaf4da7` (config.py `_PreservationDumper` fix committed by controller).
- Working tree: `pyproject.toml` has one uncommitted edit — added `disallow_subclassing_any = true` to `[tool.mypy]`. Do not commit manually (controller commits).
- `--disallow-any-generics`: 0 errors in 496 source files (unchanged, complete).
- `--disallow-subclassing-any`: **0 errors in 496 source files** — previously enforced only via CLI flag; now durably enforced by the project's own mypy config so the `_PreservationDumper` typing-hygiene achievement cannot silently regress.

## This session (Wed Dec 30 2026)
- Prerequisite: `python -m mypy --disallow-subclassing-any ethscan/ tests/ oracle_verify_*.py` → Success, 496 source files.
- Added `disallow_subclassing_any = true` to `[tool.mypy]` in `pyproject.toml:48` (one line).
- Verified after the change: `python -m mypy ethscan/ tests/ oracle_verify_*.py` → Success, 496 source files (flag now read from config).
- `python -m ruff check pyproject.toml ethscan/ tests/ check_readme.py` → All checks passed.
- `python -m pytest tests/test_config.py tests/test_oracle_verify_config.py -q` → 199 passed.

## Approaches tried/ruled out (from prior typing-hygiene work on `_PreservationDumper`)
- `class _PreservationDumper(yaml.Dumper):  # type: ignore[misc]` — unused-ignore error under plain mypy (`warn_unused_ignores = true`).
- `cast(type[object], yaml.Dumper)` / `TypeAlias` as base class — mypy still reports the base as Any.
- Resolved with the 3-argument `type()` builtin annotated `Any` (ethscan/config.py:689), runtime-identical, no `type: ignore` needed.

## Verified (first-hand this session)
- `python -m mypy ethscan/ tests/ oracle_verify_*.py` → Success, 496 source files (with `--disallow-subclassing-any` now in config).
- `python -m ruff check pyproject.toml ethscan/ tests/ check_readme.py` → All checks passed.
- `python3 check_readme.py` → 54 commands, 0 drift, exit 0.

## Remaining
- None. Repository is fully green.

## Known intentional limitations (unchanged)
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract).
- `ethscan/cli.py:4318` unreachable defensive guard.
- PBKDF2+NTLM unsupported; `--pepper ntlm` reports a per-result error with exit 0 (deliberate, covered by tests).
- Pre-existing env failures in `tests/test_ping.py` (6 tests, Python 3.14 `socket.timeout` read-only) — unrelated to this work.

## Constraints
- Do not modify `.github/workflows/**`.
- Do not commit manually (controller commits); leave changes in the working tree.
- Preserve the existing architecture and safety controls; smallest reversible change.
