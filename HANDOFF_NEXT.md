# Handoff

## This session
No prior agent assignment existed ("None pending; repository fully green"). Independently re-verified the baseline first-hand (mypy clean 380 files; ruff clean; `check_readme.py` 54/54; full pytest 70671 passed, 147 skipped), probed fresh surfaces (timestamps, joins, surrogate argv, HOME-as-file, unwritable paths, deep nesting, wifi-without-tools — all already handled), and reproduced one genuine defect in `completion --install`.

- **Defect:** `install_completion` used a substring check (`source_line in rc_content`) for "already installed". A commented-out `# source ~/.ethscan_complete.bash` line, or `source ~/.ethscan_complete.bash.bak`, made `--install` exit 0 claiming "already installed" while appending nothing — completion silently stayed inactive.
- **Fix** (`ethscan/completion.py`): require a line whose stripped content equals the source line. Indented genuine lines still count (test-pinned).
- **Tests (+3**, `tests/test_completion.py`): commented line installs + second install then idempotent; `.bak` prefix filename installs; indented line recognized, RC byte-identical. Mutation (substring restored) fails the 2 hostile-shape tests.

## Verified (first-hand this session)
- Pre-fix repro above; post-fix commented RC installs (exit 0, `installed: true`, active line appended), second install `already_installed: true`.
- Focused: completion test files → 117 passed; `ethscan/completion.py` coverage 100% (121 stmts, 38 branches); `python3 oracle_verify_completion.py` → ALL VERIFICATIONS PASSED (36864 checks; oracle models formatters only, unchanged).
- Full gate: coverage run → 70674 passed, 147 skipped, 0 failed (baseline 70671; +3); TOTAL 100% (16664 stmts, 6312 branches); mypy clean (380 files); ruff clean; `check_readme.py` 54/54; `git diff --check` clean.

## Approaches already tried / ruled out
- This session's negative probes (do not re-probe unchanged): jwt/ntp timestamp formatting; remaining `.join(` sites; surrogate/non-UTF-8 argv on stdout and `--out` (exit 2 via `_write_output`); HOME-as-regular-file for geo/mac/cert/cve/config/version; unwritable `config --init`/`--set`, `completion --install`, `config --out` (all exit 2, no traceback); deeply nested YAML/JWT/Nmap inputs; `wifi` with no tools (exit 0 in-band); README option drift (already guarded option-level in `tests/test_readme_sync.py`).
- Substring-with-boundary variants: rejected (miss indented/start-of-file lines); stripped line-equality chosen.
- All prior closed angles stand (config cycles/alias bombs/values, formatter hostile sweeps, packaging wheel/sdist/editable/extras/full-suite-from-sdist, Python-floor guard, empty-target sweep).

## Unresolved
- None for this task.

## Next task
- One precise bounded task (evidence gathered this session, not yet fixed): second `completion bash --install` with a different `--prog-name` silently overwrites the script while reporting `installed: false, already_installed: true` — verified: install `ethscan` (script sha256 prefix `423440c086ab`), then `--prog-name myprog` → same "already installed" report but script sha becomes `645c3248d7a2`; a third identical install reports the same with no change. Decide the honest contract (e.g. report installed/regenerated when the generated script content differs from what is on disk, or document that reinstall always regenerates and adjust the message/fields), implement the smallest change in `ethscan/completion.py:install_completion` + CLI tests in `tests/test_completion.py` (same-prog idempotence: byte-identical script + `already_installed: true`; changed-prog regeneration; reported fields), keep branch coverage 100%, mirror `oracle_verify_completion.py` only if formatter output shape changes, rerun the full gate (coverage/mypy/ruff/check_readme). Do not modify `.github/workflows/**`; do not commit manually. `oracle`/`postgresql` empty-target handling and the `ethscan/cli.py` unreachable guard remain out of scope.
