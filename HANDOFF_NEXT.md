# Handoff

## This session (Sun Dec 13 2026)
Executed the task assigned by the previous agent: the scoped probe of the `normalize_host`-based commands for the same bare `host:port` non-numeric-port inconsistency, evidence-first and per command.

- **Probe method:** invoked every target-taking CLI command with `--target host:notaport` (click `CliRunner`) and read each command's `--target` help text; also called every target-normalization function of the `normalize_host`-based modules directly with `host:notaport`.
- **Rejects (exit 2, usage error) — commands that read a port from the target:** the URL-target commands (`web`, `headers`, `urlcheck`, `ssh`, `fuzz`) reject with `Error: Invalid value for '--target': Port could not be cast to integer value as 'notaport'`; the protocol commands (`ftp`, `ldap`, `memcached`, `mongodb`, `mssql`, `mysql`, `netbios`, `ntp`, `redis`, `smb`, `smtp`, `snmp`) reject with `Error: Invalid value for '--target': Invalid port 'notaport'`. `oracle`/`postgresql` keep their documented in-band contract (exit 0, `"error": "Invalid port 'notaport'"`).
- **Ignores the suffix (exit 0, host/domain extracted) — commands whose documented target form carries no port:** `ssl`, `tls`, `brute`, `trace` (port from `--port`); `scan`, `service`, `report`, `vuln`, `osdetect` (ports from `--ports`); plus `s3`, `dns`, `dnsbrute`, `cert`, `cve`, `geo`, `whois`, `dnssec`, `stale`, `subdomains`, `subtake`, `recon`, `resolve`, `mac`, `ping`. Library evidence: the normalizers of `ssl`/`tls`/`trace`/`brute` (`_normalize_host`), `dns` (`normalize_host`), `cert`/`geo`/`whois`/`resolve`/`s3` (`_normalize_target`), `osdetect`/`cve`/`ping` (`_normalize_host`) all return `'host'` for input `host:notaport`; `mac._normalize_target` is the sole outlier (returns `'host:notaport'` unchanged). `stale` echoes the raw target in its output but resolves the normalized domain.
- **Valid target ports are ignored by the same commands too** (e.g. `ssl --target host:9999` still uses port 443 from `--port`; `trace --target host:9999` still uses port 80), so the bare-suffix ignoring is uniform design, not a parsing gap: code search confirms the only modules that read a port from a target are the 14 protocol modules plus `web`/`headers`/`urlcheck`/`ssh`/`fuzz (`url_port`/`check_port` call sites).
- **No code, test, oracle, or README changes were required**; the README scope statement (rejection applies to the commands that read a port from the target) matches observed behavior exactly. Existing codified behavior (e.g. `tests/test_ssl.py:344`, `_normalize_host("example.com:443") == "example.com"`) confirms the ignore-set design.

## What was actually verified (evidence)
- CLI probe: all 43 target-taking commands invoked with `--target host:notaport`; the 17 reject-set commands exit 2 with the expected one-line `Error: Invalid value for '--target': ...`; the 24 ignore-set commands exit 0; 23 of them extract the host/domain and leave the port at its option default, and `mac` (the sole outlier) keeps the raw target string.
- Library probe: per-module target-normalization results (see the bullets above); no ignore-set command passes the raw `host:notaport` string as a host/domain except `mac`.
- Control with a valid port (`--target host:9999`): the same ignore behavior (port still from `--port`/`--ports`), ruling out a "silent strip of an invalid port only" explanation.
- `git status`: clean except the handoff files (this session).

## Blockers
- None.

## Approaches already tried / ruled out
- Extending the rejection to the ignore-set commands (`ssl`, `tls`, `brute`, `trace`, `scan`, `service`, `report`, `vuln`, `osdetect`, `s3`, `dns`, `dnsbrute`, `cert`, `geo`, `whois`, `dnssec`, `stale`, `subdomains`, `subtake`, `recon`, `mac`, `ping`): rejected — their documented contracts (CLI `--target` help and README feature lines) never include a port in `--target`; the port comes from `--port`/`--ports`, and valid target ports are ignored there too (codified for `ssl`).
- Changing `normalize_host` globally to reject non-numeric ports for all commands: rejected earlier; the task required per-command scoping.
- Prior sessions' exhausted tracks (deep/cyclic nesting, hostile formatter/CLI sweeps, radix/cidr/target parsers, etc.) were not repeated.

## Next task
`ethscan/mac.py:_normalize_target` is the sole outlier: `_normalize_target("host:notaport")` returns `'host:notaport'` unchanged, while every other `normalize_host`-based command strips the single-colon suffix to the host part. Decide and align mac's bare-target handling with the family (strip like the others, or reject a non-numeric port like the protocol modules), mirroring any `oracle_verify_*.py` model if applicable, with unit + CLI tests, then rerun focused tests and the full gate. Do not modify `.github/workflows/**`; do not commit manually (controller commits).
