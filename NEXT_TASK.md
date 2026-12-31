# Next task — none pending (oracle_verify_cli.py CIDR work already committed)

## State
- HEAD `aaea4eb` (== `origin/main`); working tree clean; nothing uncommitted.
- Baseline green: full pytest **78068 passed, 148 skipped, 0 failed**; coverage **100%** (17627 stmts / 6788 branches / 0 missing); mypy **499 files clean**; ruff clean; check_readme **54/54**; oracle sweep **58/58 SWEEP_DONE** (`oracle_verify_cli.py`: validators incl. `_check_ip`, `_check_cidr`, `_check_cidrs`, 0 mismatches).
- The prior handoff's assigned task — extend `oracle_verify_cli.py` with independent oracles for the `_check_cidr`/`_check_cidrs` CLI wrappers, wire into `checks`/`main` + docstring, cover bare IPs/host-bit CIDRs/out-of-range/invalid tokens/mixed-family/`/128` shape, add CLI-level scoped-IPv6 `--contains` regression cases, rerun the full gate — is **already complete** (committed in `4c5a09d` and `aaea4eb`; verified this session).

## Next task
**None pending.** The repo is fully green with no demonstrated gap. Resume only if a concrete issue is reported; reproduce it concretely first (focused failing check, fresh-install failure, or behavioral evidence vs documented contract), apply the smallest safe fix for one module at a time, mirror any affected `oracle_verify_*.py`, add unit (+CLI if reachable) tests, rerun focused then the full gate (pytest/coverage/mypy/ruff/check_readme), preserve safety. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py:4318` remain intentionally out of scope. Do not modify `.github/workflows/**`. Do not commit manually (controller commits).
