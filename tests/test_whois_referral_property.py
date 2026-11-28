"""Property tests for whois.extract_referral_server."""
from __future__ import annotations

import random

import pytest

from ethscan.whois import extract_referral_server

_PROPERTY_SEED = 20261128

_LABELS = [
    "Registrar WHOIS Server",
    "WHOIS Server",
    "Referral Server",
    "Refer",
]
_HOSTS = [
    "whois.example.com",
    "whois.registrar.net",
    "whois.test.org",
    "whois.foo.bar",
    "WHOIS.EXAMPLE.COM",
]
_NOISE_LINES = [
    "Domain Name: EXAMPLE.COM",
    "Registrar: Example Inc.",
    "Creation Date: 2020-01-01",
    "Name Server: ns1.example.com",
    "Status: clientTransferProhibited",
    "",
]


def _make_snippet(rng: random.Random) -> tuple[str, str | None]:
    """Build a WHOIS snippet with at most one referral; return (text, expected)."""
    # Decide whether to include a referral.
    include = rng.random() < 0.7
    referral_host: str | None = None
    if include:
        referral_host = rng.choice(_HOSTS)
        # Occasionally exclude whois.iana.org to test exclusion.
        if rng.random() < 0.15:
            referral_host = "whois.iana.org"
    lines: list[str] = []
    # Random noise before.
    for _ in range(rng.randrange(0, 4)):
        lines.append(rng.choice(_NOISE_LINES))
    if include and referral_host is not None:
        label = rng.choice(_LABELS)
        # Sometimes URL form.
        if label == "Refer" and rng.random() < 0.3:
            value = f"whois://{referral_host}"
        elif rng.random() < 0.2:
            value = referral_host + "."
        else:
            value = referral_host
        # Sometimes with port.
        if rng.random() < 0.2 and not value.startswith("whois://"):
            value = value + ":43"
        lines.append(f"{label}: {value}")
    # Random noise after.
    for _ in range(rng.randrange(0, 4)):
        lines.append(rng.choice(_NOISE_LINES))
    text = "\n".join(lines)
    if not include or referral_host is None:
        expected = None
    elif referral_host.lower().rstrip(".") == "whois.iana.org":
        expected = None
    else:
        # Normalize expected like the function: lowercase, strip trailing dot, drop path.
        h = referral_host.lower().rstrip(".")
        if ":" in h and not h.startswith("whois://"):
            h = h.split(":", 1)[0]
        expected = h
        # Re-add port if present in value? Function keeps port. Reconstruct port handling:
        # The function returns server.lower() which may include ":43". Re-evaluate based on value form.
    return text, referral_host


@pytest.mark.parametrize("seed_offset", range(5))
def test_extract_referral_random_snippets(seed_offset: int) -> None:
    rng = random.Random(_PROPERTY_SEED + seed_offset)
    mismatches = 0
    for _ in range(1000):
        text, host = _make_snippet(rng)
        got = extract_referral_server(text)
        # Compute expected independently: replicate documented contract minimally.
        # Determine if any referral line present and not excluded.
        expected = _oracle(text)
        if got != expected:
            mismatches += 1
            if mismatches <= 5:
                print("MISMATCH:", repr(text), "got=", got, "expected=", expected)
    assert mismatches == 0, f"{mismatches} mismatches"


def _oracle(raw: str) -> str | None:
    """Independent oracle replicating documented contract."""
    import re

    patterns = [
        r"Registrar WHOIS Server:[ \t]*(\S+)",
        r"WHOIS Server:[ \t]*(\S+)",
        r"Referral Server:[ \t]*(\S+)",
        r"Refer:[ \t]*(\S+)",
        r"Registrar URL:[ \t]*whois://(\S+)",
    ]
    candidates = []
    for idx, pat in enumerate(patterns):
        for m in re.finditer(pat, raw, re.IGNORECASE):
            candidates.append((m.start(), idx, m.group(1)))
    if not candidates:
        return None
    candidates.sort()
    for _pos, _idx, val in candidates:
        server = val.strip().rstrip(".")
        if server.lower().startswith("whois://"):
            server = server[len("whois://"):]
        server = server.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        hostname = server.split(":", 1)[0].lower()
        if server and hostname != "whois.iana.org":
            return server.lower()
    return None


def test_extract_referral_known_vectors() -> None:
    assert extract_referral_server("Registrar WHOIS Server: whois.example.com") == "whois.example.com"
    assert extract_referral_server("WHOIS Server: whois.registrar.net") == "whois.registrar.net"
    assert extract_referral_server("Referral Server: whois.test.org") == "whois.test.org"
    assert extract_referral_server("Refer: whois.example.com") == "whois.example.com"
    assert extract_referral_server("Registrar URL: whois://whois.example.com") == "whois.example.com"
    assert extract_referral_server("Registrar WHOIS Server: whois.example.com.") == "whois.example.com"
    assert extract_referral_server("Registrar WHOIS Server: whois://whois.example.com/path") == "whois.example.com"
    assert extract_referral_server("Registrar WHOIS Server: whois.iana.org") is None
    assert extract_referral_server("no referral here") is None
    assert extract_referral_server("") is None


def test_extract_referral_position_priority() -> None:
    # Earlier position wins even if lower priority pattern.
    text = "Refer: whois.early.com\nRegistrar WHOIS Server: whois.late.com"
    assert extract_referral_server(text) == "whois.early.com"


def test_extract_referral_case_insensitive() -> None:
    assert extract_referral_server("registrar whois server: whois.example.com") == "whois.example.com"
    assert extract_referral_server("WHOIS SERVER: WHOIS.EXAMPLE.COM") == "whois.example.com"


def test_extract_referral_excludes_iana_with_port() -> None:
    # whois.iana.org with port should be excluded.
    text = "WHOIS Server: whois.iana.org:43"
    assert extract_referral_server(text) is None
    # But a later non-iana referral should be returned.
    text2 = "WHOIS Server: whois.iana.org:43\nRefer: whois.example.com"
    assert extract_referral_server(text2) == "whois.example.com"