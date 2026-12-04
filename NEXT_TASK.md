# Next task

## This session (Fri Dec 04 2026 — typing-hygiene pass, `tests/test_oracle.py`)

### What changed
- Continued the per-file `-> None` return-annotation pass the previous agent started on `tests/test_nmap.py` (commit `2863446`).
- `tests/test_oracle.py`: added `-> None` to all **139** previously-untyped `test_*` functions (test-only; no logic/behavior change). Diff is exactly 139 insertions / 139 deletions.
- Why: mypy (non-strict) skips bodies of untyped test functions; `-> None` enables checking. Measured 0 mypy errors surfaced — bodies already clean; zero-risk, durable.
- No `ethscan/` source changes. No new tests. Fully reversible.

### Verified first-hand
- `pytest -q` → 62559 passed, 147 skipped, 0 failed.
- `mypy ethscan/ tests/` → Success, 364 files.
- `ruff check ethscan/ tests/ check_readme.py` → All passed.
- `check_readme.py` → 54/54, exit 0.
- coverage → TOTAL 100% (16315 stmts, 6186 branches, 0 missing).

### Constraints
- Do not modify .github/workflows/*. Do not commit manually (controller stages/commits).
- Do not alter intentional in-band empty-target behavior of oracle/postgresql.
- Keep the change mechanical: only add `-> None` to untyped `test_*` funcs; do not change test logic.
- Do not fabricate work or repeat a verification-only session as progress.

### Precise next task
Continue the same mechanical `-> None` pass on the next-largest file: **`tests/test_redis.py` (121 untyped `test_*` funcs)**. Method (proven this session): AST script that, for each `test_*` FunctionDef with no param annotations and no return annotation, inserts ` -> None` before the signature colon on the `def` line; then `python -m mypy tests/test_redis.py`, `ruff check`, `pytest tests/test_redis.py -q`, and the full gate. If mypy surfaces real errors, fix them minimally (latent bugs — high value); if 0, keep annotations and move on.

Remaining untyped `test_*` counts (re-audit with the AST script first): test_redis 121, test_mysql 92, test_dnssec 92, test_mssql 90, test_memcached 70, test_postgresql 59, test_trace 51, test_stale 48, test_mongodb 43, test_radix 28, test_ssl 27, test_headers 23, test_version 22, plus smaller tails. ~865 remain across 34 files.