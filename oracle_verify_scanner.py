#!/usr/bin/env python3
"""Independent oracle verification for ethscan.scanner pure helpers.

This script verifies the pure helper functions in ethscan.scanner against
stdlib oracles over a hostile input matrix.

Functions verified:
- parse_port_range (against a from-scratch port specification parser)
- resolve_port_list (against a from-scratch port specification parser with profile support)

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import sys
from typing import Any

from ethscan.scanner import (
    PortSpecError,
    parse_port_range,
    resolve_port_list,
    COMMON_PORTS,
    FAST_PORTS,
    FULL_PORTS,
    get_profile_ports,
    get_all_ports,
)

MAX_PORT = 65535


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

def oracle_parse_port_range(port_spec: str) -> list[int]:
    """Oracle for parse_port_range using stdlib only.

    Returns the sorted list of unique ports on success,
    raises PortSpecError on failure.
    """
    ports_set: set[int] = set()
    for part in port_spec.split(","):
        part = part.strip()
        if not part:
            raise PortSpecError(f"Empty port token in specification: {port_spec!r}")
        if "-" in part:
            start_str, end_str = part.split("-", 1)
            start_str = start_str.strip()
            end_str = end_str.strip()
            if not start_str or not end_str:
                raise PortSpecError(f"Invalid range {part!r}: missing start or end")
            try:
                start = int(start_str)
                end = int(end_str)
            except ValueError as err:
                raise PortSpecError(f"Invalid port number in range {part!r}") from err
            if start > end:
                raise PortSpecError(f"Invalid range {part!r}: start ({start}) > end ({end})")
            if not (0 <= start <= MAX_PORT and 0 <= end <= MAX_PORT):
                raise PortSpecError(f"Port out of range (0-{MAX_PORT}) in range {part!r}")
            ports_set.update(range(start, end + 1))
        else:
            try:
                port = int(part)
            except ValueError as err:
                raise PortSpecError(f"Invalid port number {part!r}") from err
            if not (0 <= port <= MAX_PORT):
                raise PortSpecError(f"Port {port} out of range (0-{MAX_PORT})")
            ports_set.add(port)
    return sorted(ports_set)


def oracle_resolve_port_list(ports: str, profile: str | None = None) -> list[int]:
    """Oracle for resolve_port_list using stdlib only.

    Returns the sorted list of unique ports on success,
    raises PortSpecError or ValueError on failure.
    """
    ports_spec = ports.lower()
    if profile:
        profile_key = profile.lower()
        if ports_spec == "common":
            if profile_key == "fast":
                return list(FAST_PORTS)
            elif profile_key == "normal":
                return list(COMMON_PORTS)
            elif profile_key == "full":
                return list(FULL_PORTS)
            else:
                raise ValueError(f"Unknown profile: {profile}. Valid profiles: {', '.join(sorted(['fast', 'normal', 'full']))}")
        if ports_spec == "all":
            return list(range(1, 65536))
    if ports_spec == "common":
        return list(COMMON_PORTS)
    if ports_spec == "all":
        return list(range(1, 65536))
    return oracle_parse_port_range(ports)


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_hostile_port_specs() -> list[str]:
    """Generate a comprehensive matrix of hostile port specification strings."""
    specs = []

    # Empty/whitespace
    specs.extend(["", "   ", "\t\n", " \t \n "])

    # Single ports (valid)
    specs.extend(["0", "1", "80", "443", "8080", "65535"])

    # Single ports (invalid)
    specs.extend(["-1", "65536", "99999", "notaport", "1.5", " ", "\t", "\n", "80\x00", "①②③"])

    # Unicode digits (accepted by Python's int())
    specs.extend(["１２３", "٠١٢", "०१२"])

    # Comma-separated lists
    specs.extend([
        "80,443",
        "80,443,8080",
        "20,21,22,23,25,53,80,110,111,135,139,143,443,445,993,995,1723,3306,3389,5432,5900,8080,8443,8888",
        "80, 443",
        "80 ,443",
        " 80 , 443 ",
    ])

    # Ranges (valid)
    specs.extend([
        "1-100",
        "8000-9000",
        "80-80",
        "0-65535",
        "1-1,2-2,3-3",
    ])

    # Ranges (invalid)
    specs.extend([
        "100-1",           # inverted
        "80-",             # missing end
        "-80",             # missing start
        "80--80",          # double dash
        "65536-65536",     # out of range
        "-1-10",           # negative start
        "10--1",           # negative end
        "abc-def",         # non-numeric
        "1.5-2.5",         # float
        "80- 90",          # space in range
    ])

    # Mixed valid/invalid
    specs.extend([
        "80,invalid,443",
        "80,99999,443",
        "80,1-100,443",
        "80,100-1,443",
    ])

    # Empty tokens
    specs.extend([
        "80,,443",
        ",80,443",
        "80,443,",
        ",",
        ",,",
    ])

    # Very long specifications
    specs.extend([
        "80," + ",".join(str(i) for i in range(1000)),
        ",".join(f"{i}-{i+10}" for i in range(0, 65535, 1000)),
    ])

    # Random generated
    rng = random.Random(20261128)
    for _ in range(2000):
        num_parts = rng.randint(1, 10)
        parts = []
        for _ in range(num_parts):
            if rng.random() < 0.6:
                # Single port
                port = rng.randint(-1000, 70000)
                parts.append(str(port))
            else:
                # Range
                start = rng.randint(-1000, 70000)
                end = rng.randint(-1000, 70000)
                parts.append(f"{start}-{end}")
        specs.append(",".join(parts))

    return specs


def generate_hostile_port_specs_with_profiles() -> list[tuple[str, str | None]]:
    """Generate hostile (ports, profile) pairs."""
    pairs: list[tuple[str, str | None]] = []

    # No profile
    for spec in generate_hostile_port_specs():
        pairs.append((spec, None))

    # With profiles
    profiles = ["fast", "normal", "full", "FAST", "NORMAL", "FULL", "Fast", "invalid", "unknown", ""]
    keywords = ["common", "all", "COMMON", "ALL", "Common", "All"]

    for profile in profiles:
        for keyword in keywords:
            pairs.append((keyword, profile))

    # Profile with explicit port list (should override profile for 'common'/'all')
    for profile in ["fast", "normal", "full"]:
        for spec in ["80,443", "1-100", "8000-9000"]:
            pairs.append((spec, profile))

    # Random generated
    rng = random.Random(20261128 + 1)
    for _ in range(1000):
        num_parts = rng.randint(1, 5)
        parts = []
        for _ in range(num_parts):
            if rng.random() < 0.6:
                parts.append(str(rng.randint(-1000, 70000)))
            else:
                start = rng.randint(-1000, 70000)
                end = rng.randint(-1000, 70000)
                parts.append(f"{start}-{end}")
        spec = ",".join(parts)
        prof: str | None = rng.choice(["fast", "normal", "full", None, None, None])  # Weight None higher
        pairs.append((spec, prof))

    return pairs


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_parse_port_range() -> list[tuple[str, str, str]]:
    """Verify parse_port_range against oracle.

    Returns list of mismatches: (port_spec, our_result_str, oracle_result_str)
    """
    mismatches = []
    specs = generate_hostile_port_specs()

    for spec in specs:
        try:
            our_result = parse_port_range(spec)
            our_result_str = str(our_result)
        except PortSpecError as e:
            our_result_str = f"PortSpecError: {e}"
        except Exception as e:
            our_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        try:
            oracle_result = oracle_parse_port_range(spec)
            oracle_result_str = str(oracle_result)
        except PortSpecError as e:
            oracle_result_str = f"PortSpecError: {e}"
        except Exception as e:
            oracle_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        if our_result_str != oracle_result_str:
            mismatches.append((spec, our_result_str, oracle_result_str))

    return mismatches


def verify_resolve_port_list() -> list[tuple[str, str, str]]:
    """Verify resolve_port_list against oracle.

    Returns list of mismatches: (port_spec|profile, our_result_str, oracle_result_str)
    """
    mismatches = []
    pairs = generate_hostile_port_specs_with_profiles()

    for ports_spec, profile in pairs:
        pair_repr = f"{ports_spec!r}|{profile!r}"
        try:
            our_result = resolve_port_list(ports_spec, profile)
            our_result_str = str(our_result)
        except PortSpecError as e:
            our_result_str = f"PortSpecError: {e}"
        except ValueError as e:
            our_result_str = f"ValueError: {e}"
        except Exception as e:
            our_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        try:
            oracle_result = oracle_resolve_port_list(ports_spec, profile)
            oracle_result_str = str(oracle_result)
        except PortSpecError as e:
            oracle_result_str = f"PortSpecError: {e}"
        except ValueError as e:
            oracle_result_str = f"ValueError: {e}"
        except Exception as e:
            oracle_result_str = f"EXCEPTION: {type(e).__name__}: {e}"

        if our_result_str != oracle_result_str:
            mismatches.append((pair_repr, our_result_str, oracle_result_str))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches = []

    print("Verifying parse_port_range...", file=sys.stderr)
    mismatches = verify_parse_port_range()
    if mismatches:
        all_mismatches.extend([("parse_port_range",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying resolve_port_list...", file=sys.stderr)
    mismatches = verify_resolve_port_list()
    if mismatches:
        all_mismatches.extend([("resolve_port_list",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())