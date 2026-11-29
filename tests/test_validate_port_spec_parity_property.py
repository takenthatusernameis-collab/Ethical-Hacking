"""Property-based tests for the ``validate``/``scanner`` port-spec parity.

``ethscan.validate._validate_port_spec`` documents (see the comment at the top
of the function) that it "must accept exactly the specifications the scanners
accept" -- i.e. it has to agree with ``ethscan.scanner.parse_port_range`` on
*validity* and, when valid, on the *expanded port set*. The existing
``test_validate_port_spec_parity_with_scanner`` only pins this contract with a
handful of fixed examples, so a regression on an untested input shape (a stray
separator, an inverted or out-of-range range, surrounding whitespace, a
non-numeric token) could slip through.

These tests lock the contract against the scanner parser itself (the independent
oracle for "what the scanners accept") over randomly generated specifications,
following the ``tests/test_validate_ports_to_ranges_property.py`` precedent
(fixed seed, no ethscan-constant imports beyond the two functions under test).
"""
import random

from ethscan.scanner import PortSpecError, parse_port_range
from ethscan.validate import _validate_port_spec

_SEED = 20261129


def _rand_token(rng: random.Random) -> str:
    r = rng.random()
    if r < 0.20:
        return str(rng.randint(-5, 70000))
    if r < 0.40:
        return f"{rng.randint(-5, 70000)}-{rng.randint(-5, 70000)}"
    if r < 0.50:
        return "".join(rng.choice("0123456789-,  ") for _ in range(rng.randint(0, 5)))
    if r < 0.58:
        return ""
    if r < 0.68:
        return f"  {rng.randint(0, 65535)}  "
    if r < 0.76:
        return f"{rng.randint(0, 65535)}-{rng.randint(0, 65535)}"
    return str(rng.randint(0, 65535))


def _rand_spec(rng: random.Random) -> str:
    return ",".join(_rand_token(rng) for _ in range(rng.randint(1, 5)))


def test_validate_port_spec_parity_with_scanner_random() -> None:
    rng = random.Random(_SEED)
    for _ in range(40000):
        spec = _rand_spec(rng)
        result = _validate_port_spec(spec)
        try:
            scanner_ports: list[int] | None = parse_port_range(spec)
        except PortSpecError:
            scanner_ports = None
        if scanner_ports is None:
            assert result["valid"] is False, spec
            assert result["ports"] == [], spec
            assert result["count"] == 0, spec
            assert result["error"] is not None, spec
        else:
            assert result["valid"] is True, spec
            assert result["ports"] == scanner_ports, spec
            assert result["count"] == len(scanner_ports), spec
            assert result["error"] is None, spec


def test_validate_port_spec_parity_empty() -> None:
    result = _validate_port_spec("")
    assert result["valid"] is False
    assert result["ports"] == []


def test_validate_port_spec_parity_single() -> None:
    result = _validate_port_spec("80")
    assert result["valid"] is True
    assert result["ports"] == parse_port_range("80")


def test_validate_port_spec_parity_range() -> None:
    spec = "8000-8002"
    result = _validate_port_spec(spec)
    assert result["valid"] is True
    assert result["ports"] == parse_port_range(spec)


def test_validate_port_spec_parity_stray_separator() -> None:
    for spec in (",80", "80,", "80,,443", "80, ,443"):
        result = _validate_port_spec(spec)
        assert result["valid"] is False, spec
        try:
            parse_port_range(spec)
        except PortSpecError:
            pass
        else:  # pragma: no cover - scanner must reject these too
            raise AssertionError(f"scanner accepted {spec!r}")


def test_validate_port_spec_parity_inverted_and_out_of_range() -> None:
    for spec in ("90-80", "70000", "70000-70001", "-1"):
        result = _validate_port_spec(spec)
        assert result["valid"] is False, spec
        try:
            parse_port_range(spec)
        except PortSpecError:
            pass
        else:  # pragma: no cover - scanner must reject these too
            raise AssertionError(f"scanner accepted {spec!r}")