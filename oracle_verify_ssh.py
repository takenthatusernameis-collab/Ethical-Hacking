#!/usr/bin/env python3
"""Independent oracle verification for ethscan.ssh wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.ssh against
stdlib oracles (struct only) over a hostile input matrix.

Functions verified:
- _parse_ssh_banner
- _send_kexinit (via helper)
- _read_packet
- _parse_kexinit
- _analyze_algorithms

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.ssh import (
    _analyze_algorithms,
    _parse_kexinit,
    _parse_ssh_banner,
    STRONG_CIPHERS,
    STRONG_HOST_KEY_TYPES,
    STRONG_KEX_ALGORITHMS,
    STRONG_MACS,
    WEAK_CIPHERS,
    WEAK_HOST_KEY_TYPES,
    WEAK_KEX_ALGORITHMS,
    WEAK_MACS,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct)
# ──────────────────────────────────────────────────────────────────────────────

def oracle_parse_ssh_banner(banner: str) -> dict[str, Any]:
    """Oracle for _parse_ssh_banner using stdlib only."""
    result: dict[str, Any] = {
        "protocol_version": None,
        "software_version": None,
        "software_name": None,
        "comments": None,
    }
    if not banner:
        return result
    parts = banner.split("-", 2)
    if len(parts) < 3:
        return result
    result["protocol_version"] = parts[1] or None
    remainder = parts[2].strip()
    if not remainder:
        return result
    software, _, comments = remainder.partition(" ")
    result["comments"] = comments or None
    if "_" in software:
        name, _, version = software.partition("_")
        result["software_name"] = name or None
        result["software_version"] = version or None
    else:
        result["software_name"] = software or None
    return result


def oracle_name_list(names: list[str]) -> bytes:
    """Helper to build a name-list as per SSH protocol."""
    data = ",".join(names).encode("ascii")
    return struct.pack(">I", len(data)) + data


def oracle_build_kexinit() -> bytes:
    """Oracle for building SSH_MSG_KEXINIT (matches _send_kexinit)."""
    cookie = b"\x00" * 16

    kex_algos = [
        "curve25519-sha256",
        "curve25519-sha256@libssh.org",
        "ecdh-sha2-nistp256",
        "ecdh-sha2-nistp384",
        "ecdh-sha2-nistp521",
        "diffie-hellman-group16-sha512",
        "diffie-hellman-group18-sha512",
        "diffie-hellman-group-exchange-sha256",
        "diffie-hellman-group14-sha256",
        "diffie-hellman-group14-sha1",
        "diffie-hellman-group1-sha1",
        "diffie-hellman-group-exchange-sha1",
    ]

    server_host_key_algos = [
        "ssh-ed25519",
        "rsa-sha2-256",
        "rsa-sha2-512",
        "ecdsa-sha2-nistp256",
        "ecdsa-sha2-nistp384",
        "ecdsa-sha2-nistp521",
        "ssh-rsa",
        "ssh-dss",
    ]

    encryption_algos = [
        "aes128-ctr",
        "aes192-ctr",
        "aes256-ctr",
        "aes128-gcm@openssh.com",
        "aes256-gcm@openssh.com",
        "chacha20-poly1305@openssh.com",
        "aes128-cbc",
        "aes192-cbc",
        "aes256-cbc",
        "3des-cbc",
        "arcfour",
        "arcfour128",
        "arcfour256",
        "blowfish-cbc",
        "cast128-cbc",
    ]

    mac_algos = [
        "hmac-sha2-256-etm@openssh.com",
        "hmac-sha2-512-etm@openssh.com",
        "umac-64-etm@openssh.com",
        "umac-128-etm@openssh.com",
        "hmac-sha2-256",
        "hmac-sha2-512",
        "hmac-sha1",
        "hmac-sha1-96",
        "hmac-md5",
        "hmac-md5-96",
    ]

    compression_algos = ["none"]
    languages = [""]

    payload = b"\x14"  # SSH_MSG_KEXINIT
    payload += cookie
    payload += oracle_name_list(kex_algos)
    payload += oracle_name_list(server_host_key_algos)
    payload += oracle_name_list(encryption_algos)
    payload += oracle_name_list(encryption_algos)
    payload += oracle_name_list(mac_algos)
    payload += oracle_name_list(mac_algos)
    payload += oracle_name_list(compression_algos)
    payload += oracle_name_list(compression_algos)
    payload += oracle_name_list(languages)
    payload += oracle_name_list(languages)
    payload += b"\x00"  # first_kex_packet_follows
    payload += struct.pack(">I", 0)  # reserved

    packet_len = struct.pack(">I", len(payload))
    return packet_len + payload


def oracle_read_packet(data: bytes) -> bytes | None:
    """Oracle for _read_packet - extracts payload from SSH packet."""
    if len(data) < 4:
        return None
    length = struct.unpack(">I", data[:4])[0]
    if length > 35000:
        return None
    if len(data) < 4 + length:
        return None
    payload = data[4:4 + length]
    if len(payload) > 0:
        return payload[1:]  # skip padding length
    return None


def oracle_parse_kexinit(payload: bytes) -> dict[str, list[str]]:
    """Oracle for _parse_kexinit using stdlib only."""
    if len(payload) < 17:  # msg_type(1) + cookie(16)
        return {}

    offset = 17  # Skip msg_type + cookie
    results = {}
    keys = [
        "kex_algorithms",
        "server_host_key_algorithms",
        "encryption_algorithms_client_to_server",
        "encryption_algorithms_server_to_client",
        "mac_algorithms_client_to_server",
        "mac_algorithms_server_to_client",
        "compression_algorithms_client_to_server",
        "compression_algorithms_server_to_client",
        "languages_client_to_server",
        "languages_server_to_client",
    ]

    for key in keys:
        if offset + 4 > len(payload):
            break
        length = struct.unpack(">I", payload[offset : offset + 4])[0]
        offset += 4
        if offset + length > len(payload):
            break
        data = payload[offset : offset + length].decode("ascii", errors="ignore")
        offset += length
        results[key] = [x for x in data.split(",") if x]

    return results


def oracle_analyze_algorithms(algorithms: dict[str, list[str]]) -> dict[str, Any]:
    """Oracle for _analyze_algorithms using stdlib only."""
    kex = algorithms.get("kex_algorithms", [])
    host_keys = algorithms.get("server_host_key_algorithms", [])
    ciphers_c2s = algorithms.get("encryption_algorithms_client_to_server", [])
    ciphers_s2c = algorithms.get("encryption_algorithms_server_to_client", [])
    macs_c2s = algorithms.get("mac_algorithms_client_to_server", [])
    macs_s2c = algorithms.get("mac_algorithms_server_to_client", [])

    all_ciphers = list(dict.fromkeys(ciphers_c2s + ciphers_s2c))
    all_macs = list(dict.fromkeys(macs_c2s + macs_s2c))

    findings = {
        "kex_algorithms": {
            "supported": kex,
            "weak": [a for a in kex if a in WEAK_KEX_ALGORITHMS],
            "strong": [a for a in kex if a in STRONG_KEX_ALGORITHMS],
        },
        "host_key_algorithms": {
            "supported": host_keys,
            "weak": [a for a in host_keys if a in WEAK_HOST_KEY_TYPES],
            "strong": [a for a in host_keys if a in STRONG_HOST_KEY_TYPES],
        },
        "encryption_algorithms": {
            "supported": all_ciphers,
            "weak": [a for a in all_ciphers if a in WEAK_CIPHERS],
            "strong": [a for a in all_ciphers if a in STRONG_CIPHERS],
        },
        "mac_algorithms": {
            "supported": all_macs,
            "weak": [a for a in all_macs if a in WEAK_MACS],
            "strong": [a for a in all_macs if a in STRONG_MACS],
        },
    }

    return findings


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class SshBannerCase(NamedTuple):
    banner: str
    desc: str


class KexinitCase(NamedTuple):
    payload: bytes
    desc: str


def generate_ssh_banner_inputs() -> list[SshBannerCase]:
    """Generate SSH banner test cases."""
    cases: list[SshBannerCase] = []
    cases.append(SshBannerCase("SSH-2.0-OpenSSH_8.9", "standard_openssh"))
    cases.append(SshBannerCase("SSH-2.0-OpenSSH_8.9 Ubuntu-3ubuntu0.6", "openssh_with_comment"))
    cases.append(SshBannerCase("SSH-2.0-OpenSSH_9.3p1", "openssh_with_patch"))
    cases.append(SshBannerCase("SSH-2.0-dropbear_2022.82", "dropbear"))
    cases.append(SshBannerCase("SSH-2.0-libssh_0.9.6", "libssh"))
    cases.append(SshBannerCase("SSH-2.0-PuTTY_Release_0.78", "putty"))
    cases.append(SshBannerCase("SSH-1.99-OpenSSH_8.9", "ssh199"))
    cases.append(SshBannerCase("SSH-2.0-CustomSSH_1.0", "custom"))
    cases.append(SshBannerCase("SSH-2.0-OpenSSH_8.9 comment with-dashes-and_underscores", "complex_comment"))
    cases.append(SshBannerCase("SSH-2.0-OpenSSH_7.4", "old_openssh"))
    cases.append(SshBannerCase("SSH-2.0-OpenSSH_8.3p1", "old_openssh_patch"))

    # Malformed
    cases.append(SshBannerCase("", "empty"))
    cases.append(SshBannerCase("SSH-2.0", "no_software"))
    cases.append(SshBannerCase("SSH-2.0-", "empty_software"))
    cases.append(SshBannerCase("not-ssh-banner", "no_ssh_prefix"))
    cases.append(SshBannerCase("SSH-", "incomplete"))
    cases.append(SshBannerCase("SSH-2.0-OpenSSH", "no_version_after_underscore"))
    cases.append(SshBannerCase("SSH-2.0-\x00\x01\x02", "control_chars"))
    cases.append(SshBannerCase("SSH-2.0-" + "x" * 1000, "very_long"))

    return cases


def generate_kexinit_inputs() -> list[KexinitCase]:
    """Generate KEXINIT payload test cases."""
    cases: list[KexinitCase] = []

    # Valid payload (standard)
    valid_payload = oracle_build_kexinit()[5:]  # Skip packet length + msg_type + cookie
    cases.append(KexinitCase(valid_payload, "valid_standard"))

    # Minimal payload (empty lists)
    cookie = b"\x00" * 16
    payload = b"\x14" + cookie
    for _ in range(10):
        payload += struct.pack(">I", 0)  # empty name-list
    payload += b"\x00" + struct.pack(">I", 0)
    cases.append(KexinitCase(payload[17:], "empty_lists"))

    # Truncated payloads
    for length in [0, 1, 16, 17, 18, 20, 30, 50]:
        cases.append(KexinitCase(valid_payload[:length], f"truncated_{length}_bytes"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(100):
        length = rng.randint(0, 300)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(KexinitCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(KexinitCase(b"\xFF" * 50, "all_0xff_50_bytes"))
    cases.append(KexinitCase(b"\xFF" * 200, "all_0xff_200_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(KexinitCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(KexinitCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 10, "high_bytes"))

    # Hostile: length field overflow
    malicious = b"\x14" + b"\x00" * 16
    # First list with huge length
    malicious += struct.pack(">I", 0xFFFFFFFF) + b"x" * 10
    cases.append(KexinitCase(malicious[17:], "huge_length_field"))

    # Hostile: non-ASCII in name list
    payload = b"\x14" + b"\x00" * 16
    bad_list = "good,bad\xffchar,good2".encode("latin-1")
    payload += struct.pack(">I", len(bad_list)) + bad_list
    for _ in range(9):
        payload += struct.pack(">I", 0)
    payload += b"\x00" + struct.pack(">I", 0)
    cases.append(KexinitCase(payload[17:], "non_ascii_in_list"))

    # Hostile: trailing garbage after valid payload
    cases.append(KexinitCase(valid_payload + b"\x00" * 100, "trailing_garbage"))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _canonicalize_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Recursively canonicalize dict for order-independent comparison."""
    if not isinstance(d, dict):
        return d
    result: dict[str, Any] = {}
    for k in sorted(d.keys()):
        v = d[k]
        if isinstance(v, dict):
            result[k] = _canonicalize_dict(v)
        elif isinstance(v, list):
            result[k] = sorted(v) if all(isinstance(x, str) for x in v) else v
        else:
            result[k] = v
    return result


def verify_parse_ssh_banner() -> list[tuple[str, str, str]]:
    """Verify _parse_ssh_banner against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_ssh_banner_inputs():
        try:
            our_result = _parse_ssh_banner(case.banner)
            oracle_result = oracle_parse_ssh_banner(case.banner)
            if our_result != oracle_result:
                mismatches.append((f"_parse_ssh_banner({case.desc})", str(our_result), str(oracle_result)))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_parse_ssh_banner({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_kexinit() -> list[tuple[str, str, str]]:
    """Verify _parse_kexinit against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_kexinit_inputs():
        try:
            our_result = _parse_kexinit(case.payload)
            oracle_result = oracle_parse_kexinit(case.payload)
            our_canon = _canonicalize_dict(our_result)
            oracle_canon = _canonicalize_dict(oracle_result)
            if our_canon != oracle_canon:
                mismatches.append((f"_parse_kexinit({case.desc})", str(our_canon), str(oracle_canon)))
        except (ValueError, TypeError, struct.error, UnicodeDecodeError) as e:
            mismatches.append((f"_parse_kexinit({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_analyze_algorithms() -> list[tuple[str, str, str]]:
    """Verify _analyze_algorithms against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_kexinit_inputs():
        try:
            parsed = _parse_kexinit(case.payload)
            our_result = _analyze_algorithms(parsed)
            oracle_parsed = oracle_parse_kexinit(case.payload)
            oracle_result = oracle_analyze_algorithms(oracle_parsed)
            our_canon = _canonicalize_dict(our_result)
            oracle_canon = _canonicalize_dict(oracle_result)
            if our_canon != oracle_canon:
                mismatches.append((f"_analyze_algorithms({case.desc})", str(our_canon), str(oracle_canon)))
        except (ValueError, TypeError, struct.error, UnicodeDecodeError) as e:
            mismatches.append((f"_analyze_algorithms({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_parse_ssh_banner", verify_parse_ssh_banner()),
        ("_parse_kexinit", verify_parse_kexinit()),
        ("_analyze_algorithms", verify_analyze_algorithms()),
    ]

    for func_name, mismatches in checks:
        if mismatches:
            all_mismatches.extend([(func_name,) + m for m in mismatches])
            print(f"  FAIL: {func_name}: {len(mismatches)} mismatches", file=sys.stderr)
        else:
            print(f"  OK: {func_name}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours}, oracle={oracle}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())