"""Property tests locking ``completion._expand_path``.

``_expand_path(path)`` is a pure helper backing ``run_completion`` /
the install path resolution: it expands a leading ``~`` via
``os.path.expanduser`` and wraps the result in a ``Path``. The existing
``test_completion*`` tests only exercise a few fixed paths, so a regression
in tilde handling (non-string coercion, non-Path return type, or
non-expansion) would still pass them.

These tests use an *independent* oracle that never calls ``_expand_path``:
it re-implements the documented contract from scratch using
``os.path.expanduser`` + ``Path``.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

from ethscan.completion import _expand_path

_PROPERTY_SEED = 20261203


def _oracle_expand_path(path: object) -> Path:
    """Independent re-implementation of the documented contract."""
    if not isinstance(path, str):
        path = str(path)
    return Path(os.path.expanduser(path))


_SPEC_VECTORS: tuple[tuple[str, str], ...] = (
    ("~", os.path.expanduser("~")),
    ("~/foo", os.path.expanduser("~/foo")),
    ("/abs/path", "/abs/path"),
    ("relative/path", "relative/path"),
    ("", "."),
    ("~user", os.path.expanduser("~user")),
)


def test_spec_vectors() -> None:
    for inp, expected in _SPEC_VECTORS:
        got = _expand_path(inp)
        assert isinstance(got, Path), (inp, got)
        assert str(got) == expected, (inp, got, expected)


def test_returns_path_instance() -> None:
    for inp in ("~", "~/x", "/a/b", "", "foo"):
        assert isinstance(_expand_path(inp), Path)


def test_determinism() -> None:
    for inp in ("~", "~/x", "/a/b", ""):
        assert _expand_path(inp) == _expand_path(inp)


def test_matches_oracle_fuzz() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        # Generate a mix of tilde and non-tilde paths.
        if rng.random() < 0.5:
            inp = "~" + rng.choice(["", "/", "/foo", "/a/b"])
        else:
            inp = rng.choice(["", "/", "/tmp/x", "relative", "a/b/c"])
        # Sometimes append random suffix.
        if rng.random() < 0.3:
            inp = inp + str(rng.randint(0, 9))
        got = _expand_path(inp)
        exp = _oracle_expand_path(inp)
        assert got == exp, (inp, got, exp)


def test_never_raises_hostile_sweep() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    hostile = [
        "",
        "~",
        "~/",
        "/",
        "///",
        "~" * 5,
        " " * 5,
    ]
    # Add random unicode-ish strings.
    for _ in range(200):
        n = rng.randint(0, 20)
        s = "".join(chr(rng.randint(32, 126)) for _ in range(n))
        hostile.append(s)
    for inp in hostile:
        out = _expand_path(inp)
        assert isinstance(out, Path)