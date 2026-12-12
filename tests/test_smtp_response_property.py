"""Property tests locking the pure ``smtp`` response/version helpers.

``ethscan.smtp`` parses SMTP wire responses with four pure functions:
``_reply_code`` (the three-digit reply code of a status line),
``_parse_smtp_response`` (first-line ``(code, message, complete)``),
``_classify_vrfy`` (map a ``VRFY`` code to ``(found, description)``) and
``_assess_smtp_version`` (version findings from a banner). The existing
``test_smtp*`` modules only exercise these with a handful of fixed examples
plus branch-gap cases, and the ``*_hostile_sweep`` modules only touch the
report *formatters*. A regression in ASCII-digit handling, the multi-line
separator, the VRFY code ranges, or the server-version table would still
pass all of those.

These tests use an *independent* from-scratch oracle: the reference helpers
below are re-derived directly from the documented contract (RFC 5321 reply
codes, the ``_VRFY_LABELS`` table and the ``_SMTP_SERVER_VERSIONS`` table)
and never call ``_reply_code`` / ``_parse_smtp_response`` / ``_classify_vrfy``
/ ``_assess_smtp_version`` from ``ethscan``. Thousands of generated inputs are
asserted to agree exactly, curated spec vectors pin the expected strings, and
a seeded fuzz proves arbitrary text never raises.
"""

from __future__ import annotations

import random
import re

import pytest

from ethscan.smtp import (
    _assess_smtp_version,
    _classify_vrfy,
    _parse_smtp_response,
    _reply_code,
)

_PROPERTY_SEED = 20261201

# Independent copies of the documented tables (kept local so the oracle never
# reads ethscan's module-level state).
_VRFY_TABLE: dict[int, tuple[bool | None, str]] = {
    250: (None, "user known"),
    251: (True, "user not local but will forward"),
    252: (None, "user enumeration not allowed / will accept"),
    550: (False, "no such user"),
    551: (False, "not local"),
}

_SERVER_TABLE: list[tuple[str, int]] = [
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

_VERSION_RE = re.compile(
    r"\b(" + "|".join(name for name, _ in _SERVER_TABLE) + r")"
    r"[^\d]{0,30}(\d+(?:\.\d+){0,2})",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Independent reference oracle (no ethscan logic involved)
# ---------------------------------------------------------------------------


def _oracle_reply_code(line: str) -> int:
    """Reference reply code: the leading run of up to three ASCII digits."""
    prefix = line[:3]
    if not prefix:
        return 0
    for ch in prefix:
        if ch < "0" or ch > "9":
            return 0
    return int(prefix)


def _oracle_parse(lines: list[str]) -> tuple[int, str, bool]:
    if not lines:
        return 0, "", False
    first = lines[0]
    code = _oracle_reply_code(first)
    complete = len(first) >= 4 and first[3] == " "
    message = first[4:] if len(first) >= 5 else ""
    return code, message, complete


def _oracle_classify(code: int) -> tuple[bool | None, str]:
    if code in _VRFY_TABLE:
        return _VRFY_TABLE[code]
    if 200 <= code < 300:
        return None, "accepted"
    if 500 <= code < 600:
        return None, "rejected"
    return None, f"code {code}"


def _oracle_version(banner: str | None) -> list[str]:
    if not banner:
        return []
    match = _VERSION_RE.search(banner)
    if not match:
        return []
    name, version = match.group(1), match.group(2)
    major = int(version.split(".")[0])
    findings = [f"SMTP server version: {version}"]
    for table_name, min_major in _SERVER_TABLE:
        if table_name.lower() == name.lower() and major < min_major:
            findings.append(
                f"Old SMTP server version detected (version {version}; "
                "out of support, may lack security updates)"
            )
            break
    return findings


# ---------------------------------------------------------------------------
# _reply_code
# ---------------------------------------------------------------------------

_REPLY_CODE_VECTORS = [
    "220 mail ESMTP",
    "250 OK",
    "550 no such user",
    "2200 trailing",
    "12 short",
    "1",
    "0",
    "000",
    "",
    "abc",
    "22a",
    " 220 leading space",
    "\t220 tab",
    "²²² superscript",
    "٢٥٠ arabic-indic",
    "２５０ fullwidth",
    "2２0 mixed ascii/fullwidth",
    "99",
    "999",
]


@pytest.mark.parametrize("line", _REPLY_CODE_VECTORS)
def test_reply_code_spec_vectors(line: str) -> None:
    assert _reply_code(line) == _oracle_reply_code(line)


def test_reply_code_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    alphabet = "0123456789abcXYZ -.:\t²٢０９"
    for _ in range(4000):
        length = rng.randint(0, 8)
        line = "".join(rng.choice(alphabet) for _ in range(length))
        assert _reply_code(line) == _oracle_reply_code(line), repr(line)


# ---------------------------------------------------------------------------
# _parse_smtp_response
# ---------------------------------------------------------------------------

_PARSE_VECTORS: list[list[str]] = [
    [],
    ["220 mail ESMTP"],
    ["220-mail ESMTP"],
    ["220 "],
    ["220"],
    ["22"],
    ["abc def"],
    ["250 OK", "250 more"],
    ["550-err", "550 done"],
    [""],
    ["     "],
    ["220\tTab"],
]


@pytest.mark.parametrize("lines", _PARSE_VECTORS)
def test_parse_smtp_response_spec_vectors(lines: list[str]) -> None:
    assert _parse_smtp_response(lines) == _oracle_parse(lines)


def test_parse_smtp_response_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    alphabet = "0123456789 -.:\t"
    for _ in range(4000):
        count = rng.randint(0, 3)
        lines = [
            "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 10)))
            for _ in range(count)
        ]
        assert _parse_smtp_response(lines) == _oracle_parse(lines), repr(lines)


def test_parse_smtp_response_uses_only_first_line() -> None:
    first = "250 OK"
    lines = [first, "999 nope", "000"]
    code, message, complete = _parse_smtp_response(lines)
    assert (code, message, complete) == _oracle_parse([first])


# ---------------------------------------------------------------------------
# _classify_vrfy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", list(range(-5, 700)))
def test_classify_vrfy_sweep_matches_oracle(code: int) -> None:
    assert _classify_vrfy(code) == _oracle_classify(code)


def test_classify_vrfy_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(3000):
        code = rng.randint(-10_000, 10_000)
        assert _classify_vrfy(code) == _oracle_classify(code), code


# ---------------------------------------------------------------------------
# _assess_smtp_version
# ---------------------------------------------------------------------------

_VERSION_VECTORS: list[tuple[str | None, list[str]]] = [
    (None, []),
    ("", []),
    ("220 mail.example.com ESMTP Postfix 3.3.2", ["SMTP server version: 3.3.2"]),
    (
        "220 mail.example.com ESMTP Postfix 2.11.3",
        [
            "SMTP server version: 2.11.3",
            "Old SMTP server version detected (version 2.11.3; "
            "out of support, may lack security updates)",
        ],
    ),
    (
        "220 mail ESMTP Sendmail 8.15.0",
        [
            "SMTP server version: 8.15.0",
            "Old SMTP server version detected (version 8.15.0; "
            "out of support, may lack security updates)",
        ],
    ),
    ("220 mail ESMTP Exim 4.96.2", ["SMTP server version: 4.96.2"]),
    (
        "220 mail ESMTP Exim 3.20",
        [
            "SMTP server version: 3.20",
            "Old SMTP server version detected (version 3.20; "
            "out of support, may lack security updates)",
        ],
    ),
    ("220 mail ESMTP James 3.0.1", ["SMTP server version: 3.0.1"]),
    ("220 mail ESMTP POSTFIX 2.11.3", [
        "SMTP server version: 2.11.3",
        "Old SMTP server version detected (version 2.11.3; "
        "out of support, may lack security updates)",
    ]),
    ("220 192.168.1.1 ESMTP", []),
    ("220 mail ESMTP FooMail 2.0", []),
    ("220 mail ESMTP Postfix 3", ["SMTP server version: 3"]),
    ("220 mail ESMTP Sendmail 8", [
        "SMTP server version: 8",
        "Old SMTP server version detected (version 8; "
        "out of support, may lack security updates)",
    ]),
    ("220 mail ESMTP Zimbra 8.0.0", ["SMTP server version: 8.0.0"]),
    ("220 mail ESMTP Zimbra 7.2.0", [
        "SMTP server version: 7.2.0",
        "Old SMTP server version detected (version 7.2.0; "
        "out of support, may lack security updates)",
    ]),
    ("220 mail ESMTP MailEnable 10.0", ["SMTP server version: 10.0"]),
    ("220 mail ESMTP hMailServer 5.6", ["SMTP server version: 5.6"]),
    ("220 mail ESMTP Qmail 1.03", ["SMTP server version: 1.03"]),
]


@pytest.mark.parametrize(("banner", "expected"), _VERSION_VECTORS)
def test_assess_smtp_version_spec_vectors(
    banner: str | None, expected: list[str]
) -> None:
    assert _assess_smtp_version(banner) == expected


def test_assess_smtp_version_generated_matches_manual_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    gaps = [" ", "  ", "-", " . ", " SMTP ", ""]
    for _ in range(3000):
        name, min_major = rng.choice(_SERVER_TABLE)
        major = rng.randint(0, 12)
        minor = rng.randint(0, 20)
        shape = rng.random()
        if shape < 1 / 3:
            version = f"{major}"
        elif shape < 2 / 3:
            version = f"{major}.{minor}"
        else:
            version = f"{major}.{minor}.{rng.randint(0, 9)}"
        gap = rng.choice(gaps)
        banner = f"220 mail.example.com ESMTP {name}{gap}{version}"
        expected = [f"SMTP server version: {version}"]
        if major < min_major:
            expected.append(
                f"Old SMTP server version detected (version {version}; "
                "out of support, may lack security updates)"
            )
        assert _assess_smtp_version(banner) == expected, banner


def test_assess_smtp_version_fuzz_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 4)
    alphabet = "0123456789abcXYZ .-:\tPostfixExim"
    for _ in range(4000):
        length = rng.randint(0, 40)
        banner = "".join(rng.choice(alphabet) for _ in range(length))
        assert _assess_smtp_version(banner) == _oracle_version(banner), repr(banner)


def test_assess_smtp_version_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 5)
    alphabet = "0123456789abcXYZ .-:\t²٢０９\x00"
    for _ in range(4000):
        length = rng.randint(0, 50)
        banner = "".join(rng.choice(alphabet) for _ in range(length))
        assert isinstance(_assess_smtp_version(banner), list)