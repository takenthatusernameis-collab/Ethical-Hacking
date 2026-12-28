"""Property tests locking ``report._parse_ports`` and ``report._load_passwords``.

``_parse_ports(ports)`` is a thin wrapper around ``scanner.resolve_port_list``
that parses a port specification string into a list of integers. ``_load_passwords``
reads a wordlist file into a list of strings. Both are pure helpers with
documented contracts that are only exercised indirectly through ``run_report``.
"""

from __future__ import annotations

import pytest
from pathlib import Path

from ethscan.report import _parse_ports, _load_passwords
from ethscan.scanner import PortSpecError


# ---------------------------------------------------------------------------
# _parse_ports
# ---------------------------------------------------------------------------

_PARSE_PORTS_VECTORS: tuple[tuple[str, list[int]], ...] = (
    ("22", [22]),
    ("22,80", [22, 80]),
    ("22-25", [22, 23, 24, 25]),
    ("22,80-82,443", [22, 80, 81, 82, 443]),
    ("  22 , 80 ", [22, 80]),
    ("1-65535", list(range(1, 65536))),
    ("common", [20, 21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
                993, 995, 1723, 3306, 3389, 5432, 5900, 8080, 8443, 8888]),
)


@pytest.mark.parametrize("ports_str,expected", _PARSE_PORTS_VECTORS)
def test_parse_ports_spec_vectors(ports_str: str, expected: list[int]) -> None:
    assert _parse_ports(ports_str) == expected


def test_parse_ports_returns_list_of_int() -> None:
    result = _parse_ports("22,80")
    assert isinstance(result, list)
    assert all(isinstance(p, int) for p in result)


def test_parse_ports_deterministic() -> None:
    for ports_str, _ in _PARSE_PORTS_VECTORS:
        assert _parse_ports(ports_str) == _parse_ports(ports_str)


def test_parse_ports_raises_on_empty_input() -> None:
    with pytest.raises(PortSpecError):
        _parse_ports("")


def test_parse_ports_raises_on_invalid_token() -> None:
    with pytest.raises(PortSpecError):
        _parse_ports("abc")


def test_parse_ports_raises_on_out_of_range() -> None:
    with pytest.raises(PortSpecError):
        _parse_ports("65536")


def test_parse_ports_raises_on_inverted_range() -> None:
    with pytest.raises(PortSpecError):
        _parse_ports("22-20")


def test_parse_ports_raises_on_empty_token() -> None:
    with pytest.raises(PortSpecError):
        _parse_ports("22,")


# ---------------------------------------------------------------------------
# _load_passwords
# ---------------------------------------------------------------------------

def test_load_passwords_empty_file(tmp_path: Path) -> None:
    f = tmp_path / "empty.txt"
    f.write_text("")
    assert _load_passwords(str(f)) == []


def test_load_passwords_single_line(tmp_path: Path) -> None:
    f = tmp_path / "single.txt"
    f.write_text("password123")
    assert _load_passwords(str(f)) == ["password123"]


def test_load_passwords_multiple_lines(tmp_path: Path) -> None:
    f = tmp_path / "multi.txt"
    f.write_text("password1\npassword2\npassword3")
    assert _load_passwords(str(f)) == ["password1", "password2", "password3"]


def test_load_passwords_strips_whitespace(tmp_path: Path) -> None:
    f = tmp_path / "ws.txt"
    f.write_text("  password  \n\tanother\t")
    # read_lines strips whitespace by default
    assert _load_passwords(str(f)) == ["password", "another"]


def test_load_passwords_none_returns_empty() -> None:
    assert _load_passwords(None) == []


def test_load_passwords_empty_string_returns_empty() -> None:
    assert _load_passwords("") == []


def test_load_passwords_nonexistent_file() -> None:
    # Should raise OSError since file doesn't exist
    with pytest.raises(OSError):
        _load_passwords("/nonexistent/path/that/does/not/exist.txt")


def test_load_passwords_deterministic(tmp_path: Path) -> None:
    f = tmp_path / "det.txt"
    f.write_text("a\nb\nc")
    assert _load_passwords(str(f)) == _load_passwords(str(f))