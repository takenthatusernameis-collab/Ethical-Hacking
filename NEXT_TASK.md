# Next task

## Status (Thu Dec 10 2026 — DNS combined-process slowdown fixed; all gates green)
- Fixed the cumulative in-process slowdown in `pytest tests/test_dns*.py` (was >150s at 51%, now ~28s for 859 tests).
- Root cause: `tests/test_dnsbrute.py` injected a fake `dns` package via `monkeypatch.setitem`/`delitem`, but the fixture undid the `delitem` *after* the test, leaving fake modules in `sys.modules`. This polluted `ethscan.dnsbrute` state for `test_dnsbrute_nameservers_property.py`, causing `DNS_AVAILABLE=True` with a broken fake `dns` module and thread-pool exhaustion.
- Fixes applied:
  1. `tests/test_dnsbrute.py`: `_install_fake_dns`/`_restore_dnsbrute` now use direct `sys.modules` writes/pops (no `monkeypatch` recording). Three other tests updated similarly.
  2. `tests/test_dnsbrute_nameservers_property.py`: import module (`dnsbrute_mod`) not function; property test uses `subdomains=["www"], max_workers=1` to avoid 185k thread-pool tasks.
- Verified: `pytest tests/test_dns*.py -q` 859 passed/4 skipped in 28.40s; `tests/test_cli.py` 1140 passed; `mypy ethscan/ tests/` Success; `ruff` clean; `check_readme.py` 54/54; 36 oracle verifications pass (zero mismatches).

## Precise next task
- No remaining tasks for this session. The repository is fully green. The controller will handle any subsequent activations.
