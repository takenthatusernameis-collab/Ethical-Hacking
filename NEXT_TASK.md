# Next task — incremental `disallow_untyped_defs` migration for `tests/` (one file at a time)

## State
- HEAD `dd4e1ea` == origin/main; working tree has ONE uncommitted change (NOT committed — controller commits): `tests/test_trace.py` (1 insertion, 1 deletion).
- Verified: `pytest -q` → 75321 passed, 147 skipped, 0 failed; mypy clean (435 source files, strict: `check_untyped_defs`, `strict_equality`, `disallow_untyped_defs` override for `ethscan.*`); ruff clean; check_readme 54 commands, 0 drift; all 58 `oracle_verify_*.py` exit 0.
- `tests/test_trace.py:660` annotated `mock_getaddr`/`mock_probe` as `: MagicMock` under `--disallow-untyped-defs` (was 1 error, now clean). Annotation-only; no behavior change.
- Audited and ruled out: exhaustive closed angles (see HANDOFF_NEXT.md); no gap reproduced.

## Task
- Continue the incremental `disallow_untyped_defs` migration for `tests/` one file at a time. Reproduce each target first: `python -m mypy --disallow-untyped-defs tests/<file>`. Smallest remaining files carry 1 error each (e.g. `tests/test_bare_ipv6_target_parsing.py`, `tests/test_dnssec_response_property.py`, `tests/test_file_content_sweep.py`, `tests/test_file_option_sweep.py`, `tests/test_finite_timeout_options.py`, `tests/test_ipv6_transport_e2e.py`, `tests/test_ipv6_transport_e2e_modules.py`, `tests/test_nmap_branch_gaps.py`, `tests/test_option_sweep.py`, `tests/test_oracle_verify_target.py`, `tests/test_postgresql_branch_gaps.py`, `tests/test_smb_branch_gaps.py`, `tests/test_ssh_extra.py`, `tests/test_vuln_finding_property.py`). Fix minimally (annotations only), then re-run focused + full gate (pytest/coverage/mypy/ruff/check_readme).
- If no concrete issue is reported: none pending. Resume only if a concrete issue is reported; reproduce it concretely before fixing.

## Constraints / known limitations
- `oracle`/`postgresql` empty-target in-band exit 0 is intentional/out of scope; `ethscan/cli.py:4318` unreachable guard documented.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits). Never enable `disallow_untyped_defs` globally in one step (4407 errors / 167 files — too large for one bounded change).

## Approaches already tried / ruled out
- Verification-only repetition on a green repo avoided beyond the single confirmation run; re-probing closed paths unchanged rejected.
