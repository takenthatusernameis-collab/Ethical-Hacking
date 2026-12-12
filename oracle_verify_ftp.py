#!/usr/bin/env python3
"""Independent oracle verification for ethscan.ftp pure helpers.

This script verifies the pure helper functions in ethscan.ftp against
stdlib oracles over a hostile input matrix.

Functions verified:
- _assess_ftp_version
- _normalize_findings

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import re
import sys
from typing import Any, NamedTuple

from ethscan.ftp import _assess_ftp_version, _normalize_findings

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

_FTP_VERSION_RE = re.compile(
    r"\b(?:vsFTPd|ProFTPD|FileZilla|Pure-FTPd|Microsoft FTP)\b[^\d]{0,30}(\d+(?:\.\d+){0,2})",
    re.IGNORECASE,
)


def oracle_assess_ftp_version(banner: str | None) -> list[str]:
    """Oracle for _assess_ftp_version using stdlib only."""
    findings: list[str] = []
    if not banner:
        return findings
    match = _FTP_VERSION_RE.search(banner)
    if not match:
        return findings
    version = match.group(1)
    major = int(version.split(".")[0])
    findings.append(f"FTP server version: {version}")
    if major < 3:
        findings.append(
            f"Old FTP server version detected (version {version}; "
            "out of support, may lack security updates)"
        )
    return findings


def oracle_normalize_findings(findings: Any) -> list[object]:
    """Oracle for _normalize_findings using stdlib only."""
    if not isinstance(findings, (list, tuple)):
        return []
    return list(findings)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class AssessVersionCase(NamedTuple):
    banner: str | None
    desc: str


class NormalizeFindingsCase(NamedTuple):
    findings: Any
    desc: str


def generate_assess_ftp_version_inputs() -> list[AssessVersionCase]:
    """Generate a comprehensive matrix of FTP banner strings."""
    cases: list[AssessVersionCase] = []

    # None and empty
    cases.extend([
        AssessVersionCase(None, "none"),
        AssessVersionCase("", "empty"),
        AssessVersionCase("   ", "whitespace"),
    ])

    # Modern versions (major >= 3, should not flag)
    modern_versions = [
        "220 (vsFTPd 3.0.3)",
        "220 (vsFTPd 3.0.5)",
        "220 ProFTPD 1.3.5 Server",
        "220 ProFTPD 1.3.7 Server",
        "220 FileZilla 3.0.0",
        "220 FileZilla 3.1.0",
        "220 Pure-FTPd 3.0.0",
        "220 Pure-FTPd 3.1.1",
        "220 Microsoft FTP 3.0",
        "220 Microsoft FTP 3.5",
        # Bare single-component majors are reported (major >= 3: not flagged).
        "220 (vsFTPd 3)",
        "220 Microsoft FTP 7",
    ]
    for banner in modern_versions:
        # Extract server name for desc
        server = banner.split()[1] if len(banner.split()) > 1 else "server"
        version = banner.split()[-1].strip(")")
        cases.append(AssessVersionCase(banner, f"modern_{server}_{version}"))

    # Old versions (major < 3, should flag)
    old_versions = [
        "220 (vsFTPd 2.3.4)",
        "220 (vsFTPd 2.0.0)",
        "220 ProFTPD 1.2.0 Server",
        "220 FileZilla 2.0.0",
        "220 Pure-FTPd 1.0.0",
        "220 Microsoft FTP 2.0",
        # Bare single-component majors below 3 are reported and flagged.
        "220 (vsFTPd 2)",
        "220 ProFTPD 1 Server",
    ]
    for banner in old_versions:
        server = banner.split()[1] if len(banner.split()) > 1 else "server"
        version = banner.split()[-1].strip(")")
        cases.append(AssessVersionCase(banner, f"old_{server}_{version}"))

    # Case insensitive
    cases.extend([
        AssessVersionCase("220 (VSFTPD 2.3.4)", "case_upper"),
        AssessVersionCase("220 (vsftpd 2.3.4)", "case_lower"),
        AssessVersionCase("220 ProFTPD 1.3.5 server", "case_mixed"),
    ])

    # No version in banner
    cases.extend([
        AssessVersionCase("220 Welcome to FTP server", "no_version"),
        AssessVersionCase("220 FTP server ready", "generic"),
        AssessVersionCase("220 192.168.1.1 FTP server", "ip_address_not_version"),
    ])

    # Unknown server with version (should not flag)
    cases.extend([
        AssessVersionCase("220 UnknownFTP 2.0.0", "unknown_server_with_version"),
        AssessVersionCase("220 CustomFTP 1.0", "custom_server"),
    ])

    # IPv4 addresses in banner (should not be mistaken for versions)
    cases.extend([
        AssessVersionCase("220 192.168.1.1 FTP server", "ipv4_in_banner"),
        AssessVersionCase("220 (vsFTPd 3.0.3) 192.168.1.1", "ipv4_with_version"),
    ])

    # Hostile: control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        cases.append(AssessVersionCase(f"220 (vsFTPd 3.0.3){c}", f"control_{ord(c)}_suffix"))
        cases.append(AssessVersionCase(f"220 (vsFTPd 3.0.{c}3)", f"control_{ord(c)}_in_version"))

    # Hostile: very long banner
    cases.append(AssessVersionCase("220 " + "x" * 10000 + " (vsFTPd 3.0.3)", "very_long"))

    # Random banners
    rng = random.Random(20261205 + 3)
    servers = ["vsFTPd", "ProFTPD", "FileZilla", "Pure-FTPd", "Microsoft FTP"]
    templates = [
        "220 ({server} {version})",
        "220 {server} {version} Server",
        "220 {server} FTP Server {version}",
    ]
    for _ in range(500):
        server = rng.choice(servers)
        major = rng.randint(0, 5)
        minor = rng.randint(0, 9)
        patch = rng.randint(0, 9)
        shape = rng.random()
        if shape < 1 / 3:
            version = f"{major}"
        elif shape < 2 / 3:
            version = f"{major}.{minor}"
        else:
            version = f"{major}.{minor}.{patch}"
        template = rng.choice(templates)
        banner = template.format(server=server, version=version)
        if rng.random() < 0.1:
            pos = rng.randint(0, len(banner) - 1)
            c = rng.choice(controls)
            banner = banner[:pos] + c + banner[pos:]
        cases.append(AssessVersionCase(banner, f"random_{server}_{version}"))

    return cases


def generate_normalize_findings_inputs() -> list[NormalizeFindingsCase]:
    """Generate a comprehensive matrix of findings inputs."""
    cases: list[NormalizeFindingsCase] = []

    # Valid lists and tuples
    cases.extend([
        NormalizeFindingsCase([], "empty_list"),
        NormalizeFindingsCase((), "empty_tuple"),
        NormalizeFindingsCase(["finding1", "finding2"], "list_strings"),
        NormalizeFindingsCase(("finding1", "finding2"), "tuple_strings"),
        NormalizeFindingsCase([1, 2, 3], "list_ints"),
        NormalizeFindingsCase([{"a": 1}, {"b": 2}], "list_dicts"),
        NormalizeFindingsCase([None, "x", 42], "mixed_types"),
    ])

    # Non-list/tuple values (should normalize to empty list)
    cases.extend([
        NormalizeFindingsCase(None, "none"),
        NormalizeFindingsCase("string", "string"),
        NormalizeFindingsCase(42, "int"),
        NormalizeFindingsCase(3.14, "float"),
        NormalizeFindingsCase(True, "bool_true"),
        NormalizeFindingsCase(False, "bool_false"),
        NormalizeFindingsCase({}, "empty_dict"),
        NormalizeFindingsCase({"a": 1}, "dict"),
        NormalizeFindingsCase(set(), "empty_set"),
        NormalizeFindingsCase({1, 2}, "set"),
        NormalizeFindingsCase(object(), "object"),
    ])

    # Nested structures
    cases.extend([
        NormalizeFindingsCase([[], []], "list_of_empty_lists"),
        NormalizeFindingsCase([["nested"]], "nested_list"),
    ])

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_assess_ftp_version() -> list[tuple[str, str, str]]:
    """Verify _assess_ftp_version against oracle."""
    mismatches = []
    for case in generate_assess_ftp_version_inputs():
        try:
            our_result = _assess_ftp_version(case.banner)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_assess_ftp_version(case.banner)

        # Compare as sorted lists for deterministic comparison
        our_sorted = sorted(our_result) if isinstance(our_result, list) else our_result
        oracle_sorted = sorted(oracle_result) if isinstance(oracle_result, list) else oracle_result

        if our_sorted != oracle_sorted:
            mismatches.append((case.desc, str(our_sorted), str(oracle_sorted)))

    return mismatches


def verify_normalize_findings() -> list[tuple[str, str, str]]:
    """Verify _normalize_findings against oracle."""
    mismatches = []
    for case in generate_normalize_findings_inputs():
        try:
            our_result = _normalize_findings(case.findings)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_normalize_findings(case.findings)

        # Compare as lists (order matters for list inputs)
        if our_result != oracle_result:
            mismatches.append((case.desc, str(our_result), str(oracle_result)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_assess_ftp_version", verify_assess_ftp_version()),
        ("_normalize_findings", verify_normalize_findings()),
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