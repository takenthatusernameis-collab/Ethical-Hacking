## Next Task

**No evidenced defect — repository fully green at HEAD `897faf6` (working tree has one new untracked test: `tests/test_s3_bucket_candidates_property.py`, 26 tests).**

This session (Wed Dec 16 2026):
- Executed the prior lead (second `completion bash --install` with a different `--prog-name` falsely reporting overwrite): already implemented at `ethscan/completion.py:304-306,342-351` and covered by `tests/test_completion.py:682`. Behavior confirmed: second install with `myprog` regenerates + says so (`script_updated: true`); third identical install does not (`false`). No source change.
- Closed a real verification gap: added `tests/test_s3_bucket_candidates_property.py` (26 tests) with a from-scratch oracle for `s3._build_bucket_candidates`, which previously had only fixed examples. Pre-add differential probe: 20,000 randomized cases vs oracle → 0 mismatches.
- Probed a 13-scenario `config --validate` format matrix (`defaults.format`/`output_fmt`, `commands.config.format`/`output_fmt`, both bogus, valid/null, with/without explicit flags): all consistent (bogus → exit 1 + warning; valid/null → exit 0). No defect.

### Verification
- `pytest tests/test_s3_bucket_candidates_property.py -q` → 26 passed; `tests/test_s3_bucket_candidates_property.py tests/test_s3.py` → 101 passed.
- Full gate: `coverage run --branch --source=ethscan -m pytest -q` → **71544 passed, 147 skipped, 0 failed**; **TOTAL 100%** (16757 stmts, 6358 branches, 0 missing).
- `mypy ethscan/ tests/` → Success (381 files); `ruff check ethscan/ tests/ check_readme.py` clean; `check_readme.py` 54/54, 0 drift; `git diff --check` clean.

### Constraints honored
- No `ethscan/` source changes; only a new test + handoff docs; not committed (controller commits). Working tree otherwise clean.
- Do not modify `.github/workflows/**`. `oracle`/`postgresql` empty-target handling and the `cli.py:4585` unreachable defensive guard remain intentionally out of scope. Do not re-probe the completion `--prog-name` behavior unchanged.

### Next task
- **Add an independent-oracle property test for `fuzz._normalize_base_url`** (trivial explicit coverage for `_join_url`). Only fixed tests exist; the fuzz property tests cover `_is_finding_status`/`run_fuzz`, not the URL normalizer. Reimplement the documented normalization independently with `urllib.parse` (default `https`, strip userinfo, preserve host/port, reject unusable host/port) over a deterministic offline matrix (bare host, scheme, uppercase, userinfo, port, path, IPv6 literal, invalid host/port), asserting outputs and error types. Mirror the s3 candidates test style; change source only on a real oracle divergence. Rerun focused then full gate (pytest/coverage/mypy/ruff/check_readme).
