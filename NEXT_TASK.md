# Next task

## Status: Repository fully green; netbios pure-helper oracle added (no pending task)

No concrete prior assignment existed; the repo was green. Per the task instruction, I selected the last real oracle gap: `oracle_verify_netbios.py` covered only `_parse_nbns_response`, leaving the RFC 1001/1002 pure helpers (name encoding/decoding, qname, flags, NBSTAT RDATA) without independent verification. Added an independent oracle and regression tests; no production source change was needed (the helpers were already correct).

## Verification (this session, first-hand)

- `python oracle_verify_netbios_helpers.py` → 0 mismatches, exit 0 (~2.7 s).
- `python -m pytest tests/test_oracle_verify_netbios_helpers.py -q` → 4 passed.
- Mutation check: oracles detect missing upper-casing, a dropped `0x0800` conflict bit, and a dropped trailing MAC.
- Full gate: `python -m coverage run --branch --source=ethscan -m pytest -q` → **71904 passed, 147 skipped, 0 failed** (~308 s); TOTAL **100%** (16771 stmts, 6370 branches, 0 missing).
- `python -m mypy ethscan/ tests/` → clean (416 files).
- `python -m ruff check ethscan/ tests/ check_readme.py` → clean.
- `python3 check_readme.py` → 54 commands, 0 drift both directions, exit 0.
- sdist contains both new files; clean-venv sdist install + new tests → 4 passed; oracle exit 0.

## What changed

- `oracle_verify_netbios_helpers.py` (new) — independent RFC 1001/1002 oracles for `_encode_name_chars`, `_decode_name_chars`, `_encode_qname`, `_parse_name_flags`, `_parse_nbtstat_rdata`.
- `tests/test_oracle_verify_netbios_helpers.py` (new) — 4 gated tests, including negative mutation detection.
- `HANDOFF_NEXT.md` and `NEXT_TASK.md` updated with this session's evidence.

## Next task

- **None pending.** Repository fully green with 100% coverage (71904 passed). Resume only if a concrete issue is reported; reproduce it concretely before fixing (per reliability rules). Do not fabricate work or repeat verification-only sessions as progress. Optional bounded candidate only with a concrete reason: an independent oracle for the thin pure helpers in `fuzz`/`subdomains`/`resolve`/`trace` (previously probed, no independent gap) or for `ethscan.dns` formatters (hostile-swept but not independently oracle-verified); do not add oracles for already-covered behavior. Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits); preserve the out-of-scope `oracle`/`postgresql` empty-target in-band contract and the `ethscan/cli.py:4318` unreachable guard; preserve safety.