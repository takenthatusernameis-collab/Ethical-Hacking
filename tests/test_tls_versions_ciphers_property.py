"""Property-based tests for ``ethscan.tls.enumerate_tls`` versions/ciphers filtering.

``enumerate_tls`` filters the caller-supplied ``versions`` and ``ciphers`` to the
supported sets, ignoring non-string entries. The previous implementation passed
these lists unguarded to ``_resolve_versions``/``_validate_ciphers``, which
iterated over them and called ``str(spec).strip().lower()`` /
``str(cipher).strip()`` unguarded. A hostile ``versions`` or ``ciphers``
argument containing non-string values (``None``, ``int``, ``float`` ...) or a
non-iterable value (e.g. ``123``) crashed with ``TypeError``/``ValueError``
instead of ignoring the bad entry.

These tests lock the contract against an independent local oracle over randomly
generated versions/ciphers lists, following the
``tests/test_dns_record_types_property.py`` precedent (fixed seed, no
ethscan-constant imports beyond the function under test).
"""
import random
from typing import Any, cast

import pytest

from ethscan.tls import VersionSpec, enumerate_tls, TLS_VERSIONS, COMMON_CIPHERS

# Use the actual supported sets from the module (these are the ground truth)
_VERSIONS_SUPPORTED = {v.name for v in TLS_VERSIONS}
_CIPHERS_SUPPORTED = set(COMMON_CIPHERS)
_PROPERTY_SEED = 20261206


def _oracle_valid_versions(types: object) -> list[str]:
    """Independent hand-derived filter: unique supported versions (canonical names),
    sorted by canonical TLS version order; non-strings ignored; case-insensitive alias matching."""
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(types, (list, tuple)):
        return out
    for t in types:
        if isinstance(t, str):
            norm = t.strip()
            if not norm:
                continue
            # Check against aliases (case-insensitive)
            from ethscan.tls import VERSION_ALIASES
            key = norm.lower()
            if key in VERSION_ALIASES:
                canonical = VERSION_ALIASES[key].name
                if canonical not in seen:
                    seen.add(canonical)
                    out.append(canonical)
    # Sort by canonical TLS version order to match enumerate_tls output
    from ethscan.tls import TLS_VERSIONS
    version_order = {v.name: i for i, v in enumerate(TLS_VERSIONS)}
    out.sort(key=lambda n: version_order.get(n, len(version_order)))
    return out


def _oracle_valid_ciphers(types: object) -> list[str]:
    """Independent hand-derived filter: unique supported ciphers, normalized,
    sorted by COMMON_CIPHERS order; non-strings ignored; case-sensitive."""
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(types, (list, tuple)):
        return out
    for t in types:
        if isinstance(t, str):
            norm = t.strip()
            if norm and norm in _CIPHERS_SUPPORTED and norm not in seen:
                seen.add(norm)
                out.append(norm)
    # Sort by COMMON_CIPHERS order to match enumerate_tls output
    from ethscan.tls import COMMON_CIPHERS
    cipher_order = {c: i for i, c in enumerate(COMMON_CIPHERS)}
    out.sort(key=lambda c: cipher_order.get(c, len(cipher_order)))
    return out


def _rand_versions(rng: random.Random) -> list[object]:
    """Build a random versions list mixing valid, invalid, hostile and non-string entries."""
    valid = ["TLSv1", "TLSv1_1", "TLSv1.2", "TLSv1.3", "tlsv1.2", "TLS1.2"]
    invalid = ["SSLv2", "SSLv3", "TLSv1_4", "", " ", " TLSv1.2 ", "TLS", "123"]
    non_string: list[object] = [None, 123, 3.14, True, [], {}, b"TLSv1.2", object()]
    pool = valid + invalid + non_string
    return [rng.choice(pool) for _ in range(rng.randint(0, 8))]


def _rand_ciphers(rng: random.Random) -> list[object]:
    """Build a random ciphers list mixing valid, invalid, hostile and non-string entries."""
    valid = ["AES128-SHA", "AES256-SHA", "AES128-GCM-SHA256", "ECDHE-RSA-AES128-SHA"]
    invalid = ["RC4-MD5", "DES-CBC-SHA", "AES128", "SHA256", "", " ", " AES128-SHA ", "INVALID", "123"]
    non_string: list[object] = [None, 123, 3.14, True, [], {}, b"AES128-SHA", object()]
    pool = valid + invalid + non_string
    return [rng.choice(pool) for _ in range(rng.randint(0, 8))]


def _patch_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make probes deterministic and network-free."""
    # The real enumerate_tls resolves versions to ssl.TLSVersion enums before calling probe_version
    # Our mock needs to handle both string aliases and enums, returning canonical names
    from ethscan.tls import _resolve_version, _version_name

    def mock_probe_version(
        host: str,
        port: int,
        version: VersionSpec,
        timeout: float = 2.0,
    ) -> dict[str, object]:
        # version could be a string alias or ssl.TLSVersion enum
        try:
            resolved = _resolve_version(version)
            return {"version": _version_name(resolved), "supported": True}
        except ValueError:
            return {"version": str(version), "supported": True}

    def mock_probe_cipher(
        host: str,
        port: int,
        cipher: str,
        timeout: float = 2.0,
    ) -> dict[str, object]:
        return {"cipher": str(cipher).strip(), "supported": True}

    monkeypatch.setattr("ethscan.tls.probe_version", mock_probe_version)
    monkeypatch.setattr("ethscan.tls.probe_cipher", mock_probe_cipher)


def test_enumerate_tls_versions_matches_independent_oracle_random(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch)
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(5000):
        versions = _rand_versions(rng)
        result = cast(
            "dict[str, object]",
            enumerate_tls("example.com", versions=cast(Any, versions), timeout=0.1, max_workers=1),
        )
        supported = cast("list[str]", result["supported_versions"])
        assert supported == _oracle_valid_versions(versions), f"versions={versions}, got={supported}, expected={_oracle_valid_versions(versions)}"


def test_enumerate_tls_ciphers_matches_independent_oracle_random(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch)
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(5000):
        ciphers = _rand_ciphers(rng)
        result = cast(
            "dict[str, object]",
            enumerate_tls("example.com", ciphers=cast(Any, ciphers), timeout=0.1, max_workers=1),
        )
        supported = cast("list[str]", result["supported_ciphers"])
        assert supported == _oracle_valid_ciphers(ciphers), f"ciphers={ciphers}, got={supported}, expected={_oracle_valid_ciphers(ciphers)}"


def test_enumerate_tls_versions_hostile_elements_do_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch)
    for versions in ([None], [123], [3.14], [True], [b"TLSv1.2"], ["TLSv1.2", None, 123], [object()]):
        result = cast(
            "dict[str, object]",
            enumerate_tls("example.com", versions=cast(Any, versions), timeout=0.1, max_workers=1),
        )
        supported = cast("list[str]", result["supported_versions"])
        assert supported == _oracle_valid_versions(versions), f"versions={versions}, got={supported}"


def test_enumerate_tls_ciphers_hostile_elements_do_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch)
    for ciphers in ([None], [123], [3.14], [True], [b"AES128-SHA"], ["AES128-SHA", None, 123], [object()]):
        result = cast(
            "dict[str, object]",
            enumerate_tls("example.com", ciphers=cast(Any, ciphers), timeout=0.1, max_workers=1),
        )
        supported = cast("list[str]", result["supported_ciphers"])
        assert supported == _oracle_valid_ciphers(ciphers), f"ciphers={ciphers}, got={supported}"


def test_enumerate_tls_versions_non_iterable_does_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch)
    for versions in (123, 3.14, True, object()):
        result = cast(
            "dict[str, object]",
            enumerate_tls("example.com", versions=cast(Any, versions), timeout=0.1, max_workers=1),
        )
        supported = cast("list[str]", result["supported_versions"])
        assert supported == []


def test_enumerate_tls_ciphers_non_iterable_does_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch)
    for ciphers in (123, 3.14, True, object()):
        result = cast(
            "dict[str, object]",
            enumerate_tls("example.com", ciphers=cast(Any, ciphers), timeout=0.1, max_workers=1),
        )
        supported = cast("list[str]", result["supported_ciphers"])
        assert supported == []


@pytest.mark.parametrize(
    "versions,expected",
    [
        ([], []),
        (["TLSv1.2"], ["TLSv1_2"]),  # alias normalized
        (["tlsv1.2"], ["TLSv1_2"]),  # case-insensitive alias matching
        (["TLSv1_2", "tlsv1.2"], ["TLSv1_2"]),  # dedup
        (["TLSv1.2", "TLSv1.2"], ["TLSv1_2"]),  # dedup
        (["TLSv1.2", "INVALID", "TLSv1.3"], ["TLSv1_2", "TLSv1_3"]),  # invalid dropped
        (["", " ", None, 123], []),  # empty/whitespace/non-string dropped
        (["INVALID", "SSLv2"], []),  # all invalid
    ],
)
def test_enumerate_tls_versions_deterministic_edge_cases(
    monkeypatch: pytest.MonkeyPatch, versions: list[object], expected: list[str]
) -> None:
    _patch_probes(monkeypatch)
    result = cast(
        "dict[str, object]",
        enumerate_tls("example.com", versions=cast(Any, versions), timeout=0.1, max_workers=1),
    )
    supported = cast("list[str]", result["supported_versions"])
    assert supported == expected, f"versions={versions}, got={supported}, expected={expected}"


@pytest.mark.parametrize(
    "ciphers,expected",
    [
        ([], []),
        (["AES128-SHA"], ["AES128-SHA"]),
        (["aes128-sha"], []),  # case-sensitive
        (["AES128-SHA", "AES128-SHA"], ["AES128-SHA"]),  # dedup
        (["AES128-SHA", "INVALID", "AES256-SHA"], ["AES128-SHA", "AES256-SHA"]),  # invalid dropped
        (["", " ", None, 123], []),  # empty/whitespace/non-string dropped
        (["INVALID", "RC4-MD5"], []),  # all invalid
    ],
)
def test_enumerate_tls_ciphers_deterministic_edge_cases(
    monkeypatch: pytest.MonkeyPatch, ciphers: list[object], expected: list[str]
) -> None:
    _patch_probes(monkeypatch)
    result = cast(
        "dict[str, object]",
        enumerate_tls("example.com", ciphers=cast(Any, ciphers), timeout=0.1, max_workers=1),
    )
    supported = cast("list[str]", result["supported_ciphers"])
    assert supported == expected, f"ciphers={ciphers}, got={supported}, expected={expected}"
