"""Test that imports the oracle_verify_subtake module and asserts main() == 0."""

import sys
sys.path.insert(0, ".")

from oracle_verify_subtake import main


def test_oracle_verify_subtake() -> None:
    """Run the oracle verification and assert it passes."""
    assert main() == 0