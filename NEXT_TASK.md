# Next Task

## Current State
Repository fully green (baseline plus one test-only change):
- `python3 -m coverage run --branch --source=ethscan -m pytest -q` -> 70341 passed, 147 skipped, 0 failed
- TOTAL 100% coverage (16522 stmts, 6272 branches, 0 missing)
- `python3 -m mypy ethscan/ tests/` -> Success: no issues in 375 source files
- `python3 -m ruff check ethscan/ tests/ check_readme.py oracle_verify_oracle.py` -> All checks passed
- `python3 check_readme.py` -> 54 commands, 0 drift both directions
- `git diff --check` clean

## Completed this session
- Re-verified the prior agent's task: `ethscan/mac.py:_normalize_target` strips a bare `host:suffix` to the host part (`"host"`/`"example.com"`), matching the `normalize_host`-based family; MAC forms, `MAC:port`, IPv6 literals, and bracketed IPv6:port preserved. The mac unit + CLI regression tests pass.
- Strengthened `tests/test_hash_md4_property.py::test_rol32_masks_to_32_bits` to assert `result == _oracle_rol32(value, shift)` for every value/shift (0..31), locking the rotation/masking contract against the file's independent oracle.

## Next task
Remove the provably no-op range asserts that immediately follow a stronger equality assertion: `tests/test_target.py` (unicode-digits loop: `assert 0 <= result <= 65535` after `assert result == expected_value`) and `tests/test_ping_icmp_property.py::test_checksum_matches_reference_over_random_bytes` (`assert 0 <= result <= 0xFFFF` after `assert result == _ref_checksum(data)`). Then rerun the focused files plus the full gate. Constraints: test-only, no production change, no README impact, do not modify `.github/workflows/**`, do not commit manually (controller commits).
