"""Property tests locking ``mac._normalize_target`` and ``mac._strip_mac_port``.

``_normalize_target`` turns a user-supplied target (a bare MAC, a ``MAC:port``,
or a URL whose authority is a MAC) into the bare MAC that is sent to the vendor
API and used for OUI extraction. A regression that truncated a colon-separated
MAC to its first octet (the historical ``urlparse`` ``hostname`` bug), or that
leaked a ``:port``/userinfo into the reported domain, would fabricate an OUI
from the wrong bytes and send it to the API. ``_strip_mac_port`` is the shared
helper that drops an appended ``:port`` while leaving non-MACs untouched.

The sibling helpers (``_is_mac_address``, ``_normalize_mac_for_api``,
``_extract_oui``) are already property-tested in
``tests/test_mac_is_mac_address_property.py``; these two were only covered by
fixed examples. The tests below use an *independent* oracle (a MAC is twelve
ASCII hex digits once ``:``/``-``/``.`` are removed; a ``MAC:port`` is a MAC
followed by ``:`` and a decimal port) and build valid MACs from known octets so
the expected answer is known by construction.
"""

from __future__ import annotations

import random

import pytest

from ethscan.mac import _normalize_target, _strip_mac_port
from ethscan.target import TargetSpecError

_PROPERTY_SEED = 20261129
_HEX = "0123456789abcdefABCDEF"
_SEPARATORS = (":", "-", ".", "")


def _random_mac(rng: random.Random) -> str:
    """Build a random valid MAC address with randomised separators and case."""
    octets = [rng.randint(0, 255) for _ in range(6)]
    sep = rng.choice(_SEPARATORS)
    return sep.join(
        ("%02X" % o) if rng.random() < 0.5 else ("%02x" % o) for o in octets
    )


def _oracle_strip_mac_port(value: str) -> str:
    """Independent oracle for ``_strip_mac_port``.

    A trailing ``:port`` is dropped exactly when the part before the last colon
    is itself a MAC address (twelve ASCII hex digits after separator removal).
    """
    head, sep, _tail = value.rpartition(":")
    if sep and _oracle_is_mac(head):
        return head
    return value


def _oracle_is_mac(value: str) -> bool:
    cleaned = value.replace(":", "").replace("-", "").replace(".", "")
    return len(cleaned) == 12 and all(c in _HEX for c in cleaned)


def test_normalize_target_bare_mac_any_separator_and_case() -> None:
    """A bare valid MAC normalises to its lower-case form, separators kept."""
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        mac = _random_mac(rng)
        assert _normalize_target(mac) == mac.lower()
        assert _normalize_target(f"  {mac}  ") == mac.lower()


def test_normalize_target_strips_appended_port() -> None:
    """A ``MAC:port`` (bare or in a URL authority) yields the MAC, not the port."""
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(4000):
        mac = _random_mac(rng)
        port = rng.randint(0, 65535)
        expected = mac.lower()
        assert _normalize_target(f"{mac}:{port}") == expected
        assert _normalize_target(f"https://{mac}:{port}/") == expected
        assert _normalize_target(f"https://{mac}/") == expected


def test_strip_mac_port_matches_oracle() -> None:
    """Impl and oracle agree on random strings (drop port iff head is a MAC)."""
    rng = random.Random(_PROPERTY_SEED + 2)
    alphabet = _HEX + ":-. _+"
    for _ in range(20000):
        candidate = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 20)))
        assert _strip_mac_port(candidate) == _oracle_strip_mac_port(candidate)


def test_strip_mac_port_roundtrip_on_valid_macs() -> None:
    """For any valid MAC, ``MAC:port`` -> ``MAC`` and ``MAC`` -> ``MAC``."""
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(4000):
        mac = _random_mac(rng)
        port = rng.randint(0, 65535)
        assert _strip_mac_port(f"{mac}:{port}") == mac
        assert _strip_mac_port(mac) == mac


def test_normalize_target_end_to_end_yields_bare_hex() -> None:
    """For any MAC form, the API normalisation of the target is twelve hex digits."""
    from ethscan.mac import _normalize_mac_for_api

    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(3000):
        mac = _random_mac(rng)
        port = rng.randint(0, 65535)
        for target in (mac, f"{mac}:{port}", f"https://{mac}/", f"https://{mac}:{port}/"):
            bare = _normalize_mac_for_api(_normalize_target(target))
            assert len(bare) == 12
            assert all(c in "0123456789abcdef" for c in bare)


@pytest.mark.parametrize("target", ["", "   ", "https://", "://no-host"])
def test_normalize_target_rejects_hostless_targets(target: str) -> None:
    """A target with no usable host raises ``TargetSpecError`` (a ``ValueError``)."""
    with pytest.raises(TargetSpecError):
        _normalize_target(target)
    assert isinstance(TargetSpecError("x"), ValueError)