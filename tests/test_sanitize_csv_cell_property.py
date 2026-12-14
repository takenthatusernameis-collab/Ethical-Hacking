"""Property tests locking the CSV formula-injection neutralisation contract."""

from __future__ import annotations

import random


from ethscan.fileio import sanitize_csv_cell

_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n", "\x00", "＝", "＋", "－", "＠")
_PROPERTY_SEED = 20261203


def test_non_string_and_empty_unchanged() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        value: object = rng.choice([None, 0, 1, -1, 1.5, True, False, [], {}, b"abc", ""])
        assert sanitize_csv_cell(value) is value if value is not None else sanitize_csv_cell(value) is None
    assert sanitize_csv_cell("") == ""


def test_trigger_prefix_rule() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(5000):
        trigger = rng.choice(_TRIGGERS)
        tail_len = rng.randint(0, 20)
        tail = "".join(rng.choice("abcXYZ0123 .,!?") for _ in range(tail_len))
        value = trigger + tail
        result = sanitize_csv_cell(value)
        # Purely numeric cells stay untouched.
        try:
            float(value)
            assert result == value
        except ValueError:
            assert result == "'" + value


def test_safe_strings_unchanged() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(5000):
        value = "".join(rng.choice("abcXYZ0123 .,!?") for _ in range(rng.randint(1, 20)))
        if value and value[0] not in _TRIGGERS:
            assert sanitize_csv_cell(value) == value


def test_leading_spaces_do_not_hide_a_trigger() -> None:
    """Spreadsheet importers trim leading spaces before classifying a cell,
    so a trigger after spaces (or a space-tab pair) must be neutralised
    unless the whole cell is a plain number; spaces before plain text and
    all-space cells pass through unchanged."""
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(2000):
        prefix = rng.choice((" ", "  ", " \t"))
        trigger = rng.choice(_TRIGGERS)
        tail = "".join(rng.choice("abcXYZ0123 .,!?") for _ in range(rng.randint(0, 8)))
        value = prefix + trigger + tail
        try:
            float(value)
            assert sanitize_csv_cell(value) == value
        except ValueError:
            assert sanitize_csv_cell(value) == "'" + value
    assert sanitize_csv_cell(" -1") == " -1"
    assert sanitize_csv_cell("   ") == "   "
    assert sanitize_csv_cell("  plain") == "  plain"
