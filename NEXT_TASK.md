# Next task

No code change pending. The Click 8.5.1 test-compatibility fix in
`tests/test_cli.py` (two `--validate` JSON tests parse `result.stdout` instead
of `result.output`, with explanatory comments) is already committed and present
in the tree; nothing is uncommitted and there is nothing for the controller to
commit.

Current state: full repo suite 71611 passed / 147 skipped / 0 failed under
click 8.1.8; coverage run --branch --source=ethscan → TOTAL 100% (0 missing
statements/branches); mypy --check-untyped-defs ethscan/ tests/ → clean (383
source files); ruff check ethscan/ tests/ check_readme.py → all checks passed;
python3 check_readme.py → 54/54, 0 drift both directions; git status clean.

Gap-hunting performed this session (all clean, no fix warranted):
- TODO/FIXME/HACK/XXX scan of ethscan/ and tests/ → only a non-actionable
  "GH-XXX" docstring placeholder in tests/test_web.py:1706.
- mypy --check-untyped-defs → no issues.
- coverage → 100%, no missing lines.

Next task: none pending. Repository is fully green. If future work is needed,
reproduce a concrete gap first (fresh-install failure, focused failing check,
or behavioral evidence vs documented contract), apply the smallest safe fix,
rerun focused then broader gates (pytest/coverage/mypy/ruff/check_readme), and
do not speculate or weaken safety controls. `oracle`/`postgresql` empty-target
handling remains intentionally out of scope per their documented contract
(exit 0, in-band error). `ethscan/cli.py` unreachable defensive guard remains
a documented known limitation.
