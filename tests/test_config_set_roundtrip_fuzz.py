"""Deterministic property tests for ``config --set`` file preservation.

The generator builds valid YAML configs with comments, quoted/flow/block
managed sections, unknown top-level keys, optional BOM/CRLF, and missing
sections. Each case applies one ``--set`` and asserts either a safe rewrite
(data intact, comments intact, newline style intact, idempotent) or a refusal
that leaves the file byte-for-byte intact with a backup.
"""

from __future__ import annotations

import copy
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

import pytest
import yaml
from click.testing import CliRunner, Result

from ethscan import cli


DEFAULT_KEYS = ("timeout", "workers", "retries", "verbose", "cache_size", "user_agent")
COMMAND_OPTIONS = {
    "scan": ("ports", "fast", "verbose"),
    "fuzz": ("depth", "threads"),
    "brute": ("threads", "timeout"),
}
STRINGS = (
    "",
    "timeout",
    "common",
    "scan",
    "quick",
    "a b",
    'quote"inside',
    "back\\slash",
    "hash#notcomment",
    "colon: inside",
    "  spaced  ",
    "ünïcode ✓",
    "yes",
    "on",
    "no",
    "null",
    "123",
)


class Case(TypedDict):
    original_bytes: bytes
    target: str
    new_value: object
    expected: dict[str, object]
    success: bool
    markers: list[str]
    crlf: bool
    bom: bool


def _scalar(rng: random.Random) -> object:
    return rng.choice(
        (
            rng.randint(-100, 100),
            rng.choice((0, 1, -1, 65535)),
            round(rng.uniform(-10.0, 10.0), 3),
            rng.choice((True, False)),
            rng.choice((None, *STRINGS)),
        )
    )


def _value(rng: random.Random) -> object:
    if rng.random() < 0.25:
        return [_scalar(rng) for _ in range(rng.randint(1, 3))]
    return _scalar(rng)


def _section(rng: random.Random, keys: Sequence[str]) -> dict[str, object]:
    data = {}
    chosen = rng.sample(keys, rng.randint(1, min(3, len(keys))))
    for key in chosen:
        data[key] = _value(rng)
    if not any(not isinstance(item, list) for item in data.values()):
        data[chosen[0]] = _scalar(rng)
    return data


def _commands(rng: random.Random) -> dict[str, object]:
    result: dict[str, object] = {}
    for name in rng.sample(list(COMMAND_OPTIONS), rng.randint(1, 2)):
        options = COMMAND_OPTIONS[name]
        result[name] = {
            option: _scalar(rng)
            for option in rng.sample(options, rng.randint(1, min(2, len(options))))
        }
    return result


def _unknown(rng: random.Random) -> dict[str, object]:
    data: dict[str, object] = {
        "custom_key": _scalar(rng),
        "nested_section": {
            "a": _scalar(rng),
            "b": [_scalar(rng), _scalar(rng)],
        },
    }
    if rng.random() < 0.5:
        data["a:b"] = _scalar(rng)
    return data


def _leaves(data: dict[str, object], prefix: str = "") -> list[tuple[str, object]]:
    found = []
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            found.extend(_leaves(value, path + "."))
        elif value is None or isinstance(value, (str, int, float, bool)):
            found.append((path, value))
    return found


def _dump(data: dict[str, object], flow: bool) -> str:
    return yaml.dump(
        data,
        default_flow_style=flow,
        sort_keys=False,
        allow_unicode=True,
        width=100000,
    )


def _section_text(key: str, data: dict[str, object], *, flow: bool, quoted: bool, comment: str | None, newline: str) -> str:
    key_text = f'"{key}"' if quoted else key
    if not data:
        return f"{key_text}: {{}}\n"
    if flow:
        return f"{key_text}: {_dump(data, True).strip()}\n"
    lines = [f"{key_text}:\n"]
    if comment:
        lines.append(f"  # {comment}\n")
    lines.extend("  " + line + "\n" for line in _dump(data, False).splitlines())
    return "".join(lines)


def _apply_path(data: dict[str, object], path: str, value: object) -> None:
    parts = path.split(".")
    target = data
    for part in parts[:-1]:
        child = target.get(part)
        if not isinstance(child, dict):
            child = {}
            target[part] = child
        target = child
    target[parts[-1]] = value


def _make_case(seed: int) -> Case:
    rng = random.Random(seed)
    crlf = rng.random() < 0.5
    bom = rng.random() < 0.2
    quoted = rng.random() < 0.3
    newline = "\r\n" if crlf else "\n"

    defaults = None if rng.random() < 0.12 else _section(rng, DEFAULT_KEYS)
    commands = None if rng.random() < 0.12 else _commands(rng)
    if defaults is None and commands is None:
        commands = _commands(rng)

    section_markers: dict[str, str | None] = {"defaults": None, "commands": None}
    for section in section_markers:
        exists = (section == "defaults" and defaults is not None) or (
            section == "commands" and commands is not None
        )
        if exists and rng.random() < 0.45:
            section_markers[section] = f"fuzz comment for {section} {seed}"
    markers = [m for m in section_markers.values() if m]
    head_marker = f"fuzz head {seed}" if rng.random() < 0.5 else None
    between_marker = f"fuzz between {seed}" if rng.random() < 0.5 else None
    trailing_marker = f"fuzz trailing {seed}" if rng.random() < 0.5 else None
    unknown_marker = f"fuzz unknown {seed}" if rng.random() < 0.5 else None
    markers.extend(m for m in (head_marker, between_marker, trailing_marker, unknown_marker) if m)

    defaults_flow = rng.random() < 0.5 and section_markers["defaults"] is None
    commands_flow = rng.random() < 0.5 and section_markers["commands"] is None

    parts = []
    if head_marker:
        parts.append(f"# {head_marker}\n")
    if defaults is not None:
        parts.append(
            _section_text(
                "defaults",
                defaults,
                flow=defaults_flow,
                quoted=quoted,
                comment=section_markers["defaults"],
                newline=newline,
            )
        )
    if commands is not None:
        parts.append(
            _section_text(
                "commands",
                commands,
                flow=commands_flow,
                quoted=quoted,
                comment=section_markers["commands"],
                newline=newline,
            )
        )
    if between_marker:
        parts.append(f"# {between_marker}\n")
    unknown = _unknown(rng)
    parts.append("unknown:\n")
    parts.extend("  " + line + "\n" for line in _dump(unknown, False).splitlines())
    if unknown_marker:
        parts.append(f"# {unknown_marker}\n")
    if trailing_marker:
        parts.append(f"# {trailing_marker}\n")
    text = "".join(parts)
    if bom:
        text = "\ufeff" + text
    if crlf:
        text = text.replace("\n", "\r\n")
    original_bytes = text.encode("utf-8")

    base: dict[str, object] = {}
    if defaults is not None:
        base["defaults"] = copy.deepcopy(defaults)
    if commands is not None:
        base["commands"] = copy.deepcopy(commands)
    base["unknown"] = copy.deepcopy(unknown)

    candidates: list[tuple[str, str, object]] = []
    if defaults is not None:
        candidates.extend(("defaults", path, value) for path, value in _leaves(defaults))
    if commands is not None:
        candidates.extend(("commands", path, value) for path, value in _leaves(commands))
    assert candidates

    use_new_key = rng.random() < 0.3
    if use_new_key:
        section = rng.choice(("defaults", "commands"))
        target = f"{section}.__fuzz_new"
        old_value = None
        exists = False
    else:
        section, path, old_value = rng.choice(candidates)
        target = f"{section}.{path}"
        exists = True

    if rng.random() < 0.45:
        new_value = rng.choice(
            (
                [_scalar(rng) for _ in range(rng.randint(0, 3))],
                {"__fuzz_nested": _scalar(rng), "other": [_scalar(rng)]},
                _scalar(rng),
            )
        )
    else:
        new_value = _scalar(rng)

    if not exists:
        structural = True
    else:
        old_scalar = old_value is None or isinstance(old_value, (str, int, float, bool))
        new_scalar = new_value is None or isinstance(new_value, (str, int, float, bool))
        structural = not (old_scalar and new_scalar)

    success = not (bool(section_markers.get(section)) and structural)

    expected = copy.deepcopy(base)
    _apply_path(expected, target, new_value)

    return {
        "original_bytes": original_bytes,
        "target": target,
        "new_value": new_value,
        "expected": expected,
        "success": success,
        "markers": markers,
        "crlf": crlf,
        "bom": bom,
    }


def _run_set(path: Path, target: str, value: object) -> Result:
    return CliRunner().invoke(
        cli.cli,
        ["config", "--config", str(path), "--set", f"{target}={json.dumps(value)}"],
    )


def _assert_intact(path: Path, original_bytes: bytes) -> None:
    assert path.read_bytes() == original_bytes
    backups = list(path.parent.glob(path.name + ".ethscan.bak*"))
    assert backups, "expected a backup for a refused rewrite"
    assert backups[0].read_bytes() == original_bytes


@pytest.mark.parametrize("seed", range(1000))
def test_config_set_roundtrip_preserves_file(seed: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")

    case = _make_case(seed)
    path = tmp_path / "ethscan.yaml"
    path.write_bytes(case["original_bytes"])

    result = _run_set(path, case["target"], case["new_value"])

    if not case["success"]:
        assert result.exit_code == 2, result.output
        assert "cannot modify" in result.output
        assert "comments that cannot be preserved" in result.output
        assert "left intact" in result.output
        _assert_intact(path, case["original_bytes"])
        return

    assert result.exit_code == 0, result.output
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    if case["bom"]:
        assert raw.startswith(b"\xef\xbb\xbf")
    if case["crlf"]:
        assert b"\r" not in raw.replace(b"\r\n", b"")
        assert b"\n" not in raw.replace(b"\r\n", b"")
    else:
        assert b"\r" not in raw

    parsed = yaml.safe_load(text)
    assert parsed == case["expected"]
    for marker in case["markers"]:
        assert marker in text

    again = _run_set(path, case["target"], case["new_value"])
    assert again.exit_code == 0, again.output
    assert path.read_bytes() == raw


def test_config_set_preserves_crlf_on_structural_rewrite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")

    path = tmp_path / "ethscan.yaml"
    original = (
        "defaults:\r\n"
        "  timeout: 5.0\r\n"
        "  workers: 10\r\n"
        "commands:\r\n"
        "  scan:\r\n"
        "    ports: common\r\n"
    )
    path.write_bytes(original.encode())

    result = _run_set(path, "defaults.newkey", 1)
    assert result.exit_code == 0, result.output
    raw = path.read_bytes()
    assert b"\r" not in raw.replace(b"\r\n", b"")
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert yaml.safe_load(raw.decode())["defaults"]["newkey"] == 1


def test_config_set_preserves_crlf_when_appending_missing_section(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")

    path = tmp_path / "ethscan.yaml"
    original = "defaults:\r\n  timeout: 5.0\r\n"
    path.write_bytes(original.encode())

    result = _run_set(path, "commands.scan.ports", "common")
    assert result.exit_code == 0, result.output
    raw = path.read_bytes()
    assert b"\r" not in raw.replace(b"\r\n", b"")
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert yaml.safe_load(raw.decode())["commands"]["scan"]["ports"] == "common"

@pytest.mark.parametrize("seed", range(40))
def test_config_set_duplicate_key_refusal_tracks_formatting(seed: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Duplicates in the edited section refuse; duplicates elsewhere survive."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")

    rng = random.Random(seed)
    crlf = rng.random() < 0.5
    bom = rng.random() < 0.2
    nl = "\r\n" if crlf else "\n"
    dup_section = rng.choice(("defaults", "commands"))
    other_section = "commands" if dup_section == "defaults" else "defaults"

    lines = []
    if rng.random() < 0.5:
        lines.append(f"# header {seed}" + nl)
    lines.append("defaults:" + nl)
    lines.append("  timeout: 5" + nl)
    if dup_section == "defaults":
        lines.append("  workers: 2" + nl)
        lines.append("  workers: 7" + nl)
    lines.append("commands:" + nl)
    lines.append("  scan:" + nl)
    lines.append("    ports: common" + nl)
    if dup_section == "commands":
        lines.append("  workers: 2" + nl)
        lines.append("  workers: 7" + nl)
    text = "".join(lines)
    if bom:
        text = "\ufeff" + text
    if crlf:
        text = text.replace("\n", "\r\n")
    original = text.encode("utf-8")
    path = tmp_path / "ethscan.yaml"
    path.write_bytes(original)

    refusal = _run_set(path, f"{dup_section}.newkey", 9)
    assert refusal.exit_code == 2, refusal.output
    assert "duplicate key" in refusal.output
    assert path.read_bytes() == original
    backups = list(path.parent.glob(path.name + ".ethscan.bak*"))
    assert backups, "expected a backup for a refused rewrite"
    assert backups[0].read_bytes() == original

    edit_key, edit_value = (
        (f"{other_section}.timeout", 6)
        if other_section == "defaults"
        else ("commands.scan.ports", "http")
    )
    success = _run_set(path, edit_key, edit_value)
    assert success.exit_code == 0, success.output
    raw = path.read_bytes()
    assert b"workers: 2" in raw
    assert b"workers: 7" in raw
    parsed = yaml.safe_load(raw.decode("utf-8-sig"))
    assert parsed[dup_section]["workers"] == 7
    if dup_section == "defaults":
        assert parsed["defaults"]["timeout"] == 5
        assert parsed["commands"]["scan"]["ports"] == "http"
    else:
        assert parsed["commands"]["workers"] == 7
        assert parsed["defaults"]["timeout"] == 6
