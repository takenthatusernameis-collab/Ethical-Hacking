"""Property tests: the rectangular CSV formatters must emit a single valid CSV
document whose rows all share the header's field count.

The hostile sweeps assert the formatters never raise and that the JSON
formatters emit valid JSON; they do not assert that the emitted CSV stays
rectangular. A formatter that adds a column to the header (or to a single row)
without updating the others would silently produce a ragged document that
``csv.reader`` / ``pandas.read_csv`` cannot load into a frame. These tests pin
the documented rectangular-CSV invariant for the formatters that emit one
table (``report`` / ``recon`` / ``dns`` / ``brute`` / ``cert`` / ``cidr`` /
``config`` / ``cve`` / ``dnsbrute`` / ``dnssec`` / ``geo`` / ``hash`` /
``jwt`` / ``ldap`` / ``mac`` / ``memcached`` / ``mongodb`` / ``mssql`` /
``mysql`` / ``netbios`` / ``nmap`` / ``ntp`` / ``oracle`` / ``osdetect`` /
``ping`` / ``postgresql`` / ``radix`` / ``redis`` / ``resolve`` / ``s3`` /
``scanner`` / ``service`` / ``smb`` / ``smtp`` / ``ssh`` / ``ssl`` /
``stale`` / ``subdomains`` / ``subtake`` / ``trace`` / ``urlcheck`` /
``validate`` / ``version`` / ``vuln``) and check the output round-trips through
``csv.reader``.

``headers`` / ``web`` / ``whois`` / ``snmp`` / ``ftp`` / ``fuzz`` / ``tls`` /
``wifi`` / ``completion`` / ``install`` are intentionally excluded: their CSV
is a heterogeneous document (multiple sections with different column counts
separated by blank rows), which dedicated tests pin as intended.
"""

from __future__ import annotations

import csv
import io
import json
import random
from typing import Any, cast
import string

from ethscan import (
    brute,
    cert,
    cidr,
    config,
    cve,
    dns,
    dnsbrute,
    dnssec,
    geo,
    hash as hash_mod,
    jwt,
    ldap,
    mac,
    memcached,
    mongodb,
    mssql,
    mysql,
    netbios,
    nmap,
    ntp,
    oracle,
    osdetect,
    ping,
    postgresql,
    radix,
    recon,
    redis,
    report,
    resolve,
    s3,
    scanner,
    service,
    smb,
    smtp,
    ssh,
    ssl,
    stale,
    subdomains,
    subtake,
    trace,
    urlcheck,
    validate,
    version,
    vuln,
)

# A conservative alphabet keeps the round-trip check focused on structure
# rather than on exotic quoting edge cases (csv handles those regardless).
_ALPHABET = string.ascii_letters + string.digits + " @.,-_"


def _rand_str(rng: random.Random, max_len: int = 12) -> str:
    return "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, max_len)))


def _rows(csv_text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(csv_text)))


def _assert_rectangular(name: str, csv_text: str) -> None:
    rows = _rows(csv_text)
    assert rows, f"{name}: empty CSV output"
    width = len(rows[0])
    for index, row in enumerate(rows):
        assert len(row) == width, (
            f"{name}: row {index} has {len(row)} fields, header has {width}: {row!r}"
        )
    # The document must round-trip: re-reading yields the same rows.
    assert _rows(csv_text) == rows, f"{name}: CSV did not round-trip"


# --- Data builders for rectangular formatters ---

def _report_data(rng: random.Random) -> dict[str, object]:
    details = [
        {"port": rng.randint(1, 65535), "open": rng.choice([True, False])}
        for _ in range(rng.randint(0, 6))
    ]
    results = [
        {
            "password": _rand_str(rng),
            "length": rng.randint(0, 20),
            "entropy": rng.random() * 10,
            "common": rng.choice([True, False]),
            "patterns": rng.choice([True, False]),
            "too_short": rng.choice([True, False]),
            "score": rng.random() * 100,
            "verdict": rng.choice(["weak", "ok", "strong"]),
            "salt": rng.choice([True, False]),
            "pepper": rng.choice([True, False]),
        }
        for _ in range(rng.randint(0, 6))
    ]
    return {
        "scan": {
            "target": _rand_str(rng),
            "ports_scanned": len(details),
            "open_ports": [d["port"] for d in details if d["open"]],
            "details": details,
            "open_only": False,
        },
        "audit": {
            "passwords_audited": len(results),
            "min_length": None,
            "salt": False,
            "pepper": False,
            "sort_by": None,
            "sort_desc": True,
            "results": results,
        },
    }


def _recon_data(rng: random.Random) -> dict[str, object]:
    resolved = [
        {"subdomain": _rand_str(rng), "hostname": _rand_str(rng), "ip": _rand_str(rng)}
        for _ in range(rng.randint(0, 4))
    ]
    records = {
        rtype: [_rand_str(rng) for _ in range(rng.randint(0, 3))]
        for rtype in rng.sample(["A", "AAAA", "MX", "NS", "TXT"], rng.randint(0, 3))
    }
    hops = [
        {"hop": i, "ip": _rand_str(rng), "rtt_avg_ms": rng.random() * 100}
        for i in range(rng.randint(0, 4))
    ]
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "modules_run": ["dns", "whois"],
        "subdomains": {"resolved": resolved, "subdomains_tested": 1, "resolved_count": len(resolved)},
        "dns": {"record_types_queried": list(records), "records": records, "dnspython_available": True},
        "whois": {"server": "s", "port": 43, "parsed": {"registrar": _rand_str(rng), "nameservers": [_rand_str(rng)]}},
        "geo": {"geolocation": {"status": "success", "query": _rand_str(rng), "country": _rand_str(rng)}},
        "trace": {"port": 80, "max_hops": 30, "probes_per_hop": 3, "hops": hops},
        "notes": [_rand_str(rng) for _ in range(rng.randint(0, 3))],
    }


def _dns_data(rng: random.Random) -> dict[str, object]:
    records = {
        rtype: [_rand_str(rng) for _ in range(rng.randint(0, 3))]
        for rtype in rng.sample(["A", "AAAA", "MX", "NS", "TXT"], rng.randint(0, 3))
    }
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "record_types_queried": list(records),
        "records": records,
        "dnspython_available": True,
    }


def _brute_data(rng: random.Random) -> dict[str, object]:
    results = [
        {
            "username": _rand_str(rng),
            "password": _rand_str(rng),
            "success": rng.choice([True, False]),
            "error": rng.choice([None, _rand_str(rng)]),
        }
        for _ in range(rng.randint(0, 6))
    ]
    return {"target": _rand_str(rng), "results": results, "attempts": len(results)}


def _cert_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "ip": _rand_str(rng),
        "subdomains": [_rand_str(rng) for _ in range(rng.randint(0, 4))],
    }


def _cidr_data(rng: random.Random) -> dict[str, object]:
    return {
        "network": _rand_str(rng),
        "netmask": "255.255.255.0",
        "broadcast": _rand_str(rng),
        "first_host": _rand_str(rng),
        "last_host": _rand_str(rng),
        "host_count": rng.randint(0, 254),
        "contains": [_rand_str(rng) for _ in range(rng.randint(0, 3))],
    }


def _config_data(rng: random.Random) -> dict[str, object]:
    return {
        "defaults": {"timeout": rng.random() * 10, "workers": rng.randint(1, 100), "format": "json"},
        "commands": {
            "scan": {"ports": "common", "profile": "normal"},
            "subdomains": {"timeout": 3.0},
        },
        "warnings": [_rand_str(rng) for _ in range(rng.randint(0, 2))],
    }


def _cve_data(rng: random.Random) -> dict[str, object]:
    entries = [
        {
            "source": rng.choice(["builtin", "nvd"]),
            "port": rng.randint(1, 65535),
            "product": _rand_str(rng),
            "version": _rand_str(rng),
            "cve_id": f"CVE-2024-{rng.randint(1000, 9999)}",
            "severity": rng.choice(["CRITICAL", "HIGH", "MEDIUM", "LOW"]),
            "score": round(rng.random() * 10, 1),
            "title": _rand_str(rng),
            "description": _rand_str(rng),
            "references": "; ".join(_rand_str(rng) for _ in range(rng.randint(0, 2))),
            "cached": rng.choice([True, False]),
            "offline_fallback": rng.choice([True, False]),
        }
        for _ in range(rng.randint(0, 4))
    ]
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "cve_entries": entries,
    }


def _dnsbrute_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "all_results": [
            {
                "subdomain": _rand_str(rng),
                "hostname": _rand_str(rng),
                "a": [_rand_str(rng) for _ in range(rng.randint(0, 2))],
                "aaaa": [_rand_str(rng) for _ in range(rng.randint(0, 2))],
            }
            for _ in range(rng.randint(0, 4))
        ],
        "axfr": [],
        "recursive_axfr": [],
    }


def _dnssec_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "validated": rng.choice([True, False]),
        "dnskey": {"keys": [], "success": True},
        "ds": {"records": [], "success": True},
        "chain": [],
    }


def _geo_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "ip": _rand_str(rng),
        "geolocation": {
            "status": "success",
            "query": _rand_str(rng),
            "country": _rand_str(rng),
            "region": _rand_str(rng),
            "city": _rand_str(rng),
            "lat": rng.random() * 180 - 90,
            "lon": rng.random() * 360 - 180,
            "isp": _rand_str(rng),
            "org": _rand_str(rng),
            "as": _rand_str(rng),
            "reverse": _rand_str(rng),
            "cached": rng.choice([True, False]),
            "offline_fallback": rng.choice([True, False]),
        },
        "hops": [],
    }


def _hash_data(rng: random.Random) -> dict[str, object]:
    return {
        "algorithm": rng.choice(["md5", "sha1", "sha256", "sha512", "ntlm"]),
        "password": _rand_str(rng),
        "salt": _rand_str(rng) if rng.choice([True, False]) else None,
        "pepper": _rand_str(rng) if rng.choice([True, False]) else None,
        "iterations": rng.choice([None, 1000, 10000]),
        "results": [
            {"algorithm": "md5", "hash": _rand_str(rng, 32)}
            for _ in range(rng.randint(0, 3))
        ],
    }


def _check_data(rng: random.Random) -> dict[str, object]:
    return {
        "algorithm": rng.choice(["md5", "sha1", "sha256", "sha512"]),
        "digest": _rand_str(rng, 32),
        "password": _rand_str(rng),
        "match": rng.choice([True, False]),
    }


def _jwt_data(rng: random.Random) -> dict[str, object]:
    return {
        "token": _rand_str(rng),
        "header": {"alg": "HS256", "typ": "JWT"},
        "claims": {"sub": _rand_str(rng), "exp": 9999999999},
        "algorithm": "HS256",
        "expired": False,
        "findings": [],
    }


def _ldap_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 389,
        "accessible": rng.choice([True, False]),
        "protocol": "LDAP",
        "ldap_version": 3,
        "bind_result_code": 0,
        "bind_result": "success",
        "anonymous_bind": rng.choice([True, False]),
        "matched_dn": "",
        "diagnostic_message": "",
        "vendor_name": [_rand_str(rng)],
        "vendor_version": [_rand_str(rng)],
        "naming_contexts": [_rand_str(rng)],
        "supported_ldap_version": [3],
        "root_dse_attributes": {},
        "banner": "",
        "error": "",
    }


def _mac_data(rng: random.Random) -> dict[str, object]:
    return {
        "mac": "00:1a:2b:3c:4d:5e",
        "oui": "001a2b",
        "vendor": "Cisco Systems",
        "cached": False,
        "offline_fallback": False,
        "error": None,
        "timeout": 5.0,
        "use_cache": True,
    }


def _memcached_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 11211,
        "accessible": rng.choice([True, False]),
        "ping": "PONG",
        "redis_version": "1.6.0",
        "os": "Linux",
        "role": "master",
        "connected_clients": "10",
        "bind": "127.0.0.1",
        "requirepass_set": "false",
        "dangerous_findings": [],
        "error": "",
    }


def _mongodb_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 27017,
        "version": "6.0.0",
        "sys_info": _rand_str(rng),
        "modules": [],
        "version_array": [6, 0, 0],
        "error": "",
    }


def _mssql_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 1433,
        "version": "15.0.2000",
        "encryption": "true",
        "instance_name": "MSSQLSERVER",
        "thread_id": "1234",
        "error": "",
    }


def _mysql_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 3306,
        "server_version": "8.0.0",
        "protocol_version": 10,
        "thread_id": 1234,
        "capabilities": 0,
        "charset": 255,
        "status": 2,
        "auth_plugin": "mysql_native_password",
        "error": "",
    }


def _netbios_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 137,
        "names": [
            {
                "name": _rand_str(rng),
                "suffix": "00",
                "suffix_hex": "00",
                "service_type": "GROUP",
                "flags": {"group": True, "unique": False, "owner_node_type": "0", "permanent": True, "transient": False, "active": True, "conflict": False, "deregister": False, "raw": ""},
            }
            for _ in range(rng.randint(0, 3))
        ],
        "mac": "00:1a:2b:3c:4d:5e",
        "error": "",
    }


def _nmap_data(rng: random.Random) -> Any:
    return {
        "host": _rand_str(rng),
        "findings": [
            {
                "host": _rand_str(rng),
                "hostnames": [_rand_str(rng)],
                "port": rng.randint(1, 65535),
                "state": "open",
                "service": "http",
                "product": "Apache",
                "version": "2.4.41",
                "id": f"CVE-2024-{rng.randint(1000, 9999)}",
                "severity": "HIGH",
                "score": 7.5,
                "title": _rand_str(rng),
            }
            for _ in range(rng.randint(0, 3))
        ],
    }


def _ntp_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 123,
        "stratum": 3,
        "refid": "LOCAL",
        "root_delay": 0.001,
        "root_dispersion": 0.001,
        "reference_timestamp": "2024-01-01",
        "peer_count": 0,
        "reflector": False,
        "amplification_factor": 0,
        "version": 4,
        "error": "",
    }


def _oracle_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 1521,
        "version": "19.0.0.0.0",
        "error": "",
    }


def _osdetect_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "matches": [
            {
                "os": "Linux",
                "version": "5.15",
                "accuracy": 95,
                "ports": [22, 80, 443],
            }
            for _ in range(rng.randint(0, 2))
        ],
        "services": [],
        "error": "",
    }


def _ping_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "packets_sent": 4,
        "packets_received": rng.randint(0, 4),
        "packet_loss": rng.random() * 100,
        "min_rtt_ms": rng.random() * 10,
        "max_rtt_ms": rng.random() * 50,
        "avg_rtt_ms": rng.random() * 30,
        "error": "",
    }


def _postgresql_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 5432,
        "server_version": "15.0",
        "auth_type": "md5",
        "backend_pid": 1234,
        "error": "",
    }


def _radix_data(rng: random.Random) -> dict[str, object]:
    return {
        "cidrs": ["192.168.1.0/24", "192.168.2.0/24"],
        "merged": ["192.168.1.0/23"],
        "tree": {"network": "192.168.1.0/23", "children": []},
        "contains": [],
    }


def _redis_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 6379,
        "accessible": rng.choice([True, False]),
        "info": {"redis_version": "7.0.0", "os": "Linux", "role": "master", "connected_clients": "5"},
        "config": {"bind": "127.0.0.1", "requirepass": ""},
        "dangerous_findings": [],
        "error": "",
    }


def _resolve_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "records": {
            "A": [_rand_str(rng) for _ in range(rng.randint(0, 3))],
            "AAAA": [_rand_str(rng) for _ in range(rng.randint(0, 3))],
            "CNAME": [_rand_str(rng) for _ in range(rng.randint(0, 2))],
            "PTR": [_rand_str(rng) for _ in range(rng.randint(0, 2))],
        },
        "error": "",
    }


def _s3_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "buckets": [
            {
                "name": _rand_str(rng),
                "region": "us-east-1",
                "accessible": rng.choice([True, False]),
                "error": None,
            }
            for _ in range(rng.randint(0, 3))
        ],
        "error": "",
    }


def _scanner_data(rng: random.Random) -> dict[str, object]:
    details = [
        {"port": rng.randint(1, 65535), "protocol": "tcp", "open": rng.choice([True, False])}
        for _ in range(rng.randint(0, 6))
    ]
    return {
        "target": _rand_str(rng),
        "ports_scanned": len(details),
        "open_ports": [d["port"] for d in details if d["open"]],
        "details": details,
        "open_only": False,
        "service_detect": rng.choice([True, False]),
    }


def _service_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "results": [
            {
                "port": rng.randint(1, 65535),
                "service": rng.choice(["http", "ssh", "ftp"]),
                "banner": _rand_str(rng),
            }
            for _ in range(rng.randint(0, 4))
        ],
        "services_found": rng.randint(0, 4),
        "error": "",
    }


def _smb_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 445,
        "dialect": "3.1.1",
        "security_mode": "signing_enabled",
        "message_signing": "required",
        "ntlmssp": True,
        "server_guid": _rand_str(rng, 32),
        "capabilities": [],
        "negotiate_contexts": [],
        "error": "",
    }


def _smtp_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 25,
        "banner": _rand_str(rng),
        "ehlo": ["SIZE 10240000", "PIPELINING", "STARTTLS"],
        "starttls": rng.choice([True, False]),
        "open_relay": False,
        "vrfy_users": [],
        "version": "Postfix 3.5",
        "error": "",
    }


def _ssh_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 22,
        "banner": "SSH-2.0-OpenSSH_8.9",
        "kex_algorithms": ["curve25519-sha256"],
        "ciphers": ["aes256-ctr"],
        "macs": ["hmac-sha2-256"],
        "host_key_types": ["ssh-rsa"],
        "weak_algorithms": [],
        "error": "",
    }


def _ssl_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "host": _rand_str(rng),
        "port": 443,
        "subject": {"CN": _rand_str(rng)},
        "issuer": {"CN": _rand_str(rng)},
        "sans": [_rand_str(rng)],
        "not_before": "2024-01-01",
        "not_after": "2025-01-01",
        "signature_algorithm": "sha256WithRSAEncryption",
        "key_size": 2048,
        "chain_length": 2,
        "days_remaining": 365,
        "error": "",
    }


def _stale_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "stale": rng.choice([True, False]),
        "records": [
            {"type": "A", "name": _rand_str(rng), "value": _rand_str(rng), "resolves": rng.choice([True, False])}
            for _ in range(rng.randint(0, 3))
        ],
        "error": "",
    }


def _subdomains_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "all_results": [
            {
                "subdomain": _rand_str(rng),
                "hostname": _rand_str(rng),
                "ip": _rand_str(rng),
            }
            for _ in range(rng.randint(0, 4))
        ],
        "subdomains_tested": 10,
        "resolved_count": rng.randint(0, 4),
        "dnspython_available": True,
        "error": "",
    }


def _subtake_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "domain": _rand_str(rng),
        "all_results": [
            {
                "subdomain": _rand_str(rng),
                "hostname": _rand_str(rng),
                "cname": _rand_str(rng),
                "a_records": [_rand_str(rng)],
                "aaaa_records": [],
                "vulnerable": rng.choice([True, False]),
                "takeover": {"service": "AWS", "fingerprint": _rand_str(rng), "http_confirmed": False},
            }
            for _ in range(rng.randint(0, 3))
        ],
        "vulnerable_count": 0,
        "error": "",
    }


def _trace_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "hops": [
            {
                "hop": i,
                "ip": _rand_str(rng),
                "host": _rand_str(rng),
                "response_type": "SYN/ACK",
                "rtt_avg_ms": rng.random() * 100,
                "reached_destination": False,
            }
            for i in range(1, rng.randint(1, 5))
        ],
        "recursive_traces": [],
    }


def _urlcheck_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "normalized_target": _rand_str(rng),
        "summary": {
            "total_findings": 0,
            "web_checks_run": ["headers", "info_disclosure"],
            "fuzz_enabled": False,
            "ssl_checked": False,
        },
        "web": {
            "error": "",
            "security_headers": {"present": [], "missing": []},
            "information_disclosure": [],
        },
        "fuzz": {},
        "ssl": {},
    }


def _validate_data(rng: random.Random) -> dict[str, object]:
    return {
        "ports": [
            {"spec": "80,443", "valid": True, "ports": [80, 443], "count": 2},
            {"spec": "8000-9000", "valid": True, "ports": list(range(8000, 9001)), "count": 1001},
        ],
        "cidrs": [
            {"spec": "192.168.1.0/24", "valid": True, "network": {"canonical": "192.168.1.0/24"}},
        ],
        "summary": {"ports_specified": 2, "ports_valid": 2, "ports_total": 1003, "cidrs_specified": 1, "cidrs_valid": 1, "all_valid": True},
    }


def _version_data(rng: random.Random) -> dict[str, object]:
    return {
        "dependencies": {"click": "8.1.0", "pyyaml": "6.0", "dnspython": "2.0"},
        "git": {"commit": "a" * 40, "commit_date": "2024-01-01 00:00:00 +0000"},
    }


def _vuln_data(rng: random.Random) -> dict[str, object]:
    return {
        "target": _rand_str(rng),
        "findings": [
            {
                "id": f"CVE-2024-{rng.randint(1000, 9999)}",
                "kind": "service",
                "severity": rng.choice(["CRITICAL", "HIGH", "MEDIUM", "LOW"]),
                "product": _rand_str(rng),
                "version": _rand_str(rng),
                "port": rng.randint(1, 65535),
                "title": _rand_str(rng),
                "description": _rand_str(rng),
            }
            for _ in range(rng.randint(0, 4))
        ],
    }


_RECTANGULAR_FORMATTERS = (
    ("report", report.format_report_csv, _report_data),
    ("recon", recon.format_recon_report_csv, _recon_data),
    ("dns", dns.format_dns_report_csv, _dns_data),
    ("brute", brute.format_brute_report_csv, _brute_data),
    ("cert", cert.format_cert_report_csv, _cert_data),
    ("cidr", cidr.format_cidr_report_csv, _cidr_data),
    ("config", config.format_config_report_csv, _config_data),
    ("cve", cve.format_cve_report_csv, _cve_data),
    ("dnsbrute", dnsbrute.format_dnsbrute_report_csv, _dnsbrute_data),
    ("dnssec", dnssec.format_dnssec_report_csv, _dnssec_data),
    ("geo", geo.format_geo_report_csv, _geo_data),
    ("hash", hash_mod.format_hash_report_csv, _hash_data),
    ("check", hash_mod.format_check_report_csv, _check_data),
    ("jwt", jwt.format_jwt_report_csv, _jwt_data),
    ("ldap", ldap.format_ldap_report_csv, _ldap_data),
    ("mac", mac.format_mac_report_csv, _mac_data),
    ("memcached", memcached.format_memcached_report_csv, _memcached_data),
    ("mongodb", mongodb.format_mongodb_report_csv, _mongodb_data),
    ("mssql", mssql.format_mssql_report_csv, _mssql_data),
    ("mysql", mysql.format_mysql_report_csv, _mysql_data),
    ("netbios", netbios.format_netbios_report_csv, _netbios_data),
    ("nmap", nmap.format_nmap_report_csv, _nmap_data),
    ("ntp", ntp.format_ntp_report_csv, _ntp_data),
    ("oracle", oracle.format_oracle_report_csv, _oracle_data),
    ("osdetect", osdetect.format_osdetect_report_csv, _osdetect_data),
    ("ping", ping.format_ping_report_csv, _ping_data),
    ("postgresql", postgresql.format_postgresql_report_csv, _postgresql_data),
    ("radix", radix.format_radix_report_csv, _radix_data),
    ("redis", redis.format_redis_report_csv, _redis_data),
    ("resolve", resolve.format_resolve_report_csv, _resolve_data),
    ("s3", s3.format_s3_report_csv, _s3_data),
    ("scanner", scanner.format_scan_report_csv, _scanner_data),
    ("service", service.format_service_report_csv, _service_data),
    ("smb", smb.format_smb_report_csv, _smb_data),
    ("smtp", smtp.format_smtp_report_csv, _smtp_data),
    ("ssh", ssh.format_ssh_report_csv, _ssh_data),
    ("ssl", ssl.format_ssl_report_csv, _ssl_data),
    ("stale", stale.format_stale_report_csv, _stale_data),
    ("subdomains", subdomains.format_subdomains_report_csv, _subdomains_data),
    ("subtake", subtake.format_subtake_report_csv, _subtake_data),
    ("trace", trace.format_trace_report_csv, _trace_data),
    ("urlcheck", urlcheck.format_urlcheck_report_csv, _urlcheck_data),
    ("validate", validate.format_validate_report_csv, _validate_data),
    ("version", version.format_version_report_csv, _version_data),
    ("vuln", vuln.format_vuln_report_csv, _vuln_data),
)


def test_rectangular_csv_formatters_stay_rectangular() -> None:
    """Every row of a rectangular CSV formatter shares the header width."""
    rng = random.Random(20261128)
    for _ in range(100):
        for name, formatter, builder in _RECTANGULAR_FORMATTERS:
            data = builder(rng)
            _assert_rectangular(name, formatter(cast(Any, data)))


def test_rectangular_csv_formatters_empty_sections_stay_rectangular() -> None:
    """A report with empty sections still emits a rectangular document."""
    cases = {
        "report": report.format_report_csv({"scan": {"details": []}, "audit": {"results": []}}),
        "recon": recon.format_recon_report_csv({}),
        "dns": dns.format_dns_report_csv({"records": {}}),
        "brute": brute.format_brute_report_csv({"results": []}),
        "cert": cert.format_cert_report_csv({"subdomains": []}),
        "cidr": cidr.format_cidr_report_csv({}),
        "config": config.format_config_report_csv({"defaults": {}, "commands": {}}),
        "cve": cve.format_cve_report_csv({"cve_entries": []}),
        "dnsbrute": dnsbrute.format_dnsbrute_report_csv({"all_results": []}),
        "dnssec": dnssec.format_dnssec_report_csv({"dnskey": {}, "ds": {}}),
        "geo": geo.format_geo_report_csv({"geolocation": {}}),
        "hash": hash_mod.format_hash_report_csv({"results": []}),
        "check": hash_mod.format_check_report_csv({}),
        "jwt": jwt.format_jwt_report_csv({}),
        "ldap": ldap.format_ldap_report_csv({}),
        "mac": mac.format_mac_report_csv({}),
        "memcached": memcached.format_memcached_report_csv({}),
        "mongodb": mongodb.format_mongodb_report_csv({}),
        "mssql": mssql.format_mssql_report_csv({}),
        "mysql": mysql.format_mysql_report_csv({}),
        "netbios": netbios.format_netbios_report_csv({}),
        "nmap": nmap.format_nmap_report_csv(cast(Any, {"findings": []})),
        "ntp": ntp.format_ntp_report_csv({}),
        "oracle": oracle.format_oracle_report_csv({}),
        "osdetect": osdetect.format_osdetect_report_csv({}),
        "ping": ping.format_ping_report_csv({}),
        "postgresql": postgresql.format_postgresql_report_csv({}),
        "radix": radix.format_radix_report_csv({"cidrs": []}),
        "redis": redis.format_redis_report_csv({}),
        "resolve": resolve.format_resolve_report_csv({"records": {}}),
        "s3": s3.format_s3_report_csv({"buckets": []}),
        "scanner": scanner.format_scan_report_csv({"details": []}),
        "service": service.format_service_report_csv({"results": []}),
        "smb": smb.format_smb_report_csv({}),
        "smtp": smtp.format_smtp_report_csv({}),
        "ssh": ssh.format_ssh_report_csv({}),
        "ssl": ssl.format_ssl_report_csv({}),
        "stale": stale.format_stale_report_csv({}),
        "subdomains": subdomains.format_subdomains_report_csv({"all_results": []}),
        "subtake": subtake.format_subtake_report_csv({"all_results": []}),
        "trace": trace.format_trace_report_csv({"hops": []}),
        "urlcheck": urlcheck.format_urlcheck_report_csv({}),
        "validate": validate.format_validate_report_csv({"ports": [], "cidrs": []}),
        "version": version.format_version_report_csv({}),
        "vuln": vuln.format_vuln_report_csv({"findings": []}),
    }
    for name, csv_text in cases.items():
        _assert_rectangular(name, csv_text)


def test_json_formatters_emit_valid_json_for_rectangular_data() -> None:
    """The JSON siblings of the rectangular formatters emit valid JSON."""
    rng = random.Random(7)
    json_formatters = (
        (report.format_report_json, _report_data),
        (recon.format_recon_report_json, _recon_data),
        (dns.format_dns_report_json, _dns_data),
        (brute.format_brute_report_json, _brute_data),
        (cert.format_cert_report_json, _cert_data),
        (cidr.format_cidr_report_json, _cidr_data),
        (config.format_config_report_json, _config_data),
        (cve.format_cve_report_json, _cve_data),
        (dnsbrute.format_dnsbrute_report_json, _dnsbrute_data),
        (dnssec.format_dnssec_report_json, _dnssec_data),
        (geo.format_geo_report_json, _geo_data),
        (hash_mod.format_hash_report_json, _hash_data),
        (hash_mod.format_check_report_json, _check_data),
        (jwt.format_jwt_report_json, _jwt_data),
        (ldap.format_ldap_report_json, _ldap_data),
        (mac.format_mac_report_json, _mac_data),
        (memcached.format_memcached_report_json, _memcached_data),
        (mongodb.format_mongodb_report_json, _mongodb_data),
        (mssql.format_mssql_report_json, _mssql_data),
        (mysql.format_mysql_report_json, _mysql_data),
        (netbios.format_netbios_report_json, _netbios_data),
        (nmap.format_nmap_report_json, _nmap_data),
        (ntp.format_ntp_report_json, _ntp_data),
        (oracle.format_oracle_report_json, _oracle_data),
        (osdetect.format_osdetect_report_json, _osdetect_data),
        (ping.format_ping_report_json, _ping_data),
        (postgresql.format_postgresql_report_json, _postgresql_data),
        (radix.format_radix_report_json, _radix_data),
        (redis.format_redis_report_json, _redis_data),
        (resolve.format_resolve_report_json, _resolve_data),
        (s3.format_s3_report_json, _s3_data),
        (scanner.format_scan_report_json, _scanner_data),
        (service.format_service_report_json, _service_data),
        (smb.format_smb_report_json, _smb_data),
        (smtp.format_smtp_report_json, _smtp_data),
        (ssh.format_ssh_report_json, _ssh_data),
        (ssl.format_ssl_report_json, _ssl_data),
        (stale.format_stale_report_json, _stale_data),
        (subdomains.format_subdomains_report_json, _subdomains_data),
        (subtake.format_subtake_report_json, _subtake_data),
        (trace.format_trace_report_json, _trace_data),
        (urlcheck.format_urlcheck_report_json, _urlcheck_data),
        (validate.format_validate_report_json, _validate_data),
        (version.format_version_report_json, _version_data),
        (vuln.format_vuln_report_json, _vuln_data),
    )
    for _ in range(50):
        for formatter, builder in json_formatters:
            data = builder(rng)
            json.loads(formatter(cast(Any, data)))