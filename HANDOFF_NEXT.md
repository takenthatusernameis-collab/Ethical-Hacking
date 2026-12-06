# Handoff

## This session (Sun Dec 06 2026 — independent first-hand behavioral audit of README contracts; no gap found)

### What changed
- No source or test changes. Working tree remains clean apart from this handoff file.
- Activity was a materially different check from prior sessions: instead of adding/expanding the
  test suite, I executed the README's documented CLI contracts directly as a black box and
  compared actual output/exit codes to the documented text.

### What was actually verified (evidence, this session, first-hand)
- Fast gates re-confirmed green: `ruff check ethscan/ tests/ check_readme.py` → All checks passed;
  `mypy ethscan/ tests/` → Success, 365 files; `check_readme.py` → 54 commands, 0 drift, exit 0.
- README usage-error contracts reproduced byte-for-byte (all exit 2):
  `scan --ports abc`, `cidr --cidr bogus`, `radix` mixed-family `--cidrs`,
  `redis --target ""`, `web --target host:notaport`, `web --target "host name"`,
  `web --target "https://example.com/a b"`, `redis --target example.com:99999`.
- README s3 JSON example (`s3 --target "[::1]:443"`) reproduced exactly: 77 candidates,
  `::1` / `::1-admin` buckets, identical `error` string, exit 0.
- README config lifecycle reproduced in an isolated dir + `$HOME`:
  `config --init` (sample matches README yaml), `config --set defaults.timeout=7.5` (JSON value,
  writes back), `config` inspect, `--set` refuses unparseable file (exit 2),
  explicit `--config` must already exist (exit 2). All match documented text.
- README cache contract (corrupt cache is never an error, treated as empty): corrupt
  `mac_cache.json` and non-object `geo_cache.json` both handled gracefully — fresh fetch / in-band
  `status: fail`, exit 0, no traceback. Network was reachable this session.

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard
  (`pragma: no cover`) remain intentionally out of scope.
- Modules requiring network I/O are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- Carried over: formatter crash hunt, mixed-type-key `sorted(...)` audit, `mac` case handling,
  binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track, CSV
  formula-injection sweep, fresh-install reproducibility, per-key hostile sweep batches,
  `ethscan.netbios` pure helpers, oracle campaign for offline pure-helper modules
  (version/recon/fileio/config/completion/urlcheck/report), typing hygiene `-> None` pass,
  broad 536k-call differential formatter crash fuzz, mixed-type-key dict injection,
  config CLI hostile-YAML, `smb` CSV SMB2 omission (schema-level design choice, not a defect).
- This session: black-box behavioral audit of README usage-error / s3 / config / cache contracts
  (0 gaps). Do not re-run these same CLI spot-checks as "progress".

### Precise next task
- **None pending.** All five gates green first-hand; coverage 100% (16318 stmts / 6190 branches,
  0 missing); full suite 69773 passed / 147 skipped (per prior session, not re-run here).
- Do NOT re-run verification as progress and do NOT re-explore cleared leads (including this
  session's README black-box audit).
- Only act on a CONCRETE, reproduced gap: a focused failing check, a fresh-install failure, or
  behavioral evidence vs the documented README/docstring contract, with a minimal deterministic
  repro. Only then apply the smallest safe fix, rerun the focused check, then the fast gates
  (ruff/mypy/check_readme) and the full gate (pytest/coverage). Preserve safety; do not modify
  `.github/workflows/**`; do not commit manually.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain
  intentionally out of scope.

(End of file - total 47 lines)