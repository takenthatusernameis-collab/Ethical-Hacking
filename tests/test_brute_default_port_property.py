"""Property tests locking the pure ``brute._default_port`` helper.

``ethscan.brute._default_port`` maps a protocol name to its conventional
default TCP port. Its documented contract (``ethscan/brute.py``) is tiny but
has one sharp edge that the existing suite never pins directly:

* ``"ssh"`` (exact, case-sensitive) -> ``DEFAULT_SSH_PORT`` (22);
* *every* other value -> ``DEFAULT_FTP_PORT`` (21) -- including ``"ftp"``,
  ``"SSH"``, ``"ssh "``, ``"sftp"``, the empty string, and non-string objects.

``run_brute`` only ever passes a value already validated against
``SUPPORTED_PROTOCOLS`` (``{"ftp", "ssh"}``), so the function is exercised
indirectly and no ``test_*`` module names it. ``brute`` has no ``*_property.py``
and no ``oracle_verify_*`` counterpart, so a regression that flipped the
comparison (e.g. ``protocol.lower() == "ssh"`` or an inverted default) would
slip past the current suite.

These tests use an *independent* from-scratch oracle that re-derives the answer
directly from the documented contract and never calls ``_default_port``.
Thousands of generated inputs are asserted to agree exactly, and targeted cases
pin the case-sensitivity edge, the non-string fall-through, the integer type,
and agreement with the module's published port constants.
"""

from __future__ import annotations

import random

import pytest

from ethscan import brute
from ethscan.brute import _default_port

_PROPERTY_SEED = 20261201

# Independent statement of the contract, kept local so the oracle never reads
# ethscan's module state. Re-derived from the documented defaults:
# SSH is conventionally on 22, FTP on 21.
_SSH_PORT = 22
_FTP_PORT = 21


def _oracle(protocol: object) -> int:
    """Re-derive ``_default_port`` from the spec (never calls it)."""
    return _SSH_PORT if protocol == "ssh" else _FTP_PORT


# Curated spec vectors straight from the documented contract.
_SPEC_VECTORS: list[tuple[object, int]] = [
    ("ssh", _SSH_PORT),
    ("ftp", _FTP_PORT),
    ("", _FTP_PORT),
    ("SSH", _FTP_PORT),  # case-sensitive: not the exact literal "ssh"
    ("Ssh", _FTP_PORT),
    ("sSH", _FTP_PORT),
    ("ssh ", _FTP_PORT),  # trailing whitespace is not stripped
    (" ssh", _FTP_PORT),
    ("ssh\n", _FTP_PORT),
    ("sftp", _FTP_PORT),
    ("ssh2", _FTP_PORT),
    ("22", _FTP_PORT),
    ("scp", _FTP_PORT),
    ("telnet", _FTP_PORT),
    ("\u0441\u0441\u0445", _FTP_PORT),  # Cyrillic lookalikes, not ASCII "ssh"
    ("\uff53\uff53\uff48", _FTP_PORT),  # fullwidth lookalikes
]


@pytest.mark.parametrize("protocol, expected", _SPEC_VECTORS)
def test_spec_vectors(protocol: object, expected: int) -> None:
    assert _default_port(protocol) == expected  # type: ignore[arg-type]


def test_matches_documented_constants() -> None:
    """The published module constants are the values the contract promises."""
    assert brute.DEFAULT_SSH_PORT == _SSH_PORT
    assert brute.DEFAULT_FTP_PORT == _FTP_PORT
    assert _default_port("ssh") == brute.DEFAULT_SSH_PORT
    assert _default_port("ftp") == brute.DEFAULT_FTP_PORT


def test_supported_protocols_resolve_to_their_defaults() -> None:
    """Every protocol ``run_brute`` accepts resolves to its documented default."""
    assert brute.SUPPORTED_PROTOCOLS == {"ftp", "ssh"}
    for protocol in brute.SUPPORTED_PROTOCOLS:
        port = _default_port(protocol)
        assert port == _oracle(protocol)
    assert _default_port("ftp") == _FTP_PORT
    assert _default_port("ssh") == _SSH_PORT
    assert _FTP_PORT != _SSH_PORT


def test_result_is_a_plain_int() -> None:
    """The return type is ``int`` (and never ``bool``)."""
    for protocol in ("ssh", "ftp", "", "SSH", "sftp"):
        result = _default_port(protocol)
        assert type(result) is int
        assert result in (_FTP_PORT, _SSH_PORT)


def test_non_ssh_strings_all_fall_through_to_ftp() -> None:
    """A broad corpus of non-``"ssh"`` strings yields the FTP default."""
    corpus = [
        "ftp",
        "FTP",
        "ssh\x00",
        "\x00ssh",
        "sshssh",
        "s s h",
        "ssh\t",
        "\tssh",
        "ssh\r\n",
        "SSH",
        "Ssh",
        "sSh",
        "ss h",
        "sftp",
        "ftps",
        "scp",
        "rsync",
        "http",
        "https",
        "0",
        "-1",
        "  ",
        "\n",
        "\t",
        "null",
        "None",
        "true",
        "22",
        "21",
        "ssh\x1b",
    ]
    for protocol in corpus:
        assert _default_port(protocol) == _FTP_PORT
        assert _default_port(protocol) == _oracle(protocol)


def test_seeded_fuzz_matches_oracle() -> None:
    """4000 seeded random strings agree exactly with the oracle."""
    rng = random.Random(_PROPERTY_SEED)
    alphabet = "sshftpx0129 \t\n\r\x00_-./\u0441\uff53"
    for _ in range(4000):
        length = rng.randint(0, 12)
        protocol = "".join(rng.choice(alphabet) for _ in range(length))
        assert _default_port(protocol) == _oracle(protocol)


def test_seeded_fuzz_biased_to_ssh_neighbours() -> None:
    """A fuzz biased toward ``"ssh"`` mutations still matches the oracle."""
    rng = random.Random(_PROPERTY_SEED + 1)
    bases = ["ssh", "ftp", "SSH", "sftp", "ssh ", ""]
    for _ in range(4000):
        base = list(rng.choice(bases))
        for _ in range(rng.randint(0, 3)):
            if base and rng.random() < 0.5:
                del base[rng.randrange(len(base))]
            else:
                base.insert(rng.randint(0, len(base)), rng.choice("sshftpx "))
        protocol = "".join(base)
        assert _default_port(protocol) == _oracle(protocol)


def test_never_raises_hostile_fuzz() -> None:
    """3000 hostile non-string inputs never raise and stay in {21, 22}."""
    rng = random.Random(_PROPERTY_SEED + 2)
    hostile: list[object] = [
        None,
        True,
        False,
        0,
        1,
        -1,
        22,
        21,
        3.14,
        float("nan"),
        float("inf"),
        b"ssh",
        bytearray(b"ssh"),
        ["ssh"],
        ("ssh",),
        {"ssh": 1},
        {"ssh"},
        frozenset({"ssh"}),
        object(),
        complex(1, 2),
    ]
    for _ in range(3000):
        hostile.append(rng.choice(hostile) if rng.random() < 0.5 else rng.random())
    for value in hostile:
        result = _default_port(value)  # type: ignore[arg-type]
        assert type(result) is int
        assert result in (_FTP_PORT, _SSH_PORT)
        assert result == _oracle(value)


def test_equality_ducktyping_is_the_only_ssh_path() -> None:
    """Any object that compares equal to ``"ssh"`` selects the SSH port."""

    class _EqSsh:
        def __eq__(self, other: object) -> bool:
            return other == "ssh"

        __hash__ = None  # type: ignore[assignment]

    class _EqAnything:
        def __eq__(self, other: object) -> bool:
            return True

        __hash__ = None  # type: ignore[assignment]

    assert _default_port(_EqSsh()) == _SSH_PORT  # type: ignore[arg-type]
    # ``_EqAnything`` is equal to "ssh" too, so the ``== "ssh"`` test is True.
    assert _default_port(_EqAnything()) == _SSH_PORT  # type: ignore[arg-type]