# Handoff

## This session (Sun Dec 06 2026 — no code change; all gates re-verified first-hand; 3 fresh bug candidates investigated and CLEARED with evidence)

### What changed
- No source/test changes. A code change here would be speculative: every candidate below is deliberate, documented, explicitly tested behavior. Only these handoff notes were updated to record first-hand evidence and the 3 newly-cleared leads so future sessions do not re-chase them.

### What was actually verified (evidence, this session, first-hand)
- `python -m ruff check ethscan/ tests/ check_readme.py` → All checks passed
- `python -m mypy ethscan/ tests/` → Success: no issues found in 364 source files
- `python3 check_readme.py` → 54 CLI commands, 0 drift both directions, exit 0
- `python -m pytest -q` → 62572 passed, 147 skipped, 0 failed in ~297s, EXIT:0
- `python -m pytest -q --cov=ethscan --cov-report=term-missing` → TOTAL 100% (16318 stmts, 0 missing), "Required test coverage of 100.0% reached", 62572 passed / 147 skipped, EXIT:0
- `git log --stat` → all commits since the initial import (252ecb4) touch ONLY HANDOFF_NEXT.md / NEXT_TASK.md; source is unchanged since import, so prior coverage result remains valid and is now re-confirmed first-hand.

### New this session — 3 fresh candidates investigated and CLEARED (do NOT re-chase without NEW evidence)
A read-only bug hunt over pure offline helpers surfaced 3 plausible-looking "bugs". Each was re-run first-hand and is INTENTIONAL, documented, and codified by tests. None is a safe fix (fixing would be speculative and would break deliberate tests):
1. `ethscan/passwords.py:227-240` `evaluate_password` hashes the password when `salt`/`pepper` is set, so strength metrics reflect the 64-char digest. Repro: `evaluate_password('password', min_length=10, salt='salty', pepper='peppery')` → length 64, common False, verdict 'strong'. INTENTIONAL: `tests/test_passwords.py:348-355` asserts `length==64` with comment "Salted 'password' should not be in common list". Not a bug.
2. `ethscan/hash.py:464-474` `_infer_algorithm` prefers `md5` on the 32-char md5/ntlm/md4 tie. Repro: `run_check('password','8846f7eaee8fb117ad06bdd830b7586c')` → algorithm 'md5', match False. INTENTIONAL/DOCUMENTED: code comment lines 464-465 + docstring "prefer MD5 ... allow callers to disambiguate via --algorithm". Not a bug.
3. `ethscan/cidr.py:106-112,121-129` IPv6 /127 → `usable_host_count` 1, first==last==`::1`. Repro: `run_cidr('2001:db8::/127')` → usable_host_count 1. INTENTIONAL: code comment cites RFC 4291 (subnet-router anycast); `tests/test_cidr.py:166-174` docstring "IPv6 /127 has one usable host". README makes NO RFC 6164 claim, so no documented-contract violation. (RFC 6164 would say 2, but adopting it is a speculative behavior change that overrides deliberate tested intent — out of scope.)

### Constraints
- Do not modify `.github/workflows/**`. Do not commit manually (the controller stages/commits/pushes).
- Do not fabricate work, repeat verification-only sessions as progress, or make empty/control-marker commits.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable defensive guard (`pragma: no cover`) remain intentionally out of scope.
- Modules requiring network I/O are not offline-verifiable oracle targets — do not add oracle scripts for them.

### Approaches already failed / exhausted (do not repeat)
- Carried over: formatter crash hunt, mixed-type-key `sorted(...)` audit, `mac` case handling, binary-parser fuzz, version-threshold audit, CLI doc drift, property-test track, CSV formula-injection sweep, fresh-install reproducibility, per-key hostile sweep batches, `ethscan.netbios` pure helpers, oracle campaign for offline-verifiable pure-helper modules (version/recon/fileio/config/completion/urlcheck/report), typing hygiene `-> None` pass.
- This session: independent first-hand re-verification of all five gates (all green, counts match handoff); 3 fresh bug candidates (passwords salt/pepper, hash md5-tie, cidr /127) investigated and cleared as intentional/tested behavior.

### Precise next task
- **None pending.** Repository green with no demonstrated gap (all five gates green first-hand; coverage 100%; full suite 62572 passed).
- Do NOT re-run verification as "progress" and do NOT re-explore cleared leads (including the 3 above).
- Only act on a CONCRETE, reproduced gap: a focused failing check, a fresh-install failure, or behavioral evidence vs the documented README/docstring contract, with a minimal deterministic repro. Only then apply the smallest safe fix, rerun the focused check, then the fast gates (ruff/mypy/check_readme) and the full gate (pytest/coverage). Preserve safety; do not modify `.github/workflows/**`; do not commit manually.
- `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.