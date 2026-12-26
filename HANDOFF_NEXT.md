# Handoff — Wi-Fi parser/encryption fixes complete; repository fully green, no pending task

- Branch `main`; HEAD `278aef7` (committed). Working tree has UNCOMMITTED changes:
  `ethscan/wifi.py`, `oracle_verify_wifi.py`, `tests/test_wifi.py`, plus this handoff/NEXT_TASK update.
  Do not commit manually (controller commits); inspect `git diff` before checkpointing.

## What changed (this session, uncommitted)

### Bugs reproduced in `ethscan/wifi.py`

- iwlist ignored standard WPA2/WPA3 IE lines (`IE: IEEE 802.11i/WPA2 Version 1`, `IE: WPA2 Version 1`, `IE: WPA3 Version 1`) and reported `wep`/`wpa`; last-write-wins downgraded on later lines.
- iw reported open networks (capability without Privacy) as `unknown`.
- iwlist split output on every `Cell ` substring: an SSID containing `Cell ` truncated the AP; a `Cell NN` line without a valid Address merged/lost fields.
- iw used substring BSS detection: an SSID containing `BSS <MAC>` created a duplicate bogus AP.

### Fixes

- `ethscan/wifi.py`:
  - Added `_ENCRYPTION_RANK` + `_stronger_encryption`; iwlist/iw now keep the strongest of unknown/open/wep/wpa/wpa2/wpa3 and never downgrade.
  - iwlist recognizes standard and legacy WPA2/WPA3 spellings; line-based cell start (`Cell <number>`) with a valid BSSID only for complete APs; SSIDs containing `Cell ...` no longer split cells.
  - iw BSS header is line-anchored; SSIDs containing `BSS <MAC>` no longer split APs.
- `oracle_verify_wifi.py`: independent stdlib oracles for both runners (subprocess stubbed) over ~800 generated/hostile cases (standard/legacy WPA2/3, precedence orders, open iw, SSIDs containing `Cell `/`BSS `, malformed headers, CRLF, missing fields, duplicates, random matrices). Wired into `main()`.
- `tests/test_wifi.py`: updated the two tests that had codified the old nonstandard WPA3/`unknown` behavior; added regression tests for standard WPA2/WPA3 variants, precedence, key-after-IE, SSIDs containing `Cell `/`BSS `, and iw precedence/SSID-BSS.

### Prior committed work (unchanged)

- `oracle_verify_target.py` / `_path_of` oracle (d09e5d9 + 278aef7); earlier `ethscan/target.py` fix (aa40435). See prior handoff sections.

## What was actually verified (evidence)

- Negative control: temporarily restoring the old `ethscan/wifi.py` makes `python oracle_verify_wifi.py` exit 1 with 335 mismatches (standard WPA2/WPA3, SSID `Cell `/`BSS `, precedence, open iw); the fixed file exits 0.
- `python oracle_verify_wifi.py` -> `=== ALL VERIFICATIONS PASSED ===`, exit 0 (proc parser + both runners).
- `pytest tests/test_wifi.py tests/test_wifi_branch_gaps.py tests/test_oracle_verify_wifi.py -q` -> 64 passed, 0 failed.
- `coverage run --branch --source=ethscan -m pytest -q` -> 75273 passed, 159 skipped, 0 failed; coverage 100% lines/branches (17300 stmts / 6642 branches), wifi.py 100%.
- `python -m mypy ethscan/ tests/` -> clean (433 files).
- `python -m ruff check ethscan/ tests/ check_readme.py oracle_verify_*.py` -> All checks passed.
- `python3 check_readme.py` -> 54 CLI commands, no drift, exit 0.
- `pytest tests/test_oracle_verify_scripts.py -q` -> 61 passed (every root oracle script, including the extended wifi oracle, exits 0).

## Remaining / known limitations (intentionally out of scope)

- The iw parser does not explicitly detect WPA3 (it maps RSN->wpa2, WPA->wpa); the real `iw` WPA3 output format is not established here. Do not change without a real sample/reproduced mismatch; extend the oracle only with a confirmed format.
- `oracle`/`postgresql` empty-target handling (exit 0, in-band error per documented contract) and `ethscan/cli.py:4318` unreachable defensive guard remain as documented. Do not change without a reproduced contract violation.
- Do not modify `.github/workflows/**`. Do not commit manually (controller commits).

## Next task

None pending. Repository is fully green with no demonstrated gap. If continuing: verify a real `iw`/`iwlist` WPA3 sample and decide whether to extend the iw oracle; otherwise run a fresh-install sdist/wheel gate. Do not re-probe the fixed wifi paths unchanged; the negative control and full suite are green.

## Approaches already tried / ruled out

- Prior closed angles stand (formatter/assessor/CLI hostile sweeps, nested-field fuzz, radix/target/hash/passwords/jwt/scanner/cidr wrong-output, deep nesting, cyclic YAML, CLI numeric bounds, strict-JSON, huge-int, packaging wheel/sdist/editable/extras/full-suite-from-sdist, config --validate/output_fmt, completion install/prog-name, Click 8.5.1, protocol-parser fixed-length/NUL class, IPv6 CLI e2e guards, `_path_of` oracle).
- The old wifi parser strategies (split on every `Cell `, substring BSS search, last-write encryption) are ruled out; do not revert. Re-running the old parser against the new oracle is a useful negative control (335 mismatches), not a task to repeat.