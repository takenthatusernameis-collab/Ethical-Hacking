"""Focused branch-coverage tests for ethscan.fuzz edge cases."""

import pytest

from ethscan.fuzz import _normalize_base_url, run_fuzz
from ethscan.target import TargetSpecError


def test_normalize_base_url_rejects_empty_host() -> None:
    with pytest.raises(TargetSpecError, match="Could not parse host"):
        _normalize_base_url("https:///path")


def test_run_fuzz_none_target_is_target_spec_error() -> None:
    """run_fuzz(None) reports via TargetSpecError, never a raw traceback."""
    with pytest.raises(TargetSpecError):
        run_fuzz(None)  # type: ignore[arg-type]
