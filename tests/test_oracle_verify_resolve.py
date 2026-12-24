"""Oracle verification tests for ethscan.resolve pure helpers.

These tests verify the pure report formatters in ethscan.resolve against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_resolve.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- format_resolve_report_json
- format_resolve_report_markdown
- format_resolve_report_csv
"""

from __future__ import annotations

from oracle_verify_resolve import verify_formatters

import pytest

_MISMATCH = tuple[str, str, str, str]


def _fail_on_mismatches(mismatches: list[_MISMATCH]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}"
            for func, inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"format_resolve_report_{{json,markdown,csv}} has {len(mismatches)} mismatches:\n{details}")


def test_format_resolve_report_matches_oracle() -> None:
    """format_resolve_report_{json,markdown,csv} output matches the oracle for all hostile inputs."""
    _fail_on_mismatches(verify_formatters())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
