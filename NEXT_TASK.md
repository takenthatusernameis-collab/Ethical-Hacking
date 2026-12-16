## Next Task

**Bounded verification: full test suite from the extracted sdist at HEAD (includes the uninstall byte-preservation fix).**

Context: fixed and fully gated in-repo this session — `uninstall_completion` now filters the RC at the byte level (preserves CRLF/LF/CR and non-UTF-8 bytes; rewrites only when a source line is removed). +3 tests in `tests/test_completion.py`; 154 completion tests pass; `ethscan/completion.py` 100% branch; full gate 71518 passed / 147 skipped / 0 failed, coverage 100% (16757 stmts, 6358 branches), mypy/ruff/check_readme clean.

Why: the previous sdist full-suite run predates this fix; confirm the new tests ship in the sdist and pass standalone, and that no shipped-file gap appears.

Steps:
1. Build an sdist from a `/tmp` copy (exclude `.git`, caches, egg-info, `.coverage`) via the declared `setuptools.build_meta` backend (throwaway venv with `build`; `python -m build` absent — use `pip wheel`/`setuptools` directly if needed).
2. Extract to a fresh `/tmp` dir (no `.git`), clean venv with pytest/coverage + click/PyYAML/dnspython; ethscan resolving to the extracted tree (`pythonpath=["."]`).
3. Run the FULL suite from the extracted tree with branch coverage; classify any failure as a shipped-file gap vs environment artifact (no `.git`; `check_readme.py` not shipped and not read by tests).
4. Fix only on reproduction (smallest `MANIFEST.in` change); extend `tests/test_packaging.py` only if a deterministic offline invariant emerges.
5. Re-run the in-repo full gate and report counts.

Constraints: do not re-probe wheel/editable/extras or the runtime install-from-sdist smoke unchanged. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py:4318` unreachable guard remain out of scope. Do not modify `.github/workflows/**`; do not commit manually (controller commits).

---

(End of file)