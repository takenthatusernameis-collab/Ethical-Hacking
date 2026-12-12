"""Property tests locking the pure ``ftp`` target/version helpers.

``ethscan.ftp`` parses a probe target and assesses a server banner with two
pure functions: ``_normalize_target`` (split a ``host`` / ``host:port`` /
``ftp://host:port`` / bracketed-IPv6 target into ``(host, port)``) and
``_assess_ftp_version`` (version findings from an FTP greeting). The existing
``test_ftp*`` modules only exercise these with a handful of fixed examples,
and the ``*_hostile_sweep`` modules only touch the report *formatters*. A
regression in the host:port / IPv6 splitting, the default-port rule, the
``format``-style quirks, the server-name/version regex, or the ``major < 3``
"out of support" threshold would still pass all of those.

These tests use *independent* from-scratch oracles and never call the helpers
under test to derive the expected value:

* ``_normalize_target`` is checked by a *generator + round-trip*: a random
  ``(host, port)`` pair is rendered into a known target form and the parse is
  asserted to recover exactly that pair (the ground truth comes from the
  generator, not from re-running the parser).
* ``_assess_ftp_version`` is checked against a *forward model* that assembles a
  banner from a known server name, an optional version and a controlled gap,
  and re-derives the expected findings directly from the documented contract.

Curated spec vectors pin the exact strings, and seeded fuzzes prove arbitrary
text never raises anything but the documented ``TargetSpecError``.
"""

from __future__ import annotations

import random
import string

import pytest

from ethscan.ftp import DEFAULT_PORT, _assess_ftp_version, _normalize_target
from ethscan.target import TargetSpecError

_PROPERTY_SEED = 20261201

# Documented FTP server names recognised by the version assessor (kept local so
# the oracle never reads ethscan's module-level state).
_SERVERS: tuple[str, ...] = (
    "vsFTPd",
    "ProFTPD",
    "FileZilla",
    "Pure-FTPd",
    "Microsoft FTP",
)

# A safe, non-exhaustive set of valid IPv6 literals for the round-trip.
_IPV6_LITERALS: tuple[str, ...] = (
    "::1",
    "::",
    "2001:db8::1",
    "fe80::1",
    "2001:db8:0:0:0:0:2:1",
    "1:2:3:4:5:6:7:8",
)

# Non-word, non-digit characters usable inside the name->version gap. Every
# character here is a non-word character (no ``[A-Za-z0-9_]``), so a gap that
# starts with one always satisfies the regex ``\b`` after the server name.
_GAP_CHARS = " -.( )/[]!@#$%^&*+=,;:'\"\\|<>?~`{}"


def _rand_host(rng: random.Random) -> str:
    """Return a random colon-free, bracket-free, non-empty hostname."""
    labels = []
    for _ in range(rng.randint(1, 3)):
        length = rng.randint(1, 8)
        body = "".join(rng.choice(string.ascii_lowercase + string.digits) for _ in range(length))
        labels.append(body)
    host = ".".join(labels)
    # A leading/trailing dot or hyphen would still parse, but keep it clean.
    return host.strip("-.")


def _rand_port(rng: random.Random) -> int:
    return rng.randint(1, 65535)


def _render_target(rng: random.Random, host: str, port: int) -> tuple[str, str, int]:
    """Render ``(host, port)`` into a random documented target form.

    Returns ``(target_text, rendered_host, rendered_port)`` where the rendered
    host/port are the values ``_normalize_target`` must recover. IPv6 literals
    are always bracketed in the rendered form and the bare host is the literal
    itself (no brackets).
    """
    is_ipv6 = ":" in host
    # The render form is chosen from the set that is valid for the host type:
    # bracketed-IPv6 forms are only used with an IPv6 literal, and the plain
    # host forms are only used with a colon-free hostname.
    if is_ipv6:
        form = rng.choice(
            [
                "bare",
                "bare_ws",
                "host_port",
                "url_port",
                "ipv6_port",
                "ipv6_default",
                "url_ipv6_port",
                "url_ipv6_default",
            ]
        )
    else:
        form = rng.choice(["bare", "bare_ws", "host_port", "url_port", "url_default"])
    if form == "bare":
        return host, host, DEFAULT_PORT
    if form == "bare_ws":
        return f"  \t{host}  ", host, DEFAULT_PORT
    if form == "host_port":
        # An IPv6 literal with a port must be bracketed; an unbracketed
        # ``::1:port`` is ambiguous and is (correctly) kept whole as the host.
        rendered = f"[{host}]:{port}" if is_ipv6 else f"{host}:{port}"
        return rendered, host, port
    if form == "url_port":
        rendered = f"ftp://[{host}]:{port}" if is_ipv6 else f"ftp://{host}:{port}"
        return rendered, host, port
    if form == "url_default":
        return f"ftp://{host}", host, DEFAULT_PORT
    # IPv6 forms: the caller passes the literal as ``host``.
    if form == "ipv6_port":
        return f"[{host}]:{port}", host, port
    if form == "ipv6_default":
        return f"[{host}]", host, DEFAULT_PORT
    if form == "url_ipv6_port":
        return f"ftp://[{host}]:{port}", host, port
    return f"ftp://[{host}]", host, DEFAULT_PORT


def _safe_word(rng: random.Random) -> str:
    """A random lowercase word that contains no server name as a substring."""
    lowered = [s.lower() for s in _SERVERS]
    while True:
        word = "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(1, 8)))
        if not any(name in word for name in lowered):
            return word


def _model_version_findings(name: str | None, version: str | None, gap_len: int) -> list[str]:
    """Re-derive the expected findings from the documented contract.

    A version is only reported when a known ``name`` is present, the gap after
    it is non-empty (so the ``\\b`` boundary holds) and at most 30 non-digit
    characters, and a ``major[.minor[.patch]]`` token follows. Versions whose
    major component is below 3 are additionally flagged as out of support.
    """
    if name is None or version is None:
        return []
    if gap_len < 1 or gap_len > 30:
        return []
    findings = [f"FTP server version: {version}"]
    major = int(version.split(".")[0])
    if major < 3:
        findings.append(
            f"Old FTP server version detected (version {version}; "
            "out of support, may lack security updates)"
        )
    return findings


def _rand_version(rng: random.Random) -> str:
    major = rng.randint(0, 6)
    form = rng.choice(["bare", "minor", "patch"])
    if form == "bare":
        return f"{major}"
    if form == "minor":
        return f"{major}.{rng.randint(0, 9)}"
    return f"{major}.{rng.randint(0, 9)}.{rng.randint(0, 9)}"


# ---------------------------------------------------------------------------
# _normalize_target: generator + round-trip
# ---------------------------------------------------------------------------


def test_normalize_target_round_trip_generated() -> None:
    """A rendered ``(host, port)`` pair must parse back to exactly that pair."""
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        if rng.random() < 0.5:
            host = _rand_host(rng)
        else:
            host = rng.choice(_IPV6_LITERALS)
        port = _rand_port(rng)
        text, want_host, want_port = _render_target(rng, host, port)
        got_host, got_port = _normalize_target(text)
        assert (got_host, got_port) == (want_host, want_port), text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ftp.example.com", ("ftp.example.com", DEFAULT_PORT)),
        ("ftp.example.com:2121", ("ftp.example.com", 2121)),
        ("ftp://ftp.example.com:2121", ("ftp.example.com", 2121)),
        ("ftp://ftp.example.com", ("ftp.example.com", DEFAULT_PORT)),
        ("[::1]:21", ("::1", 21)),
        ("[::1]", ("::1", DEFAULT_PORT)),
        ("ftp://[::1]:21", ("::1", 21)),
        # A non-digit port suffix is not a port: the whole value is the host.
        ("host:abc", ("host:abc", DEFAULT_PORT)),
        ("[::1]:notaport", ("[::1]:notaport", DEFAULT_PORT)),
        # ``str.isdigit`` accepts a leading-zero port; ``int`` then yields 0,
        # which is falsy and falls back to the default port.
        ("host:0", ("host", DEFAULT_PORT)),
        ("host:65535", ("host", 65535)),
        # A negative suffix is not ``isdigit`` -> kept as part of the host.
        ("host:-1", ("host:-1", DEFAULT_PORT)),
    ],
)
def test_normalize_target_curated(text: str, expected: tuple[str, int]) -> None:
    assert _normalize_target(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "   ", "\t\n", "[]:21", "ftp://host:abc", "host:65536", "ftp://[::1"],
)
def test_normalize_target_documented_errors(text: str) -> None:
    with pytest.raises(TargetSpecError):
        _normalize_target(text)


def test_normalize_target_never_raises_other_than_value_error() -> None:
    """Arbitrary text must only ever raise the documented ``TargetSpecError``."""
    rng = random.Random(_PROPERTY_SEED + 1)
    alphabet = string.printable + "éüñ世"
    for _ in range(3000):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24)))
        try:
            host, port = _normalize_target(text)
        except TargetSpecError:
            continue
        except ValueError:  # pragma: no cover - TargetSpecError is a ValueError
            pytest.fail(f"unexpected ValueError for {text!r}")
        assert isinstance(host, str)
        assert isinstance(port, int)


# ---------------------------------------------------------------------------
# _assess_ftp_version: forward model
# ---------------------------------------------------------------------------


def test_assess_ftp_version_generated_against_model() -> None:
    """Banners assembled from a known name/version must match the model."""
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(4000):
        prefix = f"220 {_safe_word(rng)} "
        suffix = f" {_safe_word(rng)}"
        if rng.random() < 0.75:
            name = rng.choice(_SERVERS)
            version = _rand_version(rng)
            # Half the time keep the version within reach (valid), half push it
            # past the 30-non-digit-character window (no match).
            gap_len = rng.randint(1, 30) if rng.random() < 0.7 else rng.randint(31, 45)
            gap = "".join(rng.choice(_GAP_CHARS) for _ in range(gap_len))
            banner = f"{prefix}{name}{gap}{version}{suffix}"
            expected = _model_version_findings(name, version, gap_len)
        else:
            # No server name: a bare version-like token must never be flagged.
            banner = f"{prefix}{_rand_version(rng)}{suffix}"
            expected = []
        assert _assess_ftp_version(banner) == expected, banner


@pytest.mark.parametrize(
    ("banner", "expected"),
    [
        ("220 (vsFTPd 3.0.3)", ["FTP server version: 3.0.3"]),
        (
            "220 (vsFTPd 2.3.4)",
            [
                "FTP server version: 2.3.4",
                "Old FTP server version detected (version 2.3.4; "
                "out of support, may lack security updates)",
            ],
        ),
        (
            "220 ProFTPD 1.3.5 Server",
            [
                "FTP server version: 1.3.5",
                "Old FTP server version detected (version 1.3.5; "
                "out of support, may lack security updates)",
            ],
        ),
        ("220 FileZilla 0.9.8 beta", [
            "FTP server version: 0.9.8",
            "Old FTP server version detected (version 0.9.8; "
            "out of support, may lack security updates)",
        ]),
        ("220 Microsoft FTP 7.5", ["FTP server version: 7.5"]),
        # Bare single-component majors are reported (and flagged if < 3).
        (
            "220 (vsFTPd 2)",
            [
                "FTP server version: 2",
                "Old FTP server version detected (version 2; "
                "out of support, may lack security updates)",
            ],
        ),
        (
            "220 ProFTPD 1 Server",
            [
                "FTP server version: 1",
                "Old FTP server version detected (version 1; "
                "out of support, may lack security updates)",
            ],
        ),
        ("220 vsFTPd 3", ["FTP server version: 3"]),
        ("220 Microsoft FTP 7", ["FTP server version: 7"]),
        # Case-insensitive server name.
        (
            "220 (VsFtPd 2.3.4)",
            [
                "FTP server version: 2.3.4",
                "Old FTP server version detected (version 2.3.4; "
                "out of support, may lack security updates)",
            ],
        ),
        # No word boundary between name and version -> no match.
        ("vsFTPd3.0.3", []),
        # An IPv4 address is never mistaken for a version.
        ("220 192.168.1.1 FTP server ready", []),
        ("220 ftp.example.com FTP server ready", []),
        (None, []),
        ("", []),
    ],
)
def test_assess_ftp_version_curated(banner: str | None, expected: list[str]) -> None:
    assert _assess_ftp_version(banner) == expected


def test_assess_ftp_version_never_raises() -> None:
    """Arbitrary text must never raise from the version assessor."""
    rng = random.Random(_PROPERTY_SEED + 3)
    alphabet = string.printable + "éüñ世"
    for _ in range(3000):
        banner = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        result = _assess_ftp_version(banner)
        assert isinstance(result, list)
        assert all(isinstance(item, str) for item in result)