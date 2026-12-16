#!/usr/bin/env python3
"""Independent oracle verification for ethscan.netbios._parse_nbns_response.

This standalone script (no pytest) verifies the full NBNS message parser
against the same independent RFC 1001/1002 oracle used by
tests/test_netbios_response_differential_property.py. The oracle is loaded
from that test file via importlib so the verification cannot diverge from it.

The oracle covers: RFC 1001 RCODE names (0-8, 15); header/flags/opcode/QR;
questions (including DNS-style label sequences); compression pointers with the
16-jump bound; NBSTAT RDATA (RFC 1002 4.2.18) with per-name flags/suffix/
owner-node-type/MAC; NB address records; unknown types; question/answer/
authority/additional counts; and the last non-empty NBSTAT answer's names/MAC
aggregation.

The script runs a larger deterministic campaign (100,000 valid structured
messages + 100,000 seeded mutations) plus a hostile-input guard
(30,000 fully random buffers that must only raise ValueError or succeed).
Comparison is full-output equality when both parse, or matching exception
class when either raises.

It runs silently-ish on progress (stderr), prints mismatches, and exits with
a non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Reuse the test file's oracle and generators (import, do not re-derive).
# ---------------------------------------------------------------------------

TEST_FILE = Path(__file__).resolve().parent / "tests" / "test_netbios_response_differential_property.py"

_spec = importlib.util.spec_from_file_location(
    "netbios_response_differential_property_oracle", TEST_FILE
)
if _spec is None or _spec.loader is None:  # pragma: no cover - guard only
    raise ImportError(f"cannot load test module {TEST_FILE}")
oracle_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oracle_mod)

_parse_nbns_response = oracle_mod._parse_nbns_response
oracle_parse = oracle_mod.oracle_parse
_build = oracle_mod._build
_mutate = oracle_mod._mutate
_run = oracle_mod._run
_run_oracle = oracle_mod._run_oracle

# ---------------------------------------------------------------------------
# Campaign sizes (deterministic seeds, bounded runtime).
# ---------------------------------------------------------------------------

VALID_COUNT = 100_000
MUTATED_COUNT = 100_000
HOSTILE_COUNT = 30_000


def verify_valid_messages() -> list[tuple[str, str, str]]:
    """Compare parser vs oracle on VALID_COUNT structured messages."""
    mismatches: list[tuple[str, str, str]] = []
    for seed in range(VALID_COUNT):
        message = _build(seed)
        ours = _run(message)
        their = _run_oracle(message)
        if ours != their:
            mismatches.append(("valid", f"seed={seed}", message.hex()))
    return mismatches


def verify_mutations() -> list[tuple[str, str, str]]:
    """Compare parser vs oracle on MUTATED_COUNT seeded mutations."""
    import random

    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261216)
    for index in range(MUTATED_COUNT):
        message = _mutate(rng, _build(rng.randrange(5000)))
        ours = _run(message)
        their = _run_oracle(message)
        if ours != their:
            mismatches.append(("mutated", f"index={index}", message.hex()))
    return mismatches


def verify_hostile() -> list[tuple[str, str, str]]:
    """Hostile buffers must only raise ValueError (or succeed), never crash."""
    import random

    mismatches: list[tuple[str, str, str]] = []
    rng = random.Random(20261217)
    for index in range(HOSTILE_COUNT):
        message = bytes(rng.randrange(256) for _ in range(rng.randint(0, 120)))
        status, payload = _run(message)
        if status == "error" and payload != "ValueError":
            mismatches.append(("hostile", f"index={index} raised {payload}", message.hex()))
    return mismatches


def main() -> int:
    """Run the verification campaign. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str]] = []

    print(f"Verifying {VALID_COUNT:,} valid structured messages...", file=sys.stderr)
    mismatches = verify_valid_messages()
    if mismatches:
        all_mismatches.extend(mismatches)
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print(f"Verifying {MUTATED_COUNT:,} seeded mutations...", file=sys.stderr)
    mismatches = verify_mutations()
    if mismatches:
        all_mismatches.extend(mismatches)
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print(f"Verifying {HOSTILE_COUNT:,} hostile buffers (ValueError-only)...", file=sys.stderr)
    mismatches = verify_hostile()
    if mismatches:
        all_mismatches.extend(mismatches)
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for kind, case, hex_blob in all_mismatches[:20]:
            print(f"  {kind} {case}: {hex_blob}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED: 0 mismatches ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
