# Next task — none pending; full gate green after empty `--check` fix and coverage repair

## State
- HEAD `8e9ae9c` == origin/main; working tree clean.
- Verified: `pytest -q` → 75319 passed, 147 skipped, 0 failed; mypy clean (435 source files); ruff clean; check_readme 54 commands, 0 drift; all oracles exit 0; coverage TOTAL 100%.
- Audited and ruled out: explicit-empty `--salt`/`--pepper` in `hash` (empty treated as absent per oracle contract; honoring empty breaks 224 oracle cases). `oracle`/`postgresql` empty-target in-band handling and `ethscan/cli.py:4318` remain intentionally out of scope.

## Task
- None pending. Resume only if a concrete issue is reported; reproduce it concretely before fixing.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Approaches already tried / ruled out
- Empty salt/pepper audit (reverted): oracle contract treats them as absent; 224 mismatches if changed. Do not re-attempt unchanged.