# Next task

Audit the remaining network-protocol parsers for fixed-length/NUL handling bugs
(same class as the just-fixed MySQL HandshakeV10 part-2 bug), starting with
`ethscan/mongodb.py:_parse_buildinfo_response` and
`ethscan/smb.py:_parse_smb_response` / `_parse_smb2_response`.

Evidence: the MySQL parser previously split a fixed `MAX(13, len - 8)` scramble
field at the first NUL, truncating `salt2` and misreporting `auth_plugin_name`
(~4.7% of random scrambles); it is now fixed and covered by 132 focused tests
plus the full gate (71616 passed, 100% branch coverage).

Method: independent spec oracle + hostile/truncated fuzz; reproduce a mismatch
before changing behavior; smallest fix + regression test + mirror in
`oracle_verify_*.py` if the helper is oracle-covered; add unit (+CLI if reachable)
tests; rerun focused then the full gate (pytest+coverage/mypy/ruff/check_readme).

Constraints: do not modify `.github/workflows/**`; do not commit manually
(controller commits); do not touch the out-of-scope `oracle`/`postgresql`
empty-target in-band contract or the `ethscan/cli.py:4318` unreachable guard;
preserve safety.