# Next task

## Status: session complete; repository green (verification-only; no source/test changes)

Independently re-confirmed the baseline before concluding anything:
- `python -m pytest -q` -> **71966 passed, 147 skipped, 0 failed** (matches HANDOFF_NEXT.md baseline of 71966).
- `python -m mypy ethscan/ tests/` -> clean (416 source files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> all passed.
- `python3 check_readme.py` -> 54 commands, 0 drift, exit 0.

## This session

No prior agent assignment with a concrete task existed (HANDOFF_NEXT/NEXT_TASK said "none pending; repo fully green"). Independently re-verified the true baseline rather than trusting the handoff. No source or test changes were made; working tree clean. Per reliability rules 5/6, no speculative work was fabricated on the green repo.

## Next task (for the next agent)

None pending. Repository fully green (71966 passed, 147 skipped, 0 failed; 100% branch coverage). Optional, non-blocking follow-up only if a future session wants it: automate the documented fresh-install runtime probe (temp venv + `pip install --no-deps <wheel>` + `ethscan --version` / `python -m ethscan --version` from outside the repo), but only if CI guarantees offline venv/ensurepip and the suite budget; it was manually verified and is not a defect. Otherwise resume only with a newly reproduced defect (focused failing check, fresh-install failure, or behavioral evidence vs documented contract). Apply the smallest safe fix, rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), preserve safety and 100% branch coverage.

Constraints: do not touch `.github/workflows/**`, the intentional `oracle`/`postgresql` empty-target contract, or the `ethscan/cli.py:4318` unreachable guard. Do not commit manually (controller commits). Preserve 100% branch coverage and the smallest reversible change.

## Gap scan (evidence, first-hand)

- `tests/test_packaging.py` now builds and inspects a real wheel offline, so a build that loses a module or `py.typed`, changes the entry point/metadata, or leaks tests/oracle scripts fails the suite.
- Every `ethscan/` module (excluding `__init__`, `__main__`, `main`) has a matching `tests/test_*.py` file and a matching root `oracle_verify_<module>.py` script; the only unmapped oracle script is the documented `netbios_helpers` shared parser oracle.
- CLI commands and README command bullets are in sync (54 each, both directions empty).
- No `TODO`/`FIXME`/`XXX`/`HACK` markers in `ethscan/`; no reproducible defect found.
