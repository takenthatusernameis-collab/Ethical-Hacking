# Next task — extend `disallow_any_generics` to tests/oracle scripts (batched)

## State
- HEAD `8cb4e74`; working tree dirty with 13 uncommitted files from the typing-gate work (see HANDOFF_NEXT.md). Do not commit manually.
- `ethscan/` is clean under `--disallow-any-generics` (60 files) and under the project gate (496 files).
- Residual with `--disallow-any-generics ethscan/ tests/ oracle_verify_*.py`: **120 errors in 47 files**, all annotation-only gaps outside `ethscan/` (mostly `tests/` and `oracle_verify_*.py`; the radix test/oracle files were already updated).

## Task
- Extend the existing `disallow_any_generics` enforcement to `tests/` and `oracle_verify_*.py` in small batches, one small file/batch per edit:
  1. Reproduce the exact errors for the batch with `python -m mypy --disallow-any-generics <files>`.
  2. Add missing type arguments (typically `dict[str, Any]`, `set[str]`, `list[Any]`, `tuple[str, ...]`, or a concrete union) without changing runtime behavior. If an oracle script mirrors an implementation, apply the equivalent annotation/cast there and re-run its oracle.
  3. Verify: `python -m mypy --disallow-any-generics <files>`, `python -m ruff check <files>`, focused pytest for the affected module, then the full gate (`coverage run --branch --source=ethscan -m pytest -q`, `coverage report`, full `mypy ethscan/ tests/ oracle_verify_*.py`, `ruff`, `check_readme.py`, `scripts/verify_oracles.sh`).
- Suggested first batch (smallest residual files; recompute the list first because counts shift as files are fixed). Do not enable the flag globally in one step; 120 errors/47 files is too large for one change.
- If a file needs a real behavioral fix rather than an annotation, stop and report it separately; do not bundle unrelated changes.

## Verification evidence for the current baseline
- Full pytest+coverage: 75387 passed, 147 skipped, 0 failed; coverage TOTAL 100% (17424/6694/0).
- Full mypy (project gate, 496 files): clean. `--disallow-any-generics ethscan/`: clean.
- ruff: all checks passed. `check_readme.py`: 54 commands, 0 drift.
- All 58 oracle scripts exit 0. Focused radix/module tests: 829 passed.
- `git diff --check` clean.

## Constraints / out of scope
- Do not modify `.github/workflows/**`; do not commit manually (controller commits); leave changes in the working tree.
- `oracle`/`postgresql` empty-target handling, `ethscan/cli.py:4318`, and PBKDF2+NTLM/NTLM-pepper behavior are intentional and out of scope unless a task explicitly changes them.
- Preserve safety controls and the smallest-reversible-change rule; record any failed approach with evidence before changing course.