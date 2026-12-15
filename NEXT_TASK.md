## Next Task

- Follow-on decision: `run_cve` reports raw `workers` in `results["workers"]` and markdown `- **Workers:**` while passing `workers` to `run_service` (which coerces internally). Reproduce offline (mocked `run_service`, no network): `run_cve(workers=10**6/None/"abc"/0/-5)` reported raw values. Decide whether to coerce at reporting boundary like urlcheck (fallback to own default 50, then clamp [1,512]) so reported matches effective pool. Then re-run focused checks and full gate (baseline: 70640 passed / 147 skipped, TOTAL 100% 16594/6276, mypy 380 files, 54 README commands).
- osdetect hostile max_workers: ruled out this session — already coerces inside try; no crash/degradation for None/"abc"/list/nan/inf/0/-5/1e6 (all yield valid probes). Baseline intact.
- Constraints: do not modify .github/workflows/**; do not commit manually; oracle/postgresql empty-target and cli unreachable guard out of scope.
