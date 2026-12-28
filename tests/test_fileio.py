"""Unit tests for the shared input-file readers and writers."""

import errno
import json
import os
import stat

import pytest
from typing import Any

from ethscan.fileio import (
    _sanitize_nonfinite,
    is_utf8,
    load_json,
    read_lines,
    read_text,
    write_json,
    write_text,
)


def test_read_text_reads_the_whole_file(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_text("hello\nworld\n")
    assert read_text(str(path)) == "hello\nworld\n"


def test_read_text_replaces_the_bytes_that_are_not_utf8(tmp_path: Any) -> None:
    """A file with a stray byte is read, not refused."""
    path = tmp_path / "file.txt"
    path.write_bytes(b"caf\xe9\n")
    assert read_text(str(path)) == "caf\ufffd\n"


def test_read_text_preserves_a_leading_utf8_bom(tmp_path: Any) -> None:
    """read_text keeps the BOM; ingestion paths treat it as a signature."""
    path = tmp_path / "file.txt"
    path.write_bytes(b"\xef\xbb\xbf" + "hello\n".encode("utf-8"))
    assert read_text(str(path)) == "\ufeffhello\n"


def test_read_lines_strips_the_lines_and_drops_the_empty_ones(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_text("  first  \n\nsecond\n")
    assert read_lines(str(path)) == ["first", "second"]


def test_read_lines_skips_the_comments(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_text("# comment\nfirst\n  # indented comment\nsecond\n")
    assert read_lines(str(path)) == ["first", "second"]


def test_read_lines_keeps_the_comments_when_asked(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_text("# comment\nfirst\n")
    assert read_lines(str(path), skip_comments=False) == ["# comment", "first"]


def test_read_lines_replaces_the_bytes_that_are_not_utf8(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_bytes(b"caf\xe9\nsecond\n")
    assert read_lines(str(path)) == ["caf\ufffd", "second"]


def test_read_lines_splits_on_every_line_ending(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_bytes(b"first\r\nsecond\rthird\n")
    assert read_lines(str(path)) == ["first", "second", "third"]


def test_read_lines_strips_a_leading_utf8_bom(tmp_path: Any) -> None:
    path = tmp_path / "words.txt"
    path.write_bytes(b"\xef\xbb\xbf" + "admin\nsecret\n".encode("utf-8"))
    assert read_lines(str(path)) == ["admin", "secret"]


def test_read_lines_keeps_a_bom_that_is_not_at_the_start(tmp_path: Any) -> None:
    path = tmp_path / "words.txt"
    path.write_bytes("admin\n\ufeffsecret\n".encode("utf-8"))
    assert read_lines(str(path)) == ["admin", "\ufeffsecret"]


def test_load_json_reads_an_object(tmp_path: Any) -> None:
    path = tmp_path / "file.json"
    path.write_text('{"port": 80}')
    assert load_json(str(path)) == {"port": 80}


def test_load_json_raises_on_a_file_that_is_not_json(tmp_path: Any) -> None:
    path = tmp_path / "file.json"
    path.write_text("not json at all")
    with pytest.raises(ValueError):
        load_json(str(path))


def test_load_json_raises_on_a_file_that_nests_too_deeply(tmp_path: Any) -> None:
    """A file whose JSON nests deeper than the parser can read is unusable.

    The JSON parser raises a ``RecursionError`` for such a file, which is
    neither a ``json.JSONDecodeError`` nor an ``OSError``: it is reported as
    an unusable value, like a file that holds broken JSON.
    """
    path = tmp_path / "file.json"
    path.write_text("[" * 20000 + "]" * 20000)
    with pytest.raises(ValueError):
        load_json(str(path))


def test_is_utf8_accepts_a_text_file(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_text("café\n")
    assert is_utf8(str(path)) is True


def test_is_utf8_refuses_a_file_with_a_stray_byte(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    path.write_bytes(b"caf\xe9\n")
    assert is_utf8(str(path)) is False


def test_is_utf8_refuses_a_file_that_cannot_be_read(tmp_path: Any) -> None:
    assert is_utf8(str(tmp_path / "missing.txt")) is False


def test_is_utf8_accepts_a_character_that_straddles_two_blocks(tmp_path: Any) -> None:
    """A multi-byte character that sits on a block boundary stays valid."""
    path = tmp_path / "file.txt"
    path.write_bytes(b"a" * 65535 + "é".encode())
    assert is_utf8(str(path)) is True


def test_write_text_writes_the_content(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    write_text(path, "hello\nworld\n")
    assert path.read_text() == "hello\nworld\n"


def test_write_text_creates_missing_parent_dirs(tmp_path: Any) -> None:
    """write_text creates the parent directories when they do not exist."""
    path = tmp_path / "deep" / "nested" / "file.txt"
    write_text(path, "hello\n")
    assert path.read_text() == "hello\n"
    assert path.parent.is_dir()


def test_write_text_refuses_a_directory(tmp_path: Any) -> None:
    """Writing to an existing directory is refused, not turned into a file."""
    path = tmp_path / "adir"
    path.mkdir()
    with pytest.raises(OSError):
        write_text(path, "hello\n")


def test_write_text_uses_the_given_encoding(tmp_path: Any) -> None:
    path = tmp_path / "file.txt"
    write_text(path, "café", encoding="utf-16")
    assert path.read_bytes().decode("utf-16") == "café"


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
@pytest.mark.parametrize("mode", [0o600, 0o640, 0o664, 0o444])
def test_write_text_preserves_existing_mode(tmp_path: Any, mode: int) -> None:
    """Rewriting an existing file keeps its permission bits."""
    path = tmp_path / "file.txt"
    path.write_text("original\n")
    path.chmod(mode)
    write_text(path, "updated\n")
    assert path.read_text() == "updated\n"
    assert stat.S_IMODE(path.stat().st_mode) == mode


def test_write_json_writes_the_data(tmp_path: Any) -> None:
    path = tmp_path / "file.json"
    write_json(path, {"port": 80, "host": "127.0.0.1"})
    assert load_json(path) == {"port": 80, "host": "127.0.0.1"}


def test_write_json_creates_missing_parent_dirs(tmp_path: Any) -> None:
    """write_json creates the parent directories when they do not exist."""
    path = tmp_path / "deep" / "nested" / "file.json"
    write_json(path, {"a": 1})
    assert load_json(path) == {"a": 1}
    assert path.parent.is_dir()


def test_write_json_ends_with_a_newline(tmp_path: Any) -> None:
    path = tmp_path / "file.json"
    write_json(path, {"a": 1})
    assert path.read_bytes().endswith(b"\n")


def test_write_json_writes_a_path_object(tmp_path: Any) -> None:
    path = tmp_path / "file.json"
    write_json(tmp_path / "file.json", {"a": 1})
    assert load_json(path) == {"a": 1}


def test_write_text_raises_oserror_for_unwritable_parent(tmp_path: Any) -> None:
    """An unwritable parent directory surfaces as OSError."""
    parent = tmp_path / "readonly"
    parent.mkdir()
    parent.chmod(0o555)
    try:
        with pytest.raises(OSError):
            write_text(parent / "file.txt", "hello\n")
    finally:
        parent.chmod(0o755)


def test_write_text_raises_oserror_when_target_is_directory(tmp_path: Any) -> None:
    path = tmp_path / "adir"
    path.mkdir()
    with pytest.raises(OSError):
        write_text(path, "hello\n")


@pytest.mark.parametrize("writer", [write_text, write_json])
def test_write_directory_error_names_the_destination(tmp_path: Any, writer: Any) -> None:
    """A directory destination raises EISDIR naming it, not a temp file.

    Regression: ``_atomic_write`` created its temporary file in the parent
    and only failed at ``os.replace``, so the error named the temp file (and
    in a non-writable parent surfaced as EACCES instead of EISDIR). The
    shared writer must reject the directory up front, leaving no temp file
    behind.
    """
    path = tmp_path / "adir"
    path.mkdir()
    before = set(os.listdir(tmp_path))
    with pytest.raises(IsADirectoryError) as excinfo:
        if writer is write_json:
            writer(path, {"a": 1})
        else:
            writer(path, "hello\n")
    assert excinfo.value.errno == errno.EISDIR
    assert excinfo.value.filename == str(path)
    assert set(os.listdir(tmp_path)) == before


@pytest.mark.skipif(os.name != "posix", reason="symlinks require POSIX")
@pytest.mark.parametrize("writer", [write_text, write_json])
def test_write_through_symlink_updates_target_and_preserves_link(
    tmp_path: Any, writer: Any,
) -> None:
    """A symlinked destination is written through, not replaced by a file.

    Regression: ``_atomic_write`` renamed its temp over the link itself, so a
    write through a symlink detached it and left the original target
    unchanged. The target must be updated atomically and the link preserved.
    """
    target = tmp_path / "target.txt"
    target.write_text("original\n")
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    before = set(os.listdir(tmp_path))

    if writer is write_json:
        writer(link, {"updated": True})
        assert json.loads(target.read_text()) == {"updated": True}
    else:
        writer(link, "updated\n")
        assert target.read_text() == "updated\n"

    assert link.is_symlink()
    assert link.resolve() == target
    assert set(os.listdir(tmp_path)) == before


@pytest.mark.skipif(os.name != "posix", reason="symlinks require POSIX")
@pytest.mark.parametrize("writer", [write_text, write_json])
def test_write_through_symlinked_directory_names_the_link(tmp_path: Any, writer: Any) -> None:
    """A symlink to a directory is refused naming the link, not the target."""
    target = tmp_path / "adir"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    before = set(os.listdir(tmp_path))

    with pytest.raises(IsADirectoryError) as excinfo:
        if writer is write_json:
            writer(link, {"a": 1})
        else:
            writer(link, "hello\n")

    assert excinfo.value.errno == errno.EISDIR
    assert excinfo.value.filename == str(link)
    assert set(os.listdir(tmp_path)) == before


@pytest.mark.skipif(os.name != "posix", reason="symlinks require POSIX")
def test_write_through_dangling_symlink_creates_target(tmp_path: Any) -> None:
    """A dangling symlink is followed, creating its target and keeping the link."""
    target = tmp_path / "target.txt"
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    assert not target.exists()

    write_text(link, "created\n")

    assert target.read_text() == "created\n"
    assert link.is_symlink()
    assert link.read_text() == "created\n"


def test_write_text_raises_oserror_when_parent_is_a_file(tmp_path: Any) -> None:
    """A parent path that is a file surfaces as OSError."""
    bogus_parent = tmp_path / "notadir"
    bogus_parent.write_text("i am a file")
    with pytest.raises(OSError):
        write_text(bogus_parent / "file.txt", "hello\n")


def test_write_json_raises_oserror_for_unwritable_parent(tmp_path: Any) -> None:
    parent = tmp_path / "readonly"
    parent.mkdir()
    parent.chmod(0o555)
    try:
        with pytest.raises(OSError):
            write_json(parent / "file.json", {"a": 1})
    finally:
        parent.chmod(0o755)


def test_write_json_raises_oserror_when_target_is_directory(tmp_path: Any) -> None:
    path = tmp_path / "adir"
    path.mkdir()
    with pytest.raises(OSError):
        write_json(path, {"a": 1})


def test_write_json_raises_oserror_when_parent_is_a_file(tmp_path: Any) -> None:
    bogus_parent = tmp_path / "notadir"
    bogus_parent.write_text("i am a file")
    with pytest.raises(OSError):
        write_json(bogus_parent / "file.json", {"a": 1})


def test_write_text_atomicity_on_failure(tmp_path: Any, monkeypatch: Any) -> None:
    """A failed mid-write leaves the destination intact and removes the temp file."""
    path = tmp_path / "file.txt"
    path.write_text("original\n")
    path.chmod(0o640)

    import ethscan.fileio as fileio

    def boom(handle: Any) -> None:
        handle.write("partial")
        raise RuntimeError("boom")

    # Patch the inner write via _atomic_write by calling it directly with a
    # failing writer, mirroring write_text's usage.
    with pytest.raises(RuntimeError):
        fileio._atomic_write(path, boom)

    assert path.read_text() == "original\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    # No leftover temp files in the directory.
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith("file.txt.")]
    assert leftovers == []


def test_write_json_atomicity_on_failure(tmp_path: Any) -> None:
    path = tmp_path / "file.json"
    path.write_text('{"old": true}\n')
    path.chmod(0o600)

    import ethscan.fileio as fileio

    def boom(handle: Any) -> None:
        handle.write("partial")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        fileio._atomic_write(path, boom)

    assert path.read_text() == '{"old": true}\n'
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith("file.json.")]
    assert leftovers == []


def test_atomic_write_chmod_failure_leaves_destination_intact(tmp_path: Any, monkeypatch: Any) -> None:
    """A failure applying the destination mode leaves the old file intact."""
    path = tmp_path / "file.txt"
    path.write_text("original\n")
    path.chmod(0o640)

    import ethscan.fileio as fileio

    def chmod_raises(*args: object, **kwargs: object) -> None:
        raise OSError("chmod failed")

    monkeypatch.setattr(fileio.os, "chmod", chmod_raises)

    with pytest.raises(OSError, match="chmod failed"):
        fileio.write_text(path, "updated\n")

    assert path.read_text() == "original\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith("file.txt.")]
    assert leftovers == []


def test_load_json_tracks_the_shallowest_opening_bracket(tmp_path: Any) -> None:
    """A bracket that opens at or below the deepest level is still counted.

    The depth guard walks every character and only bumps ``max_depth`` when a
    bracket opens deeper than any seen so far; a bracket that opens at the
    current depth must not be skipped.
    """
    path = tmp_path / "file.json"
    path.write_text('[[1], [2]]')
    assert load_json(str(path)) == [[1], [2]]


def test_load_json_accepts_a_bracket_heavy_string(tmp_path: Any) -> None:
    """A string that contains many brackets is not "too deep" nesting.

    The depth guard must ignore brackets inside JSON string literals: a valid
    file whose string value is a long run of ``[``/``{`` (a regex, a banner, a
    data blob) is shallow and must load, not be rejected as nesting too deeply.
    """
    path = tmp_path / "file.json"
    payload = {"pattern": "[" * 1500 + "{" * 1500}
    path.write_text(json.dumps(payload))
    assert load_json(str(path)) == payload


def test_load_json_accepts_a_leading_utf8_bom(tmp_path: Any) -> None:
    """A BOM-prefixed JSON document is a signature, not content."""
    path = tmp_path / "file.json"
    path.write_bytes(b"\xef\xbb\xbf" + b'{"port": 80, "host": "127.0.0.1"}\n')
    assert load_json(str(path)) == {"port": 80, "host": "127.0.0.1"}


def test_load_json_accepts_escaped_quotes_around_brackets(tmp_path: Any) -> None:
    """Escaped quotes inside a string do not end the string early.

    A bracket-heavy string that also contains escaped quotes (``\\"``) must
    still be treated as a single string, so its brackets do not count toward
    nesting depth.
    """
    path = tmp_path / "file.json"
    payload = {"pattern": '\\"' + "[" * 1500 + '\\"'}
    path.write_text(json.dumps(payload))
    assert load_json(str(path)) == payload


def test_load_json_ignores_a_closing_bracket_that_overflows_depth(tmp_path: Any) -> None:
    """A stray closing bracket at depth zero is ignored by the guard.

    The guard only decrements depth when it is positive, so an unbalanced
    closer does not drive depth negative; the file is then rejected by the
    JSON parser as unusable.
    """
    path = tmp_path / "file.json"
    path.write_text("]")
    with pytest.raises(ValueError):
        load_json(str(path))


def test_load_json_converts_a_parser_recursion_error_to_value_error(tmp_path: Any, monkeypatch: Any) -> None:
    """A RecursionError from the JSON parser is reported as an unusable value,
    like broken JSON, instead of leaking a traceback."""
    import ethscan.fileio as fileio

    path = tmp_path / "file.json"
    path.write_text("{}")

    def raising_loads(text: Any) -> None:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(fileio.json, "loads", raising_loads)

    with pytest.raises(ValueError, match="nests too deeply"):
        load_json(str(path))


def test_sanitize_nonfinite_handles_deep_nesting_without_recursion() -> None:
    """Deeply nested reports render without hitting the interpreter recursion
    limit, and the input is not mutated."""
    node: object = {"value": float("inf")}
    for _ in range(2000):
        node = {"nested": node}

    sanitized = _sanitize_nonfinite(node)

    for _ in range(2000):
        assert isinstance(sanitized, dict)
        sanitized = sanitized["nested"]
    assert sanitized == {"value": "Infinity"}

    original: object = node
    for _ in range(2000):
        assert isinstance(original, dict)
        original = original["nested"]
    assert original == {"value": float("inf")}


def test_sanitize_nonfinite_rejects_cycles() -> None:
    cyclic: dict[str, object] = {}
    cyclic["self"] = cyclic
    with pytest.raises(ValueError, match="cycle"):
        _sanitize_nonfinite(cyclic)


def test_sanitize_nonfinite_converts_tuples_to_lists() -> None:
    assert _sanitize_nonfinite((1, float("nan"), float("-inf"))) == [1, "NaN", "-Infinity"]
    assert _sanitize_nonfinite({"a": (float("inf"),)}) == {"a": ["Infinity"]}


def test_atomic_write_cleanup_swallows_unlink_error(tmp_path: Any, monkeypatch: Any) -> None:
    """A failed write re-raises the original error even when removing the temp
    file itself fails with OSError."""
    path = tmp_path / "file.txt"
    path.write_text("original\n")

    import ethscan.fileio as fileio

    def boom(handle: Any) -> None:
        handle.write("partial")
        raise RuntimeError("boom")

    def unlink_raises(name: Any, *args: Any, **kwargs: Any) -> None:
        raise OSError("unlink failed")

    monkeypatch.setattr(fileio.os, "unlink", unlink_raises)

    with pytest.raises(RuntimeError, match="boom"):
        fileio._atomic_write(path, boom)

    assert path.read_text() == "original\n"


def test_sanitizing_csv_writer_init_and_writerow(tmp_path: Any) -> None:
    # Test SanitizingCSVWriter.__init__ (line 277) and writerow (line 280)
    import io
    from ethscan.fileio import SanitizingCSVWriter

    output = io.StringIO()
    writer = SanitizingCSVWriter(output)
    writer.writerow(["normal", "=formula", 42])
    result = output.getvalue()
    assert "normal" in result
    assert "'=formula" in result  # should be quoted with leading quote
    assert "42" in result


def test_csv_writer_function(tmp_path: Any) -> None:
    # Test csv_writer function (line 289)
    import io
    from ethscan.fileio import csv_writer

    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow(["normal", "=formula"])
    result = output.getvalue()
    assert "normal" in result
    assert "'=formula" in result


def test_sanitize_csv_cell_prefixes_formula_triggers() -> None:
    from ethscan.fileio import sanitize_csv_cell

    assert sanitize_csv_cell("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"
    assert sanitize_csv_cell("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert sanitize_csv_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_csv_cell("+cmd") == "'+cmd"
    assert sanitize_csv_cell("\tfoo") == "'\tfoo"
    assert sanitize_csv_cell("\rfoo") == "'\rfoo"
    assert sanitize_csv_cell("\nfoo") == "'\nfoo"
    assert sanitize_csv_cell("\x00foo") == "'\x00foo"
    assert sanitize_csv_cell("＝cmd") == "'＝cmd"
    assert sanitize_csv_cell("＋cmd") == "'＋cmd"
    assert sanitize_csv_cell("－cmd") == "'－cmd"
    assert sanitize_csv_cell("＠SUM(A1:A2)") == "'＠SUM(A1:A2)"


def test_sanitize_csv_cell_looks_past_leading_spaces() -> None:
    """Spreadsheet importers trim leading spaces before classifying a cell,
    so a trigger hiding behind spaces must still be neutralised."""
    from ethscan.fileio import sanitize_csv_cell

    assert sanitize_csv_cell(" =cmd") == "' =cmd"
    assert sanitize_csv_cell("  =1+1") == "'  =1+1"
    assert sanitize_csv_cell(" \t=cmd") == "' \t=cmd"
    assert sanitize_csv_cell(" -cmd") == "' -cmd"
    assert sanitize_csv_cell(" ＝cmd") == "' ＝cmd"


def test_sanitize_csv_cell_keeps_numeric_and_safe_values() -> None:
    from ethscan.fileio import sanitize_csv_cell

    assert sanitize_csv_cell("-1") == "-1"
    assert sanitize_csv_cell("+2") == "+2"
    assert sanitize_csv_cell(" -1") == " -1"
    assert sanitize_csv_cell("\t-1") == "\t-1"
    assert sanitize_csv_cell(42) == 42
    assert sanitize_csv_cell(None) is None
    assert sanitize_csv_cell("") == ""
    assert sanitize_csv_cell("   ") == "   "
    assert sanitize_csv_cell("  plain text") == "  plain text"
    assert sanitize_csv_cell("plain text") == "plain text"


def test_sanitize_csv_cell_numeric_vs_formula_property() -> None:
    """Property test: for strings starting with formula triggers, sanitize_csv_cell
    must match Python's float() oracle. If float() parses it, it's a pure number
    and passes through; otherwise it gets a leading quote.

    Strings whose first non-space character is not a trigger pass through
    unchanged regardless of float()-parseability (they are not
    formula-injection vectors per the spec); leading spaces are looked past,
    matching spreadsheet importers that trim them before classifying a cell.
    """
    import random
    import string
    from ethscan.fileio import sanitize_csv_cell

    TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n", "\x00", "＝", "＋", "－", "＠")

    def is_float_parseable(s: str) -> bool:
        try:
            float(s)
            return True
        except ValueError:
            return False

    rng = random.Random(20261126)

    # Test 1: Random strings starting with triggers - must match float() oracle
    for _ in range(2000):
        trigger = rng.choice(TRIGGERS)
        # Generate rest of string from various character classes
        rest_len = rng.randint(0, 50)
        chars = string.ascii_letters + string.digits + string.punctuation + " \t\r\n"
        rest = "".join(rng.choice(chars) for _ in range(rest_len))
        s = trigger + rest

        result = sanitize_csv_cell(s)
        float_ok = is_float_parseable(s)

        if float_ok:
            assert result == s, f"float-parseable {s!r} should pass through, got {result!r}"
        else:
            assert result == "'" + s, f"non-float {s!r} should be quoted, got {result!r}"

    # Test 2: Strings whose first non-space character is not a trigger pass
    # through unchanged. A trigger hiding behind leading spaces (the second
    # character onwards is random punctuation, which includes triggers) must
    # still be neutralised, unless the whole string is float-parseable.
    non_triggers = tuple(c for c in (string.ascii_letters + string.digits + " ") if c not in TRIGGERS)
    for _ in range(1000):
        first = rng.choice(non_triggers)
        rest_len = rng.randint(0, 50)
        chars = string.ascii_letters + string.digits + string.punctuation + " \t\r\n"
        rest = "".join(rng.choice(chars) for _ in range(rest_len))
        s = first + rest

        result = sanitize_csv_cell(s)
        stripped = s.lstrip(" ")
        if stripped and stripped[0] in TRIGGERS and not is_float_parseable(s):
            assert result == "'" + s, f"trigger behind spaces {s!r} should be quoted, got {result!r}"
        else:
            assert result == s, f"non-trigger {s!r} should pass through unchanged, got {result!r}"

    # Test 3: Empty string and non-strings pass through unchanged
    assert sanitize_csv_cell("") == ""
    assert sanitize_csv_cell(None) is None
    assert sanitize_csv_cell(42) == 42
    assert sanitize_csv_cell([]) == []
    assert sanitize_csv_cell({}) == {}
