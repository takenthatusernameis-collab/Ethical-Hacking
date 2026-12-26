# Next task — close the standalone `oracle_verify_target.py` silent-pass hole (check_port oracle guard)

## Why

The pytest oracle regression (`tests/test_oracle_verify_target.py:1229`) is done and green. But the shipped checker `oracle_verify_target.py` still silently passes when the oracle type guard is dropped: `verify_check_port()` (`:944-971`) maps BOTH sides' `TargetSpecError` to `None` (`:957-958`, `:965-966`), and `generate_hostile_ports()` includes `None`, `1.5`, `b"80"` (`:503-504`) with no direct oracle-raises assertion. Proven: monkeypatching `oracle_check_port` to return `None` for non-numeric inputs makes `verify_check_port()` return 0 mismatches.

## Task

Add `verify_oracle_check_port_type_guard()` to `oracle_verify_target.py` asserting `oracle_check_port(port)` RAISES `TargetSpecError` with `f"Invalid port {port!r}"` for `None`, `1.5`, `b"80"`, `object()` (mirror the pytest test at `tests/test_oracle_verify_target.py:1229`). Hook it into `main()` after the `verify_check_port()` block (`:1196-1202`), extending `all_mismatches`/FAIL-OK like the other blocks (`:1252-1258` pattern).

## Verify

1. `python oracle_verify_target.py` → exit 0, all OK.
2. MUTATION PROOF: temporarily drop the oracle guard (or monkeypatch `oracle_check_port` to return `None` for non-numeric) → must exit NON-zero with mismatches; restore. Proves the regression catches the hole.
3. `pytest -q` → 0 failed; `mypy ethscan/ tests/` clean; `ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` passed; `check_readme.py` 0 drift; coverage stays 100% (new lines outside `source=["ethscan"]` — confirm).

Optional: a pytest subprocess test asserting the standalone exits 0, to automate it (measure runtime first).

Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); keep ruff-clean and the standalone exit contract (0 OK / 1 mismatch); leave the tree with only intended changes.

(End of file)