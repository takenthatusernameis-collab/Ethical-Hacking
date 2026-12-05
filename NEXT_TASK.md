# Next task

## This session (Sat Dec 05 2026 — oracle-verify nmap pure XML parser)

### What changed
- Added `oracle_verify_nmap.py`: independent oracle for `ethscan.nmap.parse_nmap_xml` / `_parse_host` / `_parse_port`, using `xml.dom.minidom` (impl uses `ElementTree`) over a hostile matrix.
- No source or test changes.

### Verified first-hand (this session)
- `python oracle_verify_nmap.py` → 0 mismatches; 3060 cases (3055 ok / 5 malformed), 4497 hosts, 5637 ports.
- `python -m pytest tests/test_nmap.py -q` → 34 passed.
- `python -m pytest -q` (full) → 62572 passed, 147 skipped, 0 failed.
- `python -m mypy ethscan/ tests/` → Success: no issues in 364 source files.
- `python -m ruff check .` → All checks passed (repo-wide).
- `python3 check_readme.py` → exit 0.
- `git status` → only new `oracle_verify_nmap.py` + handoff docs.

### Do NOT repeat (exhausted with evidence)
- Mixed-type-key formatter crash hunt — memcached fix now guarded; re-audit only NEW angle.
- Hostile nested-shape formatter crash hunt — exhausted, all defended.
- Direct high-volume binary-parser fuzz — only intentional ValueError, no unexpected exception types (4000+ inputs/parser across all `_parse_*`).
- Version-threshold comparison audit — int/tuple parsing, no float bug.
- Documented offline CLI behavior (version/cidr/validate/mac) — matches README.
- Direct never-raise property tests already exist for every parser — do not duplicate.
- Clean-install/packaging and existing oracle modules — clean; NEW module only.
- Property-test track exhausted (21+ `*_property.py` files); all prior leads already implemented.

### Precise next task
- None critical pending. Repo fully green: `ruff check .` clean repo-wide, `mypy` clean, `check_readme` exit 0, `pytest` 62572 passed / 147 skipped / 0 failed, `ethscan/` 100% coverage preserved. If future work is needed, add an independent oracle for a NEW pure-logic module still lacking one (candidates: `cve._extract_cve_summary`/`_is_cache_valid`, `osdetect._match_os_from_ttl`/`_match_os_from_behavior`) and change source only on a reproduced mismatch; otherwise reproduce a concrete gap first, apply the smallest safe fix, rerun focused then the full gate. Keep `ruff check .` green repo-wide. Do not modify `.github/workflows/**`. `oracle`/`postgresql` empty-target handling and `ethscan/cli.py` unreachable guard remain intentionally out of scope.

(End of file - total 35 lines)