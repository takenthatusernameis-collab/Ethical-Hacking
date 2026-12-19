#!/usr/bin/env python3
"""Independent oracle verification for ethscan.subtake.check_takeover_signature.

This script verifies the pure helper function in ethscan.subtake against
an independent stdlib-only oracle over a hostile input matrix.

Function verified:
- check_takeover_signature

The oracle re-implements the substring + first-match-wins matching logic
using only stdlib, independently of the implementation.
The script runs silently on success, prints mismatches on failure, and exits
with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import sys

from ethscan.subtake import TAKEOVER_SIGNATURES, check_takeover_signature


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementation using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

def oracle_check_takeover_signature(cname: str) -> dict[str, object] | None:
    """Oracle for check_takeover_signature using stdlib only.

    Independent statement of the algorithm: lowercase the input, scan the
    signature table in order, and return the first signature whose any pattern
    is a substring of the lowercased name. The echoed ``cname`` is the original
    (untouched) argument.
    """
    cname_lower = cname.lower()
    for sig in TAKEOVER_SIGNATURES:
        for pattern in sig["cname_patterns"]:
            if pattern in cname_lower:
                return {
                    "service": sig["service"],
                    "cname": cname,
                    "fingerprint": sig["fingerprint"],
                    "description": sig["description"],
                }
    return None


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_spec_vectors() -> list[tuple[str, str | None]]:
    """Curated spec vectors from the documented contract."""
    return [
        ("mybucket.s3.amazonaws.com", "AWS S3"),
        ("site.s3-website.us-east-1.amazonaws.com", "AWS S3"),
        ("username.github.io", "GitHub Pages"),
        ("username.github.com", "GitHub Pages"),
        ("myapp.herokuapp.com", "Heroku"),
        ("myapp.herokudns.com", "Heroku"),
        ("myapp.azurewebsites.net", "Azure"),
        ("myapp.cloudapp.net", "Azure"),
        ("myapp.trafficmanager.net", "Azure"),
        ("myshop.myshopify.com", "Shopify"),
        ("site.pantheonsite.io", "Pantheon"),
        ("site.pantheon.io", "Pantheon"),
        ("repo.bitbucket.io", "Bitbucket"),
        ("blog.tumblr.com", "Tumblr"),
        ("blog.wordpress.com", "WordPress.com"),
        ("shop.squarespace.com", "Squarespace"),
        ("shop.wix.com", "Wix"),
        ("shop.wixsite.com", "Wix"),
        ("site.weebly.com", "Weebly"),
        ("site.surge.sh", "Surge.sh"),
        ("app.netlify.app", "Netlify"),
        ("app.netlify.com", "Netlify"),
        ("app.vercel.app", "Vercel"),
        ("app.now.sh", "Vercel"),
        ("app.firebaseapp.com", "Firebase"),
        ("app.web.app", "Firebase"),
        ("dist.cloudfront.net", "CloudFront"),
        ("app.fastly.net", "Fastly"),
        ("app.fastlylb.net", "Fastly"),
        ("app.pagelyhosting.com", "Pagely"),
        ("app.desk.com", "Desk.com"),
        ("docs.helpscoutdocs.com", "Help Scout"),
        ("app.statuspage.io", "Statuspage.io"),
        ("app.uservoice.com", "UserVoice"),
        # desk.com precedes zendesk.com in table and is substring
        ("app.zendesk.com", "Desk.com"),
        ("app.intercom.io", "Intercom"),
        ("app.intercom.com", "Intercom"),
        ("app.ghost.io", "Ghost"),
        ("app.readme.io", "ReadMe.io"),
        # desk.com also shadows freshdesk.com
        ("app.freshdesk.com", "Desk.com"),
        ("app.unbouncepages.com", "Unbounce"),
        ("shop.bigcartel.com", "BigCartel"),
        ("app.launchrock.com", "LaunchRock"),
        ("app.uptimerobot.com", "UptimeRobot"),
        ("book.simplebooklet.com", "Simplebooklet"),
        ("site.tilda.ws", "Tilda"),
        ("site.cargo.site", "Cargo"),
        ("site.cargocollective.com", "Cargo"),
        ("site.carrd.co", "Carrd"),
        # Case-insensitivity
        ("MYBUCKET.S3.AMAZONAWS.COM", "AWS S3"),
        ("UserName.GitHub.IO", "GitHub Pages"),
        # Substring (not suffix) semantics
        ("github.io.evil.example.com", "GitHub Pages"),
        ("x.s3.amazonaws.com.attacker.net", "AWS S3"),
        # First-match-wins ordering
        ("x.s3.amazonaws.com.github.io", "AWS S3"),
        # No pattern present
        ("unknown.example.com", None),
        ("", None),
        ("example.com", None),
        ("s3", None),
        ("amazonaws", None),
        ("github", None),
        ("io", None),
        ("co", None),
        ("app", None),
        ("web", None),
    ]


def generate_seeded_fuzz() -> list[str]:
    """Generate seeded fuzz inputs from real patterns plus adversarial noise."""
    rng = random.Random(20261201)
    fragments: list[str] = []
    for sig in TAKEOVER_SIGNATURES:
        fragments.extend(sig["cname_patterns"])
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789.-_ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    names: list[str] = []
    for _ in range(10000):
        parts: list[str] = []
        for _ in range(rng.randint(1, 5)):
            if rng.random() < 0.55:
                parts.append(rng.choice(fragments))
            else:
                parts.append(
                    "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 8)))
                )
        sep = rng.choice(["", ".", "-", "_"])
        name = sep.join(parts)
        names.append(name)
    return names


def generate_case_folding_fuzz() -> list[str]:
    """Generate random case permutations of matching names."""
    rng = random.Random(20261202)
    names: list[str] = []
    for sig in TAKEOVER_SIGNATURES:
        pattern = sig["cname_patterns"][0]
        base = f"prefix{pattern}suffix"
        for _ in range(50):
            permuted = "".join(
                c.upper() if rng.random() < 0.5 else c.lower() for c in base
            )
            names.append(permuted)
    return names


def generate_hostile_fuzz() -> list[str]:
    """Generate hostile fuzz of arbitrary strings."""
    rng = random.Random(20261203)
    alphabet = "abcXYZ019.-_@:/ \t\n\u00e9\u4e2d\U0001f600"
    names: list[str] = []
    for _ in range(10000):
        name = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        names.append(name)
    return names


def generate_ordering_tests() -> list[str]:
    """Generate tests for first-match-wins ordering."""
    names: list[str] = []
    for i in range(len(TAKEOVER_SIGNATURES)):
        for j in range(i + 1, len(TAKEOVER_SIGNATURES)):
            p0 = TAKEOVER_SIGNATURES[i]["cname_patterns"][0]
            p1 = TAKEOVER_SIGNATURES[j]["cname_patterns"][0]
            # Combined in both orders - first in table should always win
            names.append(f"{p0}{p1}")
            names.append(f"{p1}{p0}")
    return names


def generate_overlapping_patterns() -> list[str]:
    """Generate names with overlapping patterns from multiple services."""
    rng = random.Random(20261204)
    names: list[str] = []
    all_patterns = []
    for sig in TAKEOVER_SIGNATURES:
        for pattern in sig["cname_patterns"]:
            all_patterns.append((pattern, sig["service"]))

    for _ in range(5000):
        k = rng.randint(2, 4)
        chosen = rng.sample(all_patterns, k)
        sep = rng.choice(["", ".", "-", "_"])
        name = sep.join(p for p, _ in chosen)
        names.append(name)
    return names


def generate_edge_cases() -> list[str]:
    """Generate edge cases: empty, whitespace, very long, unicode, etc."""
    names: list[str] = []
    # Empty and whitespace
    names.extend(["", "   ", "\t\n", "\r\n\t"])
    # Very long
    names.append("a" * 10000)
    names.append("s3.amazonaws.com" + "x" * 5000)
    # Unicode
    names.extend(["例子.测试", "xn--bcher-kva.ch", "日本語.example.com"])
    # Control characters
    for c in ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]:
        names.append(f"host{c}name")
        names.append(f"test{c}s3.amazonaws.com")
    # Special characters
    names.extend([
        "s3.amazonaws.com@evil.com",
        "s3.amazonaws.com:443",
        "s3.amazonaws.com/path",
        "s3.amazonaws.com?query=1",
        "s3.amazonaws.com#fragment",
    ])
    return names


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_spec_vectors() -> list[tuple[str, str, str]]:
    """Verify spec vectors against oracle."""
    mismatches = []
    vectors = generate_spec_vectors()
    for name, expected_service in vectors:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
        # Also check expected service
        if expected_service is None:
            if our_result is not None:
                mismatches.append((name, f"expected None got {our_result}", f"oracle={oracle_result}"))
        else:
            if our_result is None or our_result.get("service") != expected_service:
                mismatches.append((name, f"expected {expected_service} got {our_result}", f"oracle={oracle_result}"))
    return mismatches


def verify_seeded_fuzz() -> list[tuple[str, str, str]]:
    """Verify seeded fuzz against oracle."""
    mismatches = []
    names = generate_seeded_fuzz()
    for name in names:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
    return mismatches


def verify_case_folding() -> list[tuple[str, str, str]]:
    """Verify case folding against oracle."""
    mismatches = []
    names = generate_case_folding_fuzz()
    for name in names:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
    return mismatches


def verify_hostile_fuzz() -> list[tuple[str, str, str]]:
    """Verify hostile fuzz against oracle (must not raise)."""
    mismatches = []
    names = generate_hostile_fuzz()
    for name in names:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
    return mismatches


def verify_ordering() -> list[tuple[str, str, str]]:
    """Verify first-match-wins ordering."""
    mismatches = []
    names = generate_ordering_tests()
    for name in names:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
    return mismatches


def verify_overlapping() -> list[tuple[str, str, str]]:
    """Verify overlapping patterns from multiple services."""
    mismatches = []
    names = generate_overlapping_patterns()
    for name in names:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
    return mismatches


def verify_edge_cases() -> list[tuple[str, str, str]]:
    """Verify edge cases against oracle."""
    mismatches = []
    names = generate_edge_cases()
    for name in names:
        try:
            our_result = check_takeover_signature(name)
        except Exception as e:  # noqa: BLE001
            mismatches.append((name, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue
        oracle_result = oracle_check_takeover_signature(name)
        if our_result != oracle_result:
            mismatches.append((name, str(our_result), str(oracle_result)))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches = []

    print("Verifying spec vectors...", file=sys.stderr)
    mismatches = verify_spec_vectors()
    if mismatches:
        all_mismatches.extend([("spec_vector",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying seeded fuzz (10,000)...", file=sys.stderr)
    mismatches = verify_seeded_fuzz()
    if mismatches:
        all_mismatches.extend([("seeded_fuzz",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying case folding fuzz...", file=sys.stderr)
    mismatches = verify_case_folding()
    if mismatches:
        all_mismatches.extend([("case_folding",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying hostile fuzz (10,000)...", file=sys.stderr)
    mismatches = verify_hostile_fuzz()
    if mismatches:
        all_mismatches.extend([("hostile_fuzz",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying ordering tests...", file=sys.stderr)
    mismatches = verify_ordering()
    if mismatches:
        all_mismatches.extend([("ordering",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying overlapping patterns (5,000)...", file=sys.stderr)
    mismatches = verify_overlapping()
    if mismatches:
        all_mismatches.extend([("overlapping",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying edge cases...", file=sys.stderr)
    mismatches = verify_edge_cases()
    if mismatches:
        all_mismatches.extend([("edge_cases",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for kind, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {kind}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())