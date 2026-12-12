# Next Task

## Current State
Repository fully green and independently re-verified (Sat Dec 12 2026):
- `pytest -q` (under branch coverage) → 70227 passed, 147 skipped, 0 failed; coverage TOTAL 100% (16458 stmts, 6254 branches)
- `mypy ethscan/ tests/` → Success: no issues in 375 source files
- `ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `check_readme.py` → 54 commands, 0 drift both directions
- Working tree clean apart from this session's 4 intended files (+ handoff docs); no TODO/FIXME/XXX/HACK in `ethscan/`; every real module has a matching test file.

## Completed this session
- Reproduced (generic nested-subfield formatter sweep, 55,980 calls → 22 crashes) and fixed two nested-container defects: `ethscan/netbios.py` non-dict per-name `flags` crashed Markdown/CSV formatters (`AttributeError`); `ethscan/smb.py` Markdown crashed on scalar `smb2.negotiate_contexts` (`TypeError`). Fixes mirror the already-guarded sibling normalizers; +22 regression tests in the existing hostile-sweep files. Post-fix sweep: 0 crashes; mutation check confirms the tests are non-vacuous. Valid-input output unchanged.

## Next task
None pending — no queued assignment remains and no reproduced gap is known. Per standing constraints, only start a new change with a reproduced concrete gap (input → wrong output or focused failing check) from a NEW angle first; do not re-probe closed sweeps (formatter top-level/nested hostile, numeric format-spec/timestamp, strict-JSON, mixed-key `sorted()`) unchanged. Do not batch snmp (explicit dotted-only contract). `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually.
