# Handoff

## This session (Wed Dec 16 2026): fixed RC data loss in `completion --uninstall`

No concrete pending assignment existed (the previous handoff said "None pending; repository fully green" and confirmed the completion `--prog-name` task was already fixed). I re-verified that baseline, then probed the install/uninstall state machine and found a genuine data-integrity defect.

### Defect (reproduced pre-fix)

`uninstall_completion` read the RC with `read_text` (universal newlines + `errors="replace"`) and rewrote it with `"\n".join(...)`:

- CRLF `.bashrc` (`b"# keep me\r\nsource ~/.ethscan_complete.bash\r\n"`) was rewritten to LF (`b"# keep me\n# keep me too\n"`).
- Non-UTF-8 bytes were replaced with U+FFFD (`b"# caf\xe9 comment\r\n"` → `b"# caf\xef\xbf\xbd comment\n"`), destroying user data in a destructive command.

This contradicted the inline docstring claim "preserving non-UTF-8 bytes".

### Fix (`ethscan/completion.py`)

- Added `_rc_line_is_source(line, source_line)`: strips the line ending and surrounding whitespace from a raw line and compares the leniently-decoded text to the source line.
- `uninstall_completion` now reads the RC as bytes, filters lines with `bytes.splitlines(keepends=True)`, and writes back `b"".join(filtered)` only when a source line was removed. Every other byte (CRLF/LF/CR, comments, non-UTF-8) is preserved; the file is not touched at all when already uninstalled.
- No formatter/CLI surface changed.

### Tests (+3 in `tests/test_completion.py`)

- `test_completion_uninstall_preserves_crlf_line_endings`
- `test_completion_uninstall_preserves_non_utf8_bytes`
- `test_completion_uninstall_leaves_rc_untouched_without_source_line` (pins no-op + mtime)

Mutation check: restoring the old text-based write makes the CRLF and non-UTF-8 tests fail (2 failed, 1 passed); with the fix all pass.

### Verification

- Focused: `tests/test_completion.py tests/test_completion_branch_gaps.py tests/test_completion_hostile_sweep.py` → 154 passed.
- `ethscan/completion.py` branch coverage: 175 stmts / 56 branches, 0 missing, 100%.
- Full gate: `coverage run --branch --source=ethscan -m pytest -q` → **71518 passed, 147 skipped, 0 failed**; TOTAL **100%** (16757 stmts, 6358 branches, 0 missing).
- `mypy ethscan/ tests/` clean (380 files); `ruff check ethscan/ tests/ check_readme.py` clean; `check_readme.py` 54/54, 0 drift; `git diff --check` clean.
- Diff: `ethscan/completion.py`, `tests/test_completion.py` only. Not committed (controller commits).

### Approaches tried / ruled out

- Changed-prog install (prior handoff): already correct and tested (`script_updated` distinguishes RC vs script state); not re-fixable.
- `config --validate` with invalid workers/timeout/format/output_fmt: all exit 1 with warnings (verified matrix); no gap.
- Install-side CRLF: install only appends, never rewrites existing bytes, so it does not corrupt the file (mixed LF appended lines are functional and out of scope).

### Remaining / next task

None for this defect. Out of scope as before: `oracle`/`postgresql` empty-target handling (documented exit-0/in-band contract) and the unreachable guard at `ethscan/cli.py:4318`.

Next task (bounded, verification): rebuild the sdist from a `/tmp` copy via the declared backend, extract fresh, clean venv, run the FULL suite from the extracted tree at this HEAD (confirms the new uninstall tests ship in the sdist and pass standalone; supersedes the pre-fix sdist run). Then re-run the in-repo gate. Do not re-probe wheel/editable/extras unchanged. Do not modify `.github/workflows/**`; do not commit manually.

---

(End of file)