# Handoff

## This session (Sat Dec 12 2026)
Executed the assigned next task: README-vs-code descriptive-claim drift audit for every command bullet in README.md Features (lines 7-63) other than smtp (line 49) and ftp (line 50), which were verified drift-free in the prior session.

## What changed
- Nothing. No source, test, or README edits were made: every descriptive claim audited checked out against the assessor/formatter code and tests, so there was no verified drift to fix.
- Handoff docs (`HANDOFF_NEXT.md`, `NEXT_TASK.md`) rewritten to record completion.

## Scope covered (all 56 README command bullets; smtp/ftp pre-verified)
Version-flagging modules (thresholds/server lists match README): ssh (`major < 8.4` at ssh.py:239), ntp (`version < 4` at ntp.py:342), snmp (thresholds at snmp.py:552, dotted-only contract intact), redis (`major < 7` at redis.py:306), memcached (`major==1 and minor < 5` at memcached.py:222), mysql (4.x/5.0/5.1 + MariaDB at mysql.py:327), mongodb (2.0-2.6 at mongodb.py:236), postgresql (`major < 10` at postgresql.py:270), mssql (`major < 12` at mssql.py:491), oracle (no old-version assessment at oracle.py:337), ldap (reports vendor/version at ldap.py:511).
Behavioral modules: web/headers (`_assess_web_server_version` from Server header), ssl (subject/issuer/SANs/validity/sig-algo/key-size/chain_length/days_remaining), tls (obsolete {SSLv3,TLSv1,TLSv1_1}), service (banner grab + signatures), brute (ftp/ssh, ports 21/22), vuln (SERVICE_VULNS db), report (scan+audit), urlcheck (fuzz+ssl+web), osdetect, recon (DEFAULT_RECON_MODULES), trace (default 80/30/3), wifi, geo, cert (crt.sh + cache), cve (NVD + SERVICE_VULNS + cache), subtake (TAKEOVER_SIGNATURES), mac (api.macvendors.com + unusable-IP rule), dnssec (DS/DNSKEY/RRSIG), stale, s3 (HTTP bucket probing), netbios (NBNS NBSTAT RFC 1002), jwt (alg=none/expired, no signature verification), validate (COMMON/FAST/FULL_PORTS, --diff), version, resolve (A/AAAA/CNAME/PTR), nmap (vuln db cross-ref), scan (--service-detect grabs banners at cli.py:1033), audit/passwords, hash (MD5/SHA/SHA3/BLAKE2/NTLM/MD4, MD4 via RFC 1320 fallback at hash.py:73), ping (ICMP + TCP fallback), cidr (netmask/broadcast/host-range/--diff via address_exclude), radix (merge/supernet), fuzz (`_is_finding_status` excludes 404/5xx/429), subdomains, dns, dnsbrute, whois, config (--init/--set/--validate; refuses unparseable overwrite at cli.py:4067), completion (bash/zsh/fish, --install).

## What was actually verified (evidence)
- `python3 check_readme.py` → 54 commands found, 54 CLI commands, "In README but not CLI: set()", "In CLI but not README: set()", exit 0. (Machine-checked command/flag presence; 0 drift both directions.)
- Each descriptive clause above cross-checked against `ethscan/*.py` assessors/formatters and, where present, the corresponding `tests/test_*.py` (version-flag thresholds + server lists pinned by existing tests).
- `git status --porcelain` and `git diff --stat` clean; no files modified.
- Baseline gates from prior session remain valid: pytest 70161 passed / 147 skipped / 0 failed; mypy clean (374 files); ruff clean.

## Blockers
- None.

## Approaches already tried / ruled out (cumulative)
- snmp bare-major relaxation: ruled out (explicit `test_assess_snmp_version_requires_dotted_version` contract + 80-char lazy gap); do not revisit without evidence-based redesign justification.
- oracle/postgresql empty-target handling and ethscan/cli.py unreachable guard: intentionally out of scope.
- Do not modify `.github/workflows/**`; do not commit manually.
- Do not repeat the pop-`sys.modules`-keys restore pattern; restore original module objects and reload against real modules in `finally`.

## Next task
The README-vs-code descriptive-claim audit is complete with zero drift; no further action required on it. Per the standing constraints, only start a new assessor-semantics change with a reproduced concrete gap (input → wrong output) first — do not re-probe closed assessors speculatively. Otherwise the repo is fully green and no task remains.
