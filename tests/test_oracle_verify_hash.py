"""Oracle verification tests for ethscan.hash pure helpers.

These tests verify the pure helper functions in ethscan.hash against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_hash.py; this file exposes them as regression tests.

Functions verified:
- _md4_digest (against RFC 1320 known-answer vectors + hashlib.md4 when present)
- _compute_ntlm (against well-known NTLM vectors)
- _infer_algorithm (against a from-scratch reimplementation)
- _compute_hash (against direct hashlib digests, incl. alias spellings)
- _compute_password_hash (against direct hashlib/hmac salt/pepper/PBKDF2)
"""

from __future__ import annotations

from oracle_verify_hash import (
    verify_compute_hash,
    verify_compute_password_hash,
    verify_infer_algorithm,
    verify_md4_digest,
    verify_ntlm,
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


def test_md4_digest_matches_rfc1320_vectors() -> None:
    """_md4_digest matches the published RFC 1320 known-answer vectors."""
    _fail_on_mismatches("_md4_digest", verify_md4_digest())


def test_ntlm_matches_known_vectors() -> None:
    """_compute_ntlm matches the well-known NTLM (MD4/UTF-16LE) vectors."""
    _fail_on_mismatches("_compute_ntlm", verify_ntlm())


def test_infer_algorithm_matches_oracle() -> None:
    """_infer_algorithm matches the from-scratch oracle for all hostile inputs."""
    _fail_on_mismatches("_infer_algorithm", verify_infer_algorithm())


def test_compute_hash_matches_hashlib() -> None:
    """_compute_hash matches direct hashlib digests (incl. alias spellings)."""
    _fail_on_mismatches("_compute_hash", verify_compute_hash())


def test_compute_password_hash_matches_oracle() -> None:
    """_compute_password_hash matches direct hashlib/hmac salt/pepper/PBKDF2."""
    _fail_on_mismatches("_compute_password_hash", verify_compute_password_hash())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])