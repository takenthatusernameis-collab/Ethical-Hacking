## Next Task

None pending. Repository fully green. The `config` command's `output_fmt` default handling (the `fmt` analogue) is already complete and verified. All tests pass: 1241 passed, 3 skipped in focused run; mypy/ruff/check_readme clean; 100% coverage maintained.

If future work is needed, pick one bounded, verifiable improvement and reproduce the gap first — do not speculate or weaken safety controls. `oracle`/`postgresql` empty-target handling remains intentionally out of scope per their documented contract (exit 0, in-band error). `ethscan/cli.py:4318` unreachable defensive guard remains a documented known limitation. Do not modify `.github/workflows/**`. Do not commit manually.

Last change (this session): verified the prior handoff's "next task" was already implemented. No source or test changes made.

(End of file - total 12 lines)