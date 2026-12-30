#!/usr/bin/env python3
"""Independent oracle verification for ethscan.vuln pure helpers.

Functions verified:
- parse_banner
- _version_tuple
- _pad_versions
- version_in_range
- match_service_vulns
- match_protocol_vulns
- match_cipher_vulns
- match_certificate_vulns
- _severity_rank
- _extract_hosts_from_banner
- _compute_password_hash
- _compute_peppered_hash
- _transform_banner
- _apply_salt_pepper_to_banner

Runs silently on success; exits non-zero on any mismatch.
"""

from __future__ import annotations

import hashlib
import hmac
import random
import re
import sys
from typing import cast

from ethscan.vuln import (
    BANNER_SIGNATURES,
    CIPHER_VULNS,
    CERTIFICATE_VULNS,
    PROTOCOL_VULNS,
    SERVICE_VULNS,
    _apply_salt_pepper_to_banner,
    _compute_password_hash,
    _compute_peppered_hash,
    _extract_hosts_from_banner,
    _pad_versions,
    _severity_rank,
    _transform_banner,
    _version_tuple,
    match_certificate_vulns,
    match_cipher_vulns,
    match_protocol_vulns,
    match_service_vulns,
    parse_banner,
    version_in_range,
)

random.seed(20261120)

mismatches = 0

SEVERITIES = ("critical", "high", "medium", "low")
_SEVERITY_RANK = {name: idx for idx, name in enumerate(reversed(SEVERITIES))}
_HASHLIB_ALGORITHMS = {"md5": "md5", "sha1": "sha1", "sha256": "sha256", "sha512": "sha512"}


def oracle_version_tuple(version: str) -> tuple[int, ...]:
    parts = re.findall(r"[0-9]+", str(version))
    values: list[int] = []
    for part in parts:
        try:
            values.append(int(part))
        except ValueError:
            return ()
    return tuple(values)


def oracle_pad_versions(
    left: tuple[int, ...], right: tuple[int, ...]
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    length = max(len(left), len(right))
    return (
        left + (0,) * (length - len(left)),
        right + (0,) * (length - len(right)),
    )


def oracle_version_in_range(version: str, spec: dict[str, object]) -> bool:
    parsed = oracle_version_tuple(version)
    if not parsed:
        return False

    if "version_min" in spec:
        minimum = oracle_version_tuple(str(spec["version_min"]))
        parsed_cmp, minimum_cmp = oracle_pad_versions(parsed, minimum)
        if spec.get("min_inclusive", True):
            if parsed_cmp < minimum_cmp:
                return False
        elif parsed_cmp <= minimum_cmp:
            return False

    if "version_max" in spec:
        maximum = oracle_version_tuple(str(spec["version_max"]))
        parsed_cmp, maximum_cmp = oracle_pad_versions(parsed, maximum)
        if spec.get("max_inclusive", True):
            if parsed_cmp > maximum_cmp:
                return False
        elif parsed_cmp >= maximum_cmp:
            return False

    return True


def oracle_parse_banner(banner: str) -> tuple[str | None, str | None]:
    for pattern, product in BANNER_SIGNATURES:
        match = pattern.search(banner)
        if match:
            return product, match.group(1)
    return None, None


def oracle_match_service_vulns(
    product: str | None, version: str | None, port: int | None = None
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    if not product or not version:
        return findings
    for entry in SERVICE_VULNS:
        if str(entry["product"]).lower() != str(product).lower():
            continue
        if oracle_version_in_range(version, entry):
            findings.append(
                {
                    "id": entry["id"],
                    "kind": entry["kind"],
                    "title": entry["title"],
                    "severity": entry["severity"],
                    "description": entry["description"],
                    "product": product,
                    "version": version,
                    "port": port,
                }
            )
    return findings


def oracle_match_protocol_vulns(
    supported_versions: list[str],
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for name in supported_versions:
        for entry in PROTOCOL_VULNS:
            if str(entry["protocol"]).lower() == str(name).lower():
                findings.append(
                    {
                        "id": entry["id"],
                        "kind": entry["kind"],
                        "title": entry["title"],
                        "severity": entry["severity"],
                        "description": entry["description"],
                        "protocol": name,
                    }
                )
    return findings


def oracle_match_cipher_vulns(
    supported_ciphers: list[str],
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for cipher in supported_ciphers:
        for entry in CIPHER_VULNS:
            pattern = cast(re.Pattern[str], entry["cipher_pattern"])
            if pattern.search(str(cipher)):
                findings.append(
                    {
                        "id": entry["id"],
                        "kind": entry["kind"],
                        "title": entry["title"],
                        "severity": entry["severity"],
                        "description": entry["description"],
                        "cipher": cipher,
                    }
                )
    return findings


def oracle_match_certificate_vulns(
    cert_data: object | None
) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    if not isinstance(cert_data, dict):
        return findings

    key_size = cert_data.get("key_size")
    signature = str(cert_data.get("signature_algorithm") or "").lower()

    for entry in CERTIFICATE_VULNS:
        check = entry["check"]
        if check == "key_size_below":
            if isinstance(key_size, int) and key_size < cast(int, entry["value"]):
                findings.append(
                    {
                        "id": entry["id"],
                        "kind": entry["kind"],
                        "title": entry["title"],
                        "severity": entry["severity"],
                        "description": entry["description"],
                        "key_size": key_size,
                    }
                )
        elif check == "signature_contains" and cast(str, entry["value"]) in signature:
            findings.append(
                {
                    "id": entry["id"],
                    "kind": entry["kind"],
                    "title": entry["title"],
                    "severity": entry["severity"],
                    "description": entry["description"],
                    "signature_algorithm": cert_data.get("signature_algorithm"),
                }
            )
    return findings


def oracle_severity_rank(level: str | None) -> int | None:
    if not level:
        return None
    return _SEVERITY_RANK.get(str(level).lower())


def oracle_extract_hosts_from_banner(banner: str) -> list[str]:
    hosts: list[str] = []
    seen: set[str] = set()

    hostname_pattern = re.compile(
        r"\b([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+)\b"
    )

    for match in hostname_pattern.finditer(banner):
        host = match.group(1).lower()
        if host not in seen and not host.startswith("www.") and len(host) > 3:
            seen.add(host)
            hosts.append(host)

    return hosts


def oracle_hashlib_name(algorithm: str) -> str | None:
    return _HASHLIB_ALGORITHMS.get(algorithm)


def oracle_compute_peppered_hash(text: str, algorithm: str, pepper: str) -> str:
    name = oracle_hashlib_name(algorithm)
    if name is None:
        raise ValueError(
            f"Algorithm '{algorithm}' does not support HMAC (peppered hashing)."
        )
    return hmac.new(
        pepper.encode("utf-8"),
        text.encode("utf-8"),
        name,
    ).hexdigest()


def oracle_compute_password_hash(
    text: str,
    algorithm: str,
    salt: str | None = None,
    pepper: str | None = None,
) -> str:
    if salt and pepper:
        name = oracle_hashlib_name(algorithm)
        if name is None:
            raise ValueError(
                f"Algorithm '{algorithm}' does not support HMAC (peppered hashing)."
            )
        return hmac.new(
            pepper.encode("utf-8"),
            (salt + text).encode("utf-8"),
            name,
        ).hexdigest()
    if salt:
        return hashlib.new(algorithm, (salt + text).encode("utf-8")).hexdigest()
    if pepper:
        return oracle_compute_peppered_hash(text, algorithm, pepper)
    return hashlib.new(algorithm, text.encode("utf-8")).hexdigest()


def oracle_transform_banner(
    banner: str,
    algorithm: str,
    salt: str | None = None,
    pepper: str | None = None,
) -> str:
    if not banner:
        return banner
    if salt and pepper:
        name = oracle_hashlib_name(algorithm)
        if name is None:
            raise ValueError(
                f"Algorithm '{algorithm}' does not support HMAC (peppered hashing)."
            )
        return hmac.new(
            pepper.encode("utf-8"),
            (salt + banner).encode("utf-8"),
            name,
        ).hexdigest()
    if salt:
        return hashlib.new(algorithm, (salt + banner).encode("utf-8")).hexdigest()
    if pepper:
        return oracle_compute_peppered_hash(banner, algorithm, pepper)
    return banner


def oracle_apply_salt_pepper_to_banner(
    banner: str,
    salt: str | None,
    pepper: str | None,
    algorithm: str,
) -> str:
    if not salt and not pepper:
        return banner
    try:
        return oracle_compute_password_hash(banner, algorithm, salt=salt, pepper=pepper)
    except ValueError:
        return banner


def gen_banner_cases() -> list[str]:
    cases = [
        "",
        "SSH-2.0-OpenSSH_7.2p2",
        "SSH-2.0-OpenSSH_7.9p1",
        "220 ProFTPD 1.3.5a Server",
        "220 vsFTPd 2.3.4",
        "220 Pure-FTPd 1.0.47",
        "220 FileZilla Server 0.9.60",
        "Dovecot 2.3.16",
        "220 Postfix 3.4.0",
        "220 Exim 4.92",
        "SSH-2.0-OpenSSH_5.4",
        "SSH-2.0-OpenSSH_7.3",
        "SSH-2.0-OpenSSH_7.7",
        "SSH-2.0-OpenSSH_7.2",
        "ProFTPD 1.3.0",
        "ProFTPD 1.3.5",
        "vsftpd 2.3.4",
        "random text without version",
        "OpenSSH_9.0",
        "Apache/2.4.41",
        "nginx/1.18.0",
        "Microsoft-IIS/10.0",
        "SSH-2.0-dropbear_2020.79",
        "OpenSSH_for_Windows_8.6",
    ]
    for _ in range(1000):
        cases.append(random.choice([
            f"SSH-2.0-OpenSSH_{random.randint(5,9)}.{random.randint(0,9)}p{random.randint(0,9)}",
            f"ProFTPD {random.randint(1,2)}.{random.randint(3,5)}.{random.randint(0,9)}",
            f"vsFTPd {random.randint(2,3)}.{random.randint(0,9)}.{random.randint(0,9)}",
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789_ ", k=random.randint(1, 50))),
        ]))
    return cases


def gen_version_cases() -> list[tuple[str, dict[str, object]]]:
    cases: list[tuple[str, dict[str, object]]] = [
        ("7.2", {}),
        ("7.2p2", {}),
        ("1.3.5", {}),
        ("2.3.4", {}),
        ("5.4", {"version_min": "5.4", "min_inclusive": True}),
        ("7.3", {"version_max": "7.3", "max_inclusive": False}),
        ("7.7", {"version_max": "7.7", "max_inclusive": False}),
        ("7.2", {"version_max": "7.2", "max_inclusive": False}),
        ("1.3.0", {"version_min": "1.3.0", "min_inclusive": True}),
        ("1.3.5", {"version_min": "1.3.0", "min_inclusive": True, "version_max": "1.3.5", "max_inclusive": True}),
        ("2.3.4", {"version_min": "2.3.4", "min_inclusive": True, "version_max": "2.3.4", "max_inclusive": True}),
        ("9.9.9", {"version_min": "5.4", "version_max": "7.3"}),
        ("abc", {"version_min": "1.0"}),
        ("", {"version_min": "1.0"}),
        ("4300".join("9" for _ in range(5000)), {}),
    ]
    for _ in range(2000):
        v = ".".join(str(random.randint(0, 20)) for _ in range(random.randint(1, 5)))
        spec: dict[str, object] = {}
        if random.random() < 0.5:
            spec["version_min"] = ".".join(str(random.randint(0, 10)) for _ in range(random.randint(1, 3)))
            spec["min_inclusive"] = random.choice([True, False])
        if random.random() < 0.5:
            spec["version_max"] = ".".join(str(random.randint(0, 10)) for _ in range(random.randint(1, 3)))
            spec["max_inclusive"] = random.choice([True, False])
        cases.append((v, spec))
    return cases


def gen_service_cases() -> list[tuple[str | None, str | None, int | None]]:
    cases = [
        (None, None, None),
        ("", "1.0", None),
        ("OpenSSH", None, 22),
        (None, "7.2", 22),
        ("OpenSSH", "7.2p2", 22),
        ("ProFTPD", "1.3.5", 21),
        ("vsftpd", "2.3.4", 21),
        ("unknown", "1.0", 80),
        ("OpenSSH", "9.9", 22),
    ]
    products = ["OpenSSH", "ProFTPD", "vsftpd", "Pure-FTPd", "FileZilla", "Dovecot", "Postfix", "Exim", "unknown"]
    for _ in range(1000):
        cases.append((
            random.choice(products + [None, ""]),
            ".".join(str(random.randint(0, 10)) for _ in range(random.randint(1, 4))) if random.random() < 0.8 else None,
            random.choice([21, 22, 25, 80, 443, 993, 995, None]),
        ))
    return cases


def gen_protocol_cases() -> list[list[str]]:
    cases = [
        [],
        ["SSLv3"],
        ["TLSv1"],
        ["TLSv1_1"],
        ["TLSv1_2"],
        ["TLSv1_3"],
        ["SSLv3", "TLSv1", "TLSv1_1", "TLSv1_2"],
    ]
    protocols = ["SSLv3", "TLSv1", "TLSv1_1", "TLSv1_2", "TLSv1_3", "DTLSv1_2"]
    for _ in range(500):
        cases.append(random.sample(protocols, random.randint(0, len(protocols))))
    return cases


def gen_cipher_cases() -> list[list[str]]:
    cases = [
        [],
        ["RC4-SHA"],
        ["DES-CBC3-SHA"],
        ["NULL-MD5"],
        ["EXP-RC4-MD5"],
        ["AES128-GCM-SHA256", "AES256-GCM-SHA384"],
        ["RC4-SHA", "DES-CBC3-SHA", "NULL-MD5", "EXP-RC4-MD5"],
    ]
    ciphers = [
        "RC4-SHA", "RC4-MD5", "DES-CBC3-SHA", "DES-CBC-SHA",
        "NULL-MD5", "NULL-SHA", "EXP-RC4-MD5", "EXP-DES-CBC-SHA",
        "AES128-GCM-SHA256", "AES256-GCM-SHA384", "CHACHA20-POLY1305",
    ]
    for _ in range(500):
        cases.append(random.sample(ciphers, random.randint(0, len(ciphers))))
    return cases


def gen_cert_cases() -> list[object]:
    cases: list[object] = [
        None,
        {},
        {"key_size": 1024},
        {"key_size": 2048},
        {"key_size": 4096},
        {"signature_algorithm": "md5"},
        {"signature_algorithm": "sha1"},
        {"signature_algorithm": "sha256"},
        {"key_size": 1024, "signature_algorithm": "sha256WithRSAEncryption"},
        {"key_size": 4096, "signature_algorithm": "md5WithRSAEncryption"},
        "not a dict",
        42,
        [],
    ]
    for _ in range(500):
        d = {}
        if random.random() < 0.7:
            d["key_size"] = random.choice([512, 1024, 2048, 3072, 4096, 8192, "not-int"])
        if random.random() < 0.7:
            d["signature_algorithm"] = random.choice([
                "md5WithRSAEncryption", "sha1WithRSAEncryption", "sha256WithRSAEncryption",
                "sha384WithRSAEncryption", "sha512WithRSAEncryption", "ecdsa-with-SHA256",
                "not-an-alg", None, 123,
            ])
        cases.append(d)
    return cases


def gen_severity_cases() -> list[str | None]:
    cases = [None, "", "critical", "high", "medium", "low", "unknown", "CRITICAL", "High", "Medium", "LOW"]
    for _ in range(500):
        cases.append(random.choice(["critical", "high", "medium", "low", "unknown", "CRITICAL", "High", ""]))
    return cases


def gen_host_banner_cases() -> list[str]:
    cases = [
        "",
        "SSH-2.0-OpenSSH_7.2p2 Ubuntu-4ubuntu2.8",
        "220 example.com ESMTP Postfix 3.4.0",
        "220 mail.example.org ESMTP",
        "Hello world",
        "Server: nginx/1.18.0",
        "X-Powered-By: PHP/7.4.3",
        "www.example.com",
        "sub.domain.example.com",
        "a.b",
        "192.168.1.1",
        "2001:db8::1",
        "Host: example.com:8080",
    ]
    for _ in range(500):
        cases.append("".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789.-: ", k=random.randint(1, 100))))
    return cases


def gen_hash_cases() -> list[tuple[str, str | None, str | None, str]]:
    cases = [
        ("test", None, None, "sha256"),
        ("test", "salt", None, "sha256"),
        ("test", None, "pepper", "sha256"),
        ("test", "salt", "pepper", "sha256"),
        ("", None, None, "md5"),
        ("", "salt", "pepper", "sha512"),
        ("long" * 100, "salt", "pepper", "sha1"),
    ]
    algorithms = ["md5", "sha1", "sha256", "sha512"]
    for _ in range(1000):
        cases.append((
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=random.randint(0, 50))),
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(0, 10))) if random.random() < 0.5 else None,
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(0, 10))) if random.random() < 0.5 else None,
            random.choice(algorithms),
        ))
    return cases


def gen_transform_cases() -> list[tuple[str, str | None, str | None, str]]:
    cases = [
        ("", None, None, "sha256"),
        ("banner", None, None, "sha256"),
        ("banner", "salt", None, "sha256"),
        ("banner", None, "pepper", "sha256"),
        ("banner", "salt", "pepper", "sha256"),
    ]
    algorithms = ["md5", "sha1", "sha256", "sha512"]
    for _ in range(1000):
        cases.append((
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=random.randint(0, 50))),
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(0, 10))) if random.random() < 0.5 else None,
            "".join(random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(0, 10))) if random.random() < 0.5 else None,
            random.choice(algorithms),
        ))
    return cases


def main() -> int:
    global mismatches

    a: object
    b: object

    print("Testing parse_banner...")
    for banner in gen_banner_cases():
        a = parse_banner(banner)
        b = oracle_parse_banner(banner)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH parse_banner: {repr(banner)[:100]} impl={a} oracle={b}")

    print("Testing _version_tuple...")
    for version in [c[0] for c in gen_version_cases()]:
        a = _version_tuple(version)
        b = oracle_version_tuple(version)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _version_tuple: {repr(version)} impl={a} oracle={b}")

    print("Testing _pad_versions...")
    for left in [(), (1,), (1, 2), (1, 2, 3), (10, 20, 30, 40)]:
        for right in [(), (1,), (1, 2), (1, 2, 3), (5, 5, 5, 5, 5)]:
            a = _pad_versions(left, right)
            b = oracle_pad_versions(left, right)
            if a != b:
                mismatches += 1
                if mismatches <= 5:
                    print(f"MISMATCH _pad_versions: {left} {right} impl={a} oracle={b}")

    print("Testing version_in_range...")
    for version, spec in gen_version_cases():
        a = version_in_range(version, spec)
        b = oracle_version_in_range(version, spec)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH version_in_range: {version} {spec} impl={a} oracle={b}")

    print("Testing match_service_vulns...")
    for svc_product, svc_version, svc_port in gen_service_cases():
        a = match_service_vulns(svc_product, svc_version, svc_port)
        b = oracle_match_service_vulns(svc_product, svc_version, svc_port)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH match_service_vulns: {svc_product} {svc_version} {svc_port} impl={a} oracle={b}")

    print("Testing match_protocol_vulns...")
    for versions in gen_protocol_cases():
        a = match_protocol_vulns(versions)
        b = oracle_match_protocol_vulns(versions)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH match_protocol_vulns: {versions} impl={a} oracle={b}")

    print("Testing match_cipher_vulns...")
    for ciphers in gen_cipher_cases():
        a = match_cipher_vulns(ciphers)
        b = oracle_match_cipher_vulns(ciphers)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH match_cipher_vulns: {ciphers} impl={a} oracle={b}")

    print("Testing match_certificate_vulns...")
    for cert in gen_cert_cases():
        a = match_certificate_vulns(cert)
        b = oracle_match_certificate_vulns(cert)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH match_certificate_vulns: {cert} impl={a} oracle={b}")

    print("Testing _severity_rank...")
    for sev in gen_severity_cases():
        a = _severity_rank(sev)
        b = oracle_severity_rank(sev)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _severity_rank: {sev} impl={a} oracle={b}")

    print("Testing _extract_hosts_from_banner...")
    for banner in gen_host_banner_cases():
        a = _extract_hosts_from_banner(banner)
        b = oracle_extract_hosts_from_banner(banner)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _extract_hosts_from_banner: {repr(banner)[:100]} impl={a} oracle={b}")

    print("Testing _compute_password_hash...")
    for text, salt, pepper, alg in gen_hash_cases():
        try:
            a = _compute_password_hash(text, alg, salt=salt, pepper=pepper)
        except ValueError:
            a = "VALUE_ERROR"
        try:
            b = oracle_compute_password_hash(text, alg, salt=salt, pepper=pepper)
        except ValueError:
            b = "VALUE_ERROR"
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _compute_password_hash: {text} {salt} {pepper} {alg} impl={a} oracle={b}")

    print("Testing _compute_peppered_hash...")
    for text, _, pepper, alg in gen_hash_cases():
        if pepper is None:
            continue
        try:
            a = _compute_peppered_hash(text, alg, pepper)
        except ValueError:
            a = "VALUE_ERROR"
        try:
            b = oracle_compute_peppered_hash(text, alg, pepper)
        except ValueError:
            b = "VALUE_ERROR"
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _compute_peppered_hash: {text} {pepper} {alg} impl={a} oracle={b}")

    print("Testing _transform_banner...")
    for banner, salt, pepper, alg in gen_transform_cases():
        try:
            a = _transform_banner(banner, alg, salt=salt, pepper=pepper)
        except ValueError:
            a = "VALUE_ERROR"
        try:
            b = oracle_transform_banner(banner, alg, salt=salt, pepper=pepper)
        except ValueError:
            b = "VALUE_ERROR"
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _transform_banner: {banner} {salt} {pepper} {alg} impl={a} oracle={b}")

    print("Testing _apply_salt_pepper_to_banner...")
    for banner, salt, pepper, alg in gen_transform_cases():
        a = _apply_salt_pepper_to_banner(banner, salt, pepper, alg)
        b = oracle_apply_salt_pepper_to_banner(banner, salt, pepper, alg)
        if a != b:
            mismatches += 1
            if mismatches <= 5:
                print(f"MISMATCH _apply_salt_pepper_to_banner: {banner} {salt} {pepper} {alg} impl={a} oracle={b}")

    if mismatches:
        print(f"\nFAIL: {mismatches} mismatches")
        return 1
    print("\nALL VERIFICATIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())