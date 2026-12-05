# Next task

## This session (Sat Dec 05 2026 — formatter-robustness audit + clean-install check)

### What changed
- **No source/test change.** Executed the prior agent's candidate task (audit
  report formatters for mixed-type-key / hostile-shape crashes). No new
  reproducible defect found; nothing committed (no fabrication).

### Verified first-hand (this session)
- Hostile-input probe (non-string-key YAML + hostile nested JSON) across
  config/jwt/vuln/report/osdetect formatters → 15/15 PASS, no crash.
- `config.py:143 yaml.safe_load` is the only non-string-key-capable source; all
  other `sorted(...items())` are string-keyed or `key=str`-guarded.
- Clean venv `pip install .` → `ethscan` entry point + offline commands exit 0;
  `py.typed` packaged; optional `dnspython` graceful.
- `coverage run --branch --source=ethscan -m pytest -q` → 62570 passed, 147
  skipped, 0 failed; `coverage report` → TOTAL 100% (16318 stmts, 6190 branches).
- `mypy ethscan/ tests/` Success (364 files); `ruff` clean; `check_readme.py`
  54 commands, 0 drift, exit 0.

### Do NOT repeat (exhausted with evidence)
- Mixed-type-key formatter crash hunt — exhausted, no gap.
- Hostile nested-shape formatter crash hunt — exhausted, all defended.
- Clean-install/packaging — verified sound.
- Do not fabricate work or make verification-only/empty commits.
- Do not modify `.github/workflows/**`. `oracle`/`postgresql` empty-target and
  `cli.py` unreachable guard remain out of scope.

### Precise next task
- Pick a NEW bounded angle; reproduce a concrete gap first (focused failing check,
  fresh-install failure, or behavioral-vs-documented-contract mismatch with an
  actual measurement), apply the smallest safe fix, rerun focused check + full gate.
- Concrete candidate: oracle-verify one small pure-helper module lacking an
  `oracle_verify_*.py` script (e.g. `ethscan/headers.py` or
  `ethscan/urlcheck.py`) against a stdlib-only oracle over a hostile input matrix,
  mirroring `oracle_verify_target.py`.

(End of file)