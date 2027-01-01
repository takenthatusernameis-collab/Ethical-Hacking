# Next task — reconcile the mypy 1.15 toolchain discrepancy (`load_config` decision closed: no code change)

## Status
- HEAD `3699aee` (docs-only on `3030c09`); code at `3030c09` (`_set_nested` path-segment guard). The pristine-sdist/interpreter matrix at `3030c09` is complete and green: 3.15.3 sdist 78099/148/0 + 100% coverage; 3.10.22 sdist 78094/153/0 + 100% (non-root, `--network host`; do not retry bridge-netns); 3.14 in-repo 78099/148/0 + 100%. Coverage exits 0.
- No `ethscan/` or test changes this session; only docs/TASK.md (uncommitted; controller commits).

## Next task
- Reconcile the mypy 1.15 discrepancy first-hand: `/tmp/mypy1venv` (mypy 1.15.0 + `types-PyYAML`, missing click/dnspython/paramiko) reports **33 errors in 11 files** for `mypy ethscan/ tests/` and **3 errors in 3 files** for `mypy ethscan/`.
  - `ethscan/ssh.py:16`, `ethscan/brute.py:14`: missing paramiko stubs (`types-paramiko`; `types-dnspython` does not exist, so a combined install failed and left the venv incomplete).
  - `ethscan/config.py:47`: `yaml = None` is incompatible when `types-PyYAML` is installed (real source typing issue under that stub config).
  - `tests/test_config.py:2717`: `root.value[0][1]` with `root: Node | None` (real test union-attr); add `assert root is not None`.
  - `tests/test_dns.py`/`test_resolve.py`/`test_subdomains.py`: dnspython `attr-defined` (Resolver/DNSException/from_address) — environment/stub gap; verify the installed dnspython version/`py.typed` before changing code.
- Fix minimally: install `click`/`dnspython`/`paramiko`/`types-paramiko` in the full-deps venv, add the `assert root is not None`, and handle `config.py:47` with a narrow version-robust annotation (or an ignore only if stable). Resolve dnspython typing via a justified override/stub, not by weakening `ignore_missing_imports`. Target clean `mypy ethscan/` and `mypy ethscan/ tests/`.
- If any source/test changes are made: rerun focused then full gates (pytest, coverage 100%, ruff, check_readme, oracles) on 3.14 and the affected sdist cells; preserve 100% branch coverage and safety controls; no pragmas/exemptions.
- Constraints: no `.github/workflows/**` changes; no manual commits (controller commits); smallest reversible change; do not weaken validation. Before starting the older "formatter hostile-shape" gap, re-probe it (a quick all-scalar probe found no crashes; sessions 118/119 fixed findings/smb, so it looks stale/partially fixed). Do not re-run the completed matrix or wheel/editable/extras.