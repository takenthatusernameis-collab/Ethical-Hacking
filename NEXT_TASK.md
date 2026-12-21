# Next task

## Status: Complete (Mon Dec 21 2026) - deterministic result ordering in subdomains/subtake

### What changed

A real defect was found by auditing concurrent result collection: `subdomains.run_subdomains` and `subtake.run_subtake` appended per-depth/vulnerable results in thread-completion order, so JSON/Markdown report ordering varied run-to-run when workers completed out of order. CSV was already stable (it uses the sorted `all_results`).

- `ethscan/subdomains.py`: `_enumerate_depth` sorts by hostname before returning; recursive base domains and each depth's `depth_results` are sorted before `per_depth`; top-level `resolved` is sorted by hostname.
- `ethscan/subtake.py`: `vulnerable` is sorted by hostname before return (`all_results` was already sorted; CSV already used `all_results`).
- 3 regression tests, all failing with the source changes stashed and passing with them:
  - `tests/test_subdomains.py::test_run_subdomains_results_sorted_when_threads_complete_out_of_order`
  - `tests/test_subdomains.py::test_run_subdomains_recursive_results_sorted_when_threads_complete_out_of_order`
  - `tests/test_subtake.py::test_run_subtake_vulnerable_sorted_when_threads_complete_out_of_order`
  - The tests use `threading.Event`/`threading.Timer` to force fast-completion-before-slow completion deterministically.

### What was actually verified (first-hand)

- Focused: `tests/test_subdomains.py tests/test_subtake.py` -> 134 passed (131 baseline + 3 new).
- Mutation check: stashed only the two source files, ran the 3 new tests -> 3 failed; restored via `git stash pop`.
- Full suite with branch coverage on 3.14: **71995 passed, 147 skipped, 0 failed** (313.47s); TOTAL **100%** (16824 stmts, 6394 branches, 0 missing).
- Full suite plain in matrix venvs: 3.10 **71986/156/0** (446.02s), 3.11 **71991/151/0** (344.20s), 3.12 **71991/151/0** (331.41s), 3.13 **71991/151/0** (323.71s). All exit 0. The +3 vs the prior matrix is exactly the new tests; skip counts are version-specific and unchanged.
- `python -m mypy ethscan/ tests/` -> clean (417 source files); `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed; `python3 check_readme.py` -> 54 commands, 0 drift; `git diff --check` clean.
- `python oracle_verify_subdomains.py` -> 7155 checks, exit 0; `python oracle_verify_subtake.py` -> exit 0.
- Diff (uncommitted; controller commits): `ethscan/subdomains.py`, `ethscan/subtake.py`, `tests/test_subdomains.py`, `tests/test_subtake.py` (172 insertions, 2 deletions).

### What remains unresolved

- Nothing from the assigned task. No failing check and no reproducible defect beyond the ordering bug now fixed and covered.
- The pre-expansion snapshot suite (~181 failures) remains triaged as intentional/outdated/mock/environment artifacts, not a gate; do not chase it.

### Next task (for the next agent)

None pending. The repository is green on Python 3.10–3.14, with 100% branch coverage on 3.14. Resume only on a concrete issue; reproduce it concretely before fixing. Do not re-run verification-only sessions as progress, and do not re-probe the closed angles below. The fix is committed only when the controller commits the four code/test files (plus this task doc).

### Approaches that failed / do not repeat

- None specific to this task. Prior closed angles stand (formatter/assessor/CLI hostile sweeps, parser fixed-length/NUL audit, thin pure-helper oracles, completion install, MySQL HandshakeV10 part-2, FTP/SMTP CSV data loss). Do not re-probe unchanged.
- Do not "fix" the pre-expansion snapshot failures; they are not the current contract.

### Constraints honored

- Did not touch `.github/workflows/**`.
- Did not touch the intentional `oracle`/`postgresql` empty-target in-band contract or the documented `cli.py` unreachable-guard limitation.
- Did not weaken coverage/skips or safety controls; added only deterministic ordering fixes and regression tests.
- Did not commit manually (controller commits).