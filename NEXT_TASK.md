# Next task

## This session (Sun Dec 06 2026 — independent first-hand behavioral audit of README contracts; no gap found)

### What changed
- No source or test changes (working tree clean apart from handoff files). Ran the README's
  documented CLI contracts as a black box and compared real output/exit codes to the docs.

### Verified first-hand (evidence, this session)
- Fast gates green: ruff (All checks passed), mypy (365 files, Success), check_readme (54 cmds, 0 drift).
- 8 README usage-error contracts reproduced byte-for-byte (exit 2): scan --ports abc; cidr bogus;
  radix mixed-family; redis empty target; web host:notaport; web "host name"; web path-with-space;
  redis port 99999.
- README s3 JSON example reproduced exactly (77 candidates, identical error strings, exit 0).
- README config lifecycle reproduced: --init, --set (JSON value, write-back), inspect,
  --set refuses unparseable (exit 2), explicit --config must exist (exit 2).
- README cache contract: corrupt/non-object cache handled gracefully (treated as empty, exit 0).

### Precise next task
- **None pending.** Repo green, 100% coverage. Do NOT re-run verification as progress; do NOT
  re-explore cleared leads (broad formatter crash fuzz, mixed-key dicts, config hostile-YAML,
  smb CSV SMB2 omission, README black-box CLI audit).
- Only act on a CONCRETE, reproduced gap (focused failing check, fresh-install failure, or
  behavioral evidence vs README/docstring) with a minimal deterministic repro; then smallest safe
  fix, rerun focused check then fast gates (ruff/mypy/check_readme) and full gate (pytest/coverage).
  Preserve safety. Do not modify `.github/workflows/**`. Do not commit manually. Do not fabricate
  work or make control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain
  intentionally out of scope.

(End of file - total 26 lines)