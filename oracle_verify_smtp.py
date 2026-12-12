#!/usr/bin/env python3
"""Independent oracle verification for ethscan.smtp pure helpers.

This script verifies the pure helper functions in ethscan.smtp against
stdlib oracles over a hostile input matrix.

Functions verified:
- _reply_code
- _parse_smtp_response
- _classify_vrfy
- _assess_smtp_version

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import re
import sys
from typing import NamedTuple

from ethscan.smtp import (
    _assess_smtp_version,
    _classify_vrfy,
    _parse_smtp_response,
    _reply_code,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

_VRFY_LABELS: dict[str, tuple[bool | None, str]] = {
    "250": (None, "user known"),
    "251": (True, "user not local but will forward"),
    "252": (None, "user enumeration not allowed / will accept"),
    "550": (False, "no such user"),
    "551": (False, "not local"),
}

_SMTP_SERVER_VERSIONS: list[tuple[str, int]] = [
    ("Postfix", 3),
    ("Sendmail", 9),
    ("Exim", 4),
    ("Courier", 1),
    ("Qmail", 1),
    ("James", 3),
    ("hMailServer", 1),
    ("MailEnable", 10),
    ("Coremail", 1),
    ("Zimbra", 8),
]

_SMTP_VERSION_RE = re.compile(
    r"\b(" + "|".join(name for name, _ in _SMTP_SERVER_VERSIONS) + r")"
    r"[^\d]{0,30}(\d+(?:\.\d+){0,2})",
    re.IGNORECASE,
)


def oracle_reply_code(line: str) -> int:
    """Oracle for _reply_code using stdlib only."""
    prefix = line[:3]
    if not prefix.isascii() or not prefix.isdigit():
        return 0
    return int(prefix)


def oracle_parse_smtp_response(lines: list[str]) -> tuple[int, str, bool]:
    """Oracle for _parse_smtp_response using stdlib only."""
    if not lines:
        return 0, "", False
    first = lines[0]
    code = oracle_reply_code(first)
    sep = first[3:4] if len(first) > 3 else ""
    message = first[4:] if len(first) > 4 else ""
    complete = sep == " "
    return code, message, complete


def oracle_classify_vrfy(code: int) -> tuple[bool | None, str]:
    """Oracle for _classify_vrfy using stdlib only."""
    key = str(code)
    if key in _VRFY_LABELS:
        return _VRFY_LABELS[key]
    if 200 <= code < 300:
        return (None, "accepted")
    if 500 <= code < 600:
        return (None, "rejected")
    return (None, f"code {code}")


def oracle_assess_smtp_version(banner: str | None) -> list[str]:
    """Oracle for _assess_smtp_version using stdlib only."""
    findings: list[str] = []
    if not banner:
        return findings
    match = _SMTP_VERSION_RE.search(banner)
    if not match:
        return findings
    server_name, version = match.group(1), match.group(2)
    major = int(version.split(".")[0])
    findings.append(f"SMTP server version: {version}")
    for name, min_major in _SMTP_SERVER_VERSIONS:
        if server_name.lower() == name.lower() and major < min_major:
            findings.append(
                f"Old SMTP server version detected (version {version}; "
                "out of support, may lack security updates)"
            )
            break
    return findings


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class ReplyCodeCase(NamedTuple):
    line: str
    desc: str


class ParseResponseCase(NamedTuple):
    lines: list[str]
    desc: str


class ClassifyVRFYCase(NamedTuple):
    code: int
    desc: str


class AssessVersionCase(NamedTuple):
    banner: str | None
    desc: str


def generate_reply_code_inputs() -> list[ReplyCodeCase]:
    """Generate a comprehensive matrix of SMTP reply code lines."""
    cases: list[ReplyCodeCase] = []

    # Valid ASCII digit codes
    for code in range(100, 600):
        if code % 100 < 100:  # all 3-digit codes
            cases.append(ReplyCodeCase(f"{code} message", f"valid_{code}"))

    # Specific important codes
    important = [220, 221, 250, 251, 252, 354, 421, 450, 451, 452, 500, 501, 502, 503, 504, 550, 551, 552, 553, 554]
    for code in important:
        cases.append(ReplyCodeCase(f"{code} specific message", f"important_{code}"))

    # Unicode superscript digits (str.isdigit accepts, int refuses)
    superscript_digits = ["⁰", "¹", "²", "³", "⁴", "⁵", "⁶", "⁷", "⁸", "⁹"]
    for d1 in superscript_digits:
        for d2 in superscript_digits:
            for d3 in superscript_digits:
                code_str = f"{d1}{d2}{d3}"
                cases.append(ReplyCodeCase(f"{code_str} message", f"superscript_{code_str}"))
                break
            break
        break

    # Mixed ASCII and superscript
    cases.extend([
        ReplyCodeCase("²⁵⁰ message", "superscript_250"),
        ReplyCodeCase("2⁵⁰ message", "mixed_250"),
        ReplyCodeCase("25⁰ message", "mixed_250_end"),
    ])

    # Non-ASCII digits (fullwidth, Arabic-Indic, Devanagari)
    fullwidth = ["０", "１", "２", "３", "４", "５", "６", "７", "８", "９"]
    arabic_indic = ["٠", "١", "٢", "٣", "٤", "٥", "٦", "٧", "٨", "٩"]
    devanagari = ["०", "१", "२", "३", "४", "५", "६", "७", "८", "९"]
    for digits, name in [(fullwidth, "fullwidth"), (arabic_indic, "arabic"), (devanagari, "devanagari")]:
        code_str = f"{digits[2]}{digits[5]}{digits[0]}"
        cases.append(ReplyCodeCase(f"{code_str} message", f"{name}_{code_str}"))

    # Invalid: too short
    cases.extend([
        ReplyCodeCase("", "empty"),
        ReplyCodeCase("2", "one_digit"),
        ReplyCodeCase("25", "two_digits"),
        ReplyCodeCase(" 250", "leading_space"),
        ReplyCodeCase("\t250", "leading_tab"),
    ])

    # Invalid: non-digit prefix
    cases.extend([
        ReplyCodeCase("abc message", "alpha"),
        ReplyCodeCase("2a0 message", "alpha_middle"),
        ReplyCodeCase("25x message", "alpha_end"),
        ReplyCodeCase("2-0 message", "dash"),
        ReplyCodeCase("2.0 message", "dot"),
        ReplyCodeCase("2 0 message", "space"),
        ReplyCodeCase("-20 message", "negative"),
    ])

    # Control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        cases.extend([
            ReplyCodeCase(f"{c}250 message", f"control_{ord(c)}_prefix"),
            ReplyCodeCase(f"2{c}50 message", f"control_{ord(c)}_middle"),
            ReplyCodeCase(f"25{c}0 message", f"control_{ord(c)}_end"),
        ])

    # Very long lines
    cases.append(ReplyCodeCase("250 " + "x" * 10000, "very_long"))

    # Random bytes decoded as UTF-8 (replacement chars)
    rng = random.Random(20261205)
    for _ in range(200):
        length = rng.randint(0, 200)
        random_bytes = bytes(rng.randint(0, 255) for _ in range(length))
        text = random_bytes.decode("utf-8", errors="replace")
        cases.append(ReplyCodeCase(text, f"random_bytes_{length}"))

    return cases


def generate_parse_response_inputs() -> list[ParseResponseCase]:
    """Generate a comprehensive matrix of SMTP response line lists."""
    cases: list[ParseResponseCase] = []

    # Empty
    cases.append(ParseResponseCase([], "empty"))

    # Single line responses
    single_lines = [
        "220 mail.example.com ESMTP",
        "250 OK",
        "251 user not local",
        "252 cannot verify",
        "354 start mail",
        "421 service not available",
        "450 mailbox busy",
        "500 syntax error",
        "501 parameters error",
        "502 command not implemented",
        "503 bad sequence",
        "504 parameter not implemented",
        "550 no such user",
        "551 not local",
        "552 exceeded storage",
        "553 mailbox name invalid",
        "554 transaction failed",
        "²²² hostile code",
        "²⁵⁰ superscript",
        "",
        "short",
    ]
    for line in single_lines:
        cases.append(ParseResponseCase([line], f"single_{line[:20].replace(' ', '_')}"))

    # Multi-line responses (continuation with '-')
    multi_lines = [
        ["250-mail.example.com", "250-STARTTLS", "250-8BITMIME", "250 OK"],
        ["250-fake.example.com", "250-STARTTLS", "250 OK"],
        ["220-host1.example.com", "220-host2.example.com", "220 OK"],
        ["250-", "250 OK"],  # blank capability
        ["250-\t", "250 OK"],  # tab capability
    ]
    for lines in multi_lines:
        cases.append(ParseResponseCase(lines, f"multi_{len(lines)}_lines"))

    # Mixed continuation and completion
    cases.extend([
        ParseResponseCase(["250-STARTTLS"], "incomplete_continuation"),
        ParseResponseCase(["250 OK", "250-STARTTLS"], "complete_then_continuation"),
    ])

    # Hostile: superscript codes in multi-line
    cases.extend([
        ParseResponseCase(["²⁵⁰-mail.example.com", "250-STARTTLS", "250 OK"], "superscript_first"),
        ParseResponseCase(["250-mail.example.com", "²⁵⁰-STARTTLS", "250 OK"], "superscript_middle"),
    ])

    # Very long lists
    long_list = ["250-" + f"CAP{i}" for i in range(100)] + ["250 OK"]
    cases.append(ParseResponseCase(long_list, "100_capabilities"))

    # Random lines
    rng = random.Random(20261205 + 1)
    for _ in range(200):
        count = rng.randint(0, 10)
        lines = []
        for _ in range(count):
            length = rng.randint(0, 50)
            random_bytes = bytes(rng.randint(0, 255) for _ in range(length))
            line = random_bytes.decode("utf-8", errors="replace")
            lines.append(line)
        cases.append(ParseResponseCase(lines, f"random_{count}_lines"))

    return cases


def generate_classify_vrfy_inputs() -> list[ClassifyVRFYCase]:
    """Generate a comprehensive matrix of VRFY response codes."""
    cases: list[ClassifyVRFYCase] = []

    # Known codes
    for code in [250, 251, 252, 550, 551]:
        cases.append(ClassifyVRFYCase(code, f"known_{code}"))

    # 2xx range
    for code in range(200, 300):
        if code not in [250, 251, 252]:
            cases.append(ClassifyVRFYCase(code, f"2xx_{code}"))

    # 5xx range
    for code in range(500, 600):
        if code not in [550, 551]:
            cases.append(ClassifyVRFYCase(code, f"5xx_{code}"))

    # Other ranges
    for code in list(range(0, 200)) + list(range(300, 500)) + list(range(600, 1000)):
        cases.append(ClassifyVRFYCase(code, f"other_{code}"))

    # Negative and large
    cases.extend([
        ClassifyVRFYCase(-1, "negative"),
        ClassifyVRFYCase(-100, "negative_large"),
        ClassifyVRFYCase(1000, "large"),
        ClassifyVRFYCase(10000, "very_large"),
    ])

    return cases


def generate_assess_version_inputs() -> list[AssessVersionCase]:
    """Generate a comprehensive matrix of SMTP banner strings."""
    cases: list[AssessVersionCase] = []

    # None and empty
    cases.extend([
        AssessVersionCase(None, "none"),
        AssessVersionCase("", "empty"),
        AssessVersionCase("   ", "whitespace"),
    ])

    # Modern versions (should not flag)
    modern_versions = [
        "220 mail.example.com ESMTP Postfix 3.3.2",
        "220 mail.example.com ESMTP Postfix 3.5.0",
        "220 mail.example.com ESMTP Sendmail 9.0.0",
        "220 mail.example.com ESMTP Exim 4.96.2",
        "220 mail.example.com ESMTP Courier 1.0.0",
        "220 mail.example.com ESMTP Qmail 1.0.0",
        "220 mail.example.com ESMTP James 3.0.0",
        "220 mail.example.com ESMTP hMailServer 1.0.0",
        "220 mail.example.com ESMTP MailEnable 10.0.0",
        "220 mail.example.com ESMTP Coremail 1.0.0",
        "220 mail.example.com ESMTP Zimbra 8.0.0",
        # Bare single-component majors at/above the minimum: reported only.
        "220 mail.example.com ESMTP Postfix 3",
        "220 mail.example.com ESMTP Exim 4",
    ]
    for banner in modern_versions:
        cases.append(AssessVersionCase(banner, f"modern_{banner.split()[-1].replace('.', '_')}"))

    # Old versions (should flag)
    old_versions = [
        "220 mail.example.com ESMTP Postfix 2.11.3",
        "220 mail.example.com ESMTP Postfix 1.0.0",
        "220 mail.example.com ESMTP Sendmail 8.15.0",
        "220 mail.example.com ESMTP Exim 3.20",
        "220 mail.example.com ESMTP James 2.3.2",
        "220 mail.example.com ESMTP MailEnable 9.0.0",
        "220 mail.example.com ESMTP Zimbra 7.0.0",
        # Bare single-component majors below the minimum: reported and flagged.
        "220 mail.example.com ESMTP Postfix 2",
        "220 mail.example.com ESMTP Sendmail 8",
    ]
    for banner in old_versions:
        cases.append(AssessVersionCase(banner, f"old_{banner.split()[-1].replace('.', '_')}"))

    # Case insensitive
    cases.extend([
        AssessVersionCase("220 mail.example.com ESMTP POSTFIX 2.11.3", "case_upper"),
        AssessVersionCase("220 mail.example.com ESMTP postfix 2.11.3", "case_lower"),
        AssessVersionCase("220 mail.example.com ESMTP PoStFiX 2.11.3", "case_mixed"),
    ])

    # No version in banner
    cases.extend([
        AssessVersionCase("220 mail.example.com ESMTP", "no_version"),
        AssessVersionCase("220 mail.example.com", "no_esmtp"),
        AssessVersionCase("220 192.168.1.1 ESMTP", "ip_address_not_version"),
        AssessVersionCase("220 fake.smtp.example ESMTP ethscan", "unknown_server"),
    ])

    # Unknown server with version (should not flag)
    cases.extend([
        AssessVersionCase("220 mail.example.com ESMTP FooMail 2.0", "unknown_server_with_version"),
        AssessVersionCase("220 mail.example.com ESMTP CustomSMTP 1.0", "custom_server"),
    ])

    # Two-digit major versions
    cases.extend([
        AssessVersionCase("220 MailEnable 10.0.0 ESMTP", "mailenable_10"),
        AssessVersionCase("220 MailEnable 9.0.0 ESMTP", "mailenable_9"),
    ])

    # IPv6 addresses (should not be mistaken for versions)
    cases.extend([
        AssessVersionCase("220 [::1] ESMTP Postfix 3.3.2", "ipv6_bracket"),
        AssessVersionCase("220 [2001:db8::1] ESMTP Postfix 3.3.2", "ipv6_full"),
    ])

    # Hostile: control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        cases.append(AssessVersionCase(f"220 mail.example.com ESMTP Postfix 3.3.2{c}", f"control_{ord(c)}_suffix"))
        cases.append(AssessVersionCase(f"220 mail{c}.example.com ESMTP Postfix 3.3.2", f"control_{ord(c)}_middle"))

    # Hostile: very long banner
    cases.append(AssessVersionCase("220 " + "x" * 10000 + " ESMTP Postfix 3.3.2", "very_long"))

    # Random banners
    rng = random.Random(20261205 + 2)
    servers = [s[0] for s in _SMTP_SERVER_VERSIONS]
    for _ in range(500):
        server = rng.choice(servers)
        major = rng.randint(0, 15)
        minor = rng.randint(0, 9)
        patch = rng.randint(0, 9)
        template = rng.choice([
            f"220 mail.example.com ESMTP {server} {major}.{minor}.{patch}",
            f"220 {server} {major}.{minor}.{patch} ESMTP",
            f"220 {server} SMTP Server {major}.{minor}.{patch}",
            # Bare single-component majors are reported too.
            f"220 mail.example.com ESMTP {server} {major}",
            f"220 {server} {major} ESMTP",
        ])
        if rng.random() < 0.1:
            # Inject control char
            pos = rng.randint(0, len(template) - 1)
            c = rng.choice(controls)
            template = template[:pos] + c + template[pos:]
        cases.append(AssessVersionCase(template, f"random_{server}_{major}_{minor}_{patch}"))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_reply_code() -> list[tuple[str, str, str]]:
    """Verify _reply_code against oracle."""
    mismatches = []
    for case in generate_reply_code_inputs():
        try:
            our_result = _reply_code(case.line)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_reply_code(case.line)

        if our_result != oracle_result:
            mismatches.append((case.desc, str(our_result), str(oracle_result)))

    return mismatches


def verify_parse_smtp_response() -> list[tuple[str, str, str]]:
    """Verify _parse_smtp_response against oracle."""
    mismatches = []
    for case in generate_parse_response_inputs():
        try:
            our_result = _parse_smtp_response(case.lines)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_parse_smtp_response(case.lines)

        if our_result != oracle_result:
            mismatches.append((case.desc, str(our_result), str(oracle_result)))

    return mismatches


def verify_classify_vrfy() -> list[tuple[str, str, str]]:
    """Verify _classify_vrfy against oracle."""
    mismatches = []
    for case in generate_classify_vrfy_inputs():
        try:
            our_result = _classify_vrfy(case.code)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_classify_vrfy(case.code)

        if our_result != oracle_result:
            mismatches.append((case.desc, str(our_result), str(oracle_result)))

    return mismatches


def verify_assess_smtp_version() -> list[tuple[str, str, str]]:
    """Verify _assess_smtp_version against oracle."""
    mismatches = []
    for case in generate_assess_version_inputs():
        try:
            our_result = _assess_smtp_version(case.banner)
        except Exception as e:  # noqa: BLE001
            mismatches.append((case.desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_assess_smtp_version(case.banner)

        # Compare as sorted lists for deterministic comparison
        our_sorted = sorted(our_result) if isinstance(our_result, list) else our_result
        oracle_sorted = sorted(oracle_result) if isinstance(oracle_result, list) else oracle_result

        if our_sorted != oracle_sorted:
            mismatches.append((case.desc, str(our_sorted), str(oracle_sorted)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_reply_code", verify_reply_code()),
        ("_parse_smtp_response", verify_parse_smtp_response()),
        ("_classify_vrfy", verify_classify_vrfy()),
        ("_assess_smtp_version", verify_assess_smtp_version()),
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