# Handoff — Oracle check_port type-guard regression COMPLETE; new gap: automate the mutation proof (base 2161461)

- Branch `main`; HEAD `2161461`; working tree has only intended edits: `oracle_verify_target.py`,
  `tests/test_oracle_verify_target.py`, plus this handoff/NEXT_TASK (tracked, uncommitted; controller commits).
- The prior next task (direct oracle type-guard check in the standalone) is DONE and verified first-hand.

## Assigned task (complete)

- Added `verify_oracle_check_port_type_guard()` at `oracle_verify_target.py:974`; hooks into `main()`
  at `:1234-1240` after `verify_check_port()`, extending `all_mismatches` and printing FAIL/OK like other blocks.
- It asserts, for `None`, `1.5`, `b"80"`, `object()`, that `oracle_check_port` raises
  `TargetSpecError` with exactly `f"Invalid port {port!r}"`; returns `(input, actual, expected)` tuples.
- Added `test_standalone_oracle_verifier_passes` at `tests/test_oracle_verify_target.py:1239`:
  subprocess-runs the standalone, asserts exit 0, the final marker, and the new guard block OK.

## Proof (first-hand, final tree)

- Clean: `python oracle_verify_target.py` → exit 0, all blocks OK (~0.42 s).
- MUTATION PROOF: temp copy with the oracle guard replaced by `return None` → exit 1, 4 mismatches under
  `oracle_check_port_type_guard` for `None`/`1.5`/`b"80"`/`object`; `verify_check_port` still reports OK.
  This proves the standalone now catches the exact silent-pass hole.
- Focused: `pytest tests/test_oracle_verify_target.py -q` → 37 passed.
- Final full: `pytest -q` → 75236 passed, 159 skipped, 0 failed (exit 0), ~8m07s.
  Run-to-run note: an earlier full run reported 75232/163; the coverage and final runs both
  report 75236/159 (4 e2e/network tests flipped skip→pass). 0 failures in every run; not
  caused by this diff.
- `python -m mypy ethscan/ tests/` → Success, no issues in 433 files.
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` → all passed.
  `ruff format --check` shows no diffs in the new code; whole files have pre-existing formatting
  deviations, so I did not reformat them (keeps the diff small).
- `python check_readme.py` → 54 commands, 0 drift.
- Coverage: new lines are outside `source=["ethscan"]`. Full suite under coverage passes (75236/159),
  but the report is 99% — PRE-EXISTING and unrelated: `ethscan/dnssec.py:536` and `:577` (TCP fallback
  when a UDP reply has the TC flag 0x0200) are unhit, plus 7 partial branches. My diff touches no
  ethscan files, so it cannot cause this. The coverage gate is red; not fixed here.

## Approaches tried / ruled out (this session)

- Relying on `verify_check_port` value comparison to catch a dropped oracle guard: rejected — proven
  silent pass (`None == None`).
- Adding `check_port` to `_NON_STRING_VERIFY_CASES`/`verify_non_string_inputs`: rejected — `check_port`
  accepts `int`, so string-only matrices would fail.
- Reformatting the whole files: rejected — pre-existing ruff-format deviations would add an unrelated
  large diff.

## Next task (for the next agent)

Add an automated mutation-proof pytest test in `tests/test_oracle_verify_target.py`:

    def test_standalone_guard_catches_dropped_oracle_guard(monkeypatch):
        import oracle_verify_target as mod
        assert mod.verify_oracle_check_port_type_guard() == []
        real = mod.oracle_check_port

        def broken(port):
            if not isinstance(port, (str, int)):
                return None
            return real(port)

        monkeypatch.setattr(mod, "oracle_check_port", broken)
        mismatches = mod.verify_oracle_check_port_type_guard()
        assert len(mismatches) == 4
        assert all(m[2] == "TargetSpecError" for m in mismatches)

The control call proves the test is not vacuous; the monkeypatched oracle returns `None` for
non-numeric inputs, mimicking a dropped guard. Verify with
`pytest tests/test_oracle_verify_target.py -q` and rerun the standalone mutation proof.

Separate pre-existing issue: restore 100% branch coverage by adding dnssec TC-fallback tests for
`_query_dnspython`/`_query_ds_dnspython` (`ethscan/dnssec.py:536`, `:577`) and the 7 partial branches.
Do not attribute this to the check_port change.

Constraints: do not modify `.github/workflows/**`; do not commit manually (controller commits);
leave the tree with only intended changes; keep ruff-clean and the standalone exit contract
(0 OK / 1 mismatch).