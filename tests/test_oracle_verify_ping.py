"""Oracle verification tests for ethscan.ping pure ICMP helpers.

These tests verify the pure helper functions in ethscan.ping against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_ping.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Network paths (probe_icmp, run_ping, _resolve_host, _try_create_raw_socket)
are intentionally not covered here: they require sockets and/or raw privileges.
The oracle covers only the pure packet construction/parsing/checksum layer.

Functions verified:
- _checksum
- _build_icmp_echo_request
- _parse_icmp_reply
- _build_icmpv6_echo_request
- _parse_icmpv6_reply
"""

from __future__ import annotations

from oracle_verify_ping import (
    verify_build_icmp_echo_request,
    verify_build_icmpv6_echo_request,
    verify_checksum,
    verify_parse_icmp_reply,
    verify_parse_icmpv6_reply,
)

import pytest


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[str, str, str]]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func_name}({inp}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_checksum_matches_oracle() -> None:
    """_checksum output matches the fully-folded RFC 1071 oracle."""
    _fail_on_mismatches("_checksum", verify_checksum())


def test_build_icmp_echo_request_matches_oracle() -> None:
    """_build_icmp_echo_request output matches the oracle, checksum included."""
    _fail_on_mismatches("_build_icmp_echo_request", verify_build_icmp_echo_request())


def test_parse_icmp_reply_matches_oracle() -> None:
    """_parse_icmp_reply fields/error classification match the oracle."""
    _fail_on_mismatches("_parse_icmp_reply", verify_parse_icmp_reply())


def test_build_icmpv6_echo_request_matches_oracle() -> None:
    """_build_icmpv6_echo_request output matches the oracle, checksum included."""
    _fail_on_mismatches("_build_icmpv6_echo_request", verify_build_icmpv6_echo_request())


def test_parse_icmpv6_reply_matches_oracle() -> None:
    """_parse_icmpv6_reply fields/error classification match the oracle."""
    _fail_on_mismatches("_parse_icmpv6_reply", verify_parse_icmpv6_reply())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])