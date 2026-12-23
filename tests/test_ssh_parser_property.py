"""Property tests for the pure SSH parsing helpers in :mod:`ethscan.ssh`.

``_parse_ssh_banner`` (RFC 4253 banner decomposition), ``_parse_kexinit``
(SSH_MSG_KEXINIT name-list extraction) and ``_analyze_algorithms`` (weak/strong
partitioning) feed the JSON/Markdown/CSV SSH assessment reports and the
weak-algorithm findings. ``tests/test_ssh.py`` only spot-checks them with fixed
examples, so a regression in the dash-splitting, the name-list offset walk, the
truncation handling, or the weak/strong partition would pass the examples.

These seeded property tests lock the full contract against independent LOCAL
oracles (no ethscan helper / constant is imported by the oracles).
"""
from __future__ import annotations

import random
import struct
from typing import Any

from ethscan import ssh

_SEED = 20261130

# The ten SSH_MSG_KEXINIT name-lists, in wire order.
_KEXINIT_KEYS = [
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


def _oracle_banner(banner: str) -> dict[str, Any]:
    """Independent RFC 4253 banner decomposition.

    ``SSH-protoversion-softwareversion-sp[comments]``: split on the first two
    dashes; the software version is the first whitespace token of the remainder
    and anything after it is the comment.
    """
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
    tokens = remainder.split(" ", 1)
    software = tokens[0]
    comments = tokens[1] if len(tokens) > 1 else ""
    result["comments"] = comments or None
    if "_" in software:
        name, _, version = software.partition("_")
        result["software_name"] = name or None
        result["software_version"] = version or None
    else:
        result["software_name"] = software or None
    return result


def _encode_name_list(names: list[str]) -> bytes:
    data = ",".join(names).encode("ascii")
    return struct.pack(">I", len(data)) + data


def _build_kexinit(name_lists: list[list[str]]) -> bytes:
    """Independent SSH_MSG_KEXINIT encoder (msg_type + cookie + 10 lists)."""
    payload = b"\x14" + b"\x00" * 16
    for names in name_lists:
        payload += _encode_name_list(names)
    return payload


def _oracle_kexinit(name_lists: list[list[str]]) -> dict[str, list[str]]:
    expected: dict[str, list[str]] = {}
    for key, names in zip(_KEXINIT_KEYS, name_lists, strict=False):
        expected[key] = [x for x in ",".join(names).split(",") if x]
    return expected


def test_parse_ssh_banner_matches_oracle_random() -> None:
    rng = random.Random(_SEED)
    alphabet = "abcXYZ019._- "
    for _ in range(5000):
        banner = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 30)))
        assert ssh._parse_ssh_banner(banner) == _oracle_banner(banner)


def test_parse_ssh_banner_deterministic_edge_cases() -> None:
    assert ssh._parse_ssh_banner("") == _oracle_banner("")
    assert ssh._parse_ssh_banner("SSH-2.0") == _oracle_banner("SSH-2.0")
    assert ssh._parse_ssh_banner("SSH-2.0-") == _oracle_banner("SSH-2.0-")
    full = "SSH-2.0-OpenSSH_8.9 Ubuntu-3ubuntu0.6"
    assert ssh._parse_ssh_banner(full) == _oracle_banner(full)
    padded = "SSH-2.0-OpenSSH_9.3p1"
    assert ssh._parse_ssh_banner(padded) == _oracle_banner(padded)
    multi_dash = "SSH-2.0-OpenSSH_8.9-Ubuntu-3"
    assert ssh._parse_ssh_banner(multi_dash) == _oracle_banner(multi_dash)


def test_parse_kexinit_roundtrips_against_encoder_oracle() -> None:
    rng = random.Random(_SEED)
    pool = ["a", "b", "curve25519-sha256", "hmac-md5", "aes128-ctr", "x,y", ""]
    for _ in range(3000):
        name_lists = [
            [rng.choice(pool) for _ in range(rng.randint(0, 4))] for _ in range(10)
        ]
        payload = _build_kexinit(name_lists)
        assert ssh._parse_kexinit(payload) == _oracle_kexinit(name_lists)


def test_parse_kexinit_truncation_never_crashes() -> None:
    base = _build_kexinit(
        [["a", "b"], ["c"], ["d", "e", "f"], ["g"], ["h"], ["i"], ["j"], ["k"], ["l"], ["m"]]
    )
    for cut in range(len(base) + 1):
        parsed = ssh._parse_kexinit(base[:cut])
        assert isinstance(parsed, dict)
        for value in parsed.values():
            assert isinstance(value, list)


def test_parse_kexinit_too_short_and_bad_length() -> None:
    assert ssh._parse_kexinit(b"") == {}
    assert ssh._parse_kexinit(b"\x14\x00\x00") == {}
    # A name-list length field that runs past the buffer stops the walk.
    truncated = b"\x14" + b"\x00" * 16 + struct.pack(">I", 100) + b"ab"
    parsed = ssh._parse_kexinit(truncated)
    assert isinstance(parsed, dict)


# Small hand-derived per-category weak/strong samples (independent of the
# module's constant sets) plus an "other" token that must be in neither.
_WEAK = {
    "kex": {"diffie-hellman-group1-sha1"},
    "host_key": {"ssh-dss"},
    "cipher": {"aes128-cbc"},
    "mac": {"hmac-md5"},
}
_STRONG = {
    "kex": {"curve25519-sha256"},
    "host_key": {"ssh-ed25519"},
    "cipher": {"aes128-ctr"},
    "mac": {"hmac-sha2-256-etm@openssh.com"},
}
_OTHER = "other-xyz-algo"


def _random_algo_list(rng: random.Random, weak: set[str], strong: set[str]) -> list[str]:
    pool = sorted(weak | strong) + [_OTHER]
    return [rng.choice(pool) for _ in range(rng.randint(0, 5))]


def test_analyze_algorithms_partitions_against_local_oracle() -> None:
    rng = random.Random(_SEED)
    for _ in range(3000):
        kex = _random_algo_list(rng, _WEAK["kex"], _STRONG["kex"])
        host_key = _random_algo_list(rng, _WEAK["host_key"], _STRONG["host_key"])
        c2s = _random_algo_list(rng, _WEAK["cipher"], _STRONG["cipher"])
        s2c = _random_algo_list(rng, _WEAK["cipher"], _STRONG["cipher"])
        m2s = _random_algo_list(rng, _WEAK["mac"], _STRONG["mac"])
        s2m = _random_algo_list(rng, _WEAK["mac"], _STRONG["mac"])
        algorithms = {
            "kex_algorithms": kex,
            "server_host_key_algorithms": host_key,
            "encryption_algorithms_client_to_server": c2s,
            "encryption_algorithms_server_to_client": s2c,
            "mac_algorithms_client_to_server": m2s,
            "mac_algorithms_server_to_client": s2m,
        }
        result = ssh._analyze_algorithms(algorithms)

        assert result["kex_algorithms"]["supported"] == kex
        assert result["kex_algorithms"]["weak"] == [a for a in kex if a in _WEAK["kex"]]
        assert result["kex_algorithms"]["strong"] == [a for a in kex if a in _STRONG["kex"]]

        assert result["host_key_algorithms"]["supported"] == host_key
        assert result["host_key_algorithms"]["weak"] == [a for a in host_key if a in _WEAK["host_key"]]
        assert result["host_key_algorithms"]["strong"] == [a for a in host_key if a in _STRONG["host_key"]]

        all_ciphers = c2s + s2c
        expected_ciphers = list(dict.fromkeys(all_ciphers))
        # Combined lists must be first-seen ordered: set iteration order is
        # hash-seed dependent and would make JSON/CSV output nondeterministic.
        assert result["encryption_algorithms"]["supported"] == expected_ciphers
        assert result["encryption_algorithms"]["weak"] == [
            a for a in expected_ciphers if a in _WEAK["cipher"]
        ]
        assert result["encryption_algorithms"]["strong"] == [
            a for a in expected_ciphers if a in _STRONG["cipher"]
        ]

        all_macs = m2s + s2m
        expected_macs = list(dict.fromkeys(all_macs))
        assert result["mac_algorithms"]["supported"] == expected_macs
        assert result["mac_algorithms"]["weak"] == [
            a for a in expected_macs if a in _WEAK["mac"]
        ]
        assert result["mac_algorithms"]["strong"] == [
            a for a in expected_macs if a in _STRONG["mac"]
        ]


def test_analyze_algorithms_other_is_neither_weak_nor_strong() -> None:
    algorithms = {
        "kex_algorithms": [_OTHER],
        "server_host_key_algorithms": [_OTHER],
        "encryption_algorithms_client_to_server": [_OTHER],
        "encryption_algorithms_server_to_client": [_OTHER],
        "mac_algorithms_client_to_server": [_OTHER],
        "mac_algorithms_server_to_client": [_OTHER],
    }
    result = ssh._analyze_algorithms(algorithms)
    for category in ("kex_algorithms", "host_key_algorithms", "encryption_algorithms", "mac_algorithms"):
        assert result[category]["weak"] == []
        assert result[category]["strong"] == []
        assert _OTHER in result[category]["supported"]


def test_analyze_algorithms_empty() -> None:
    result = ssh._analyze_algorithms({})
    for category in ("kex_algorithms", "host_key_algorithms", "encryption_algorithms", "mac_algorithms"):
        assert result[category] == {"supported": [], "weak": [], "strong": []}